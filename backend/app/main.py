from __future__ import annotations

import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
import yt_dlp
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import (
    APP_VERSION,
    FFMPEG_BIN,
    FRONTEND_DIST_DIR,
    LOCAL_RELEASES_DIR,
    OWNER_EMAIL,
    SESSION_COOKIE_NAME,
    load_runtime_config,
    save_runtime_config,
)
from .engines.base import ExtractionError
from .engines.orchestrator import orchestrator
from .engines.platform_fallbacks import parse_invidious_payload
from .models import (
    AdminOverviewResponse,
    AppConfigState,
    BanUserRequest,
    CreateTicketRequest,
    DownloadRequest,
    HistoryEntry,
    InspectRequest,
    IntegrationsConfigUpdate,
    JobStatusResponse,
    ModeratorRequest,
    PlatformId,
    ReleaseInfo,
    SendChatMessageRequest,
    SupportMessage,
    SupportTicket,
    SystemHealthResponse,
    TicketThreadResponse,
    UnbanUserRequest,
    UpdateCheckResponse,
    UpdateTicketAliasRequest,
    UserProfile,
    VideoInspectResponse,
)
from .services.auth_service import SESSION_MAX_AGE_SECONDS, auth_service
from .services.automation import automation
from .services.cloud_service import cloud_service
from .services.format_analyzer import (
    analyze_qualities,
    extract_chapters_list,
    extract_subtitles_list,
)
from .services.job_manager import job_manager
from .services.media_processor import ephemeral_cookie_file
from .services.storage_db import local_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    automation.start()
    yield
    await automation.stop()


app = FastAPI(
    title="Video Downloader Pro Max Web",
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _external_base_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if host:
        return f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}"
    return str(request.base_url).rstrip("/")


def _set_session_cookie(response: Response, request: Request, user: UserProfile) -> None:
    token = auth_service.create_session_token(user)
    is_https = _external_base_url(request).startswith("https://")
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )


async def _current_user_or_notice(request: Request) -> tuple[Optional[UserProfile], Optional[str]]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return await auth_service.user_from_cookie(token)


async def _require_user(request: Request) -> UserProfile:
    user, notice = await _current_user_or_notice(request)
    if notice:
        raise HTTPException(status_code=403, detail=notice)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in required")
    return user


async def _require_staff(request: Request) -> UserProfile:
    user = await _require_user(request)
    if user.role not in ("admin", "moderator"):
        raise HTTPException(status_code=403, detail="Admin or Moderator access required")
    return user


async def _require_owner(request: Request) -> UserProfile:
    user = await _require_user(request)
    if not user.is_owner or user.role != "admin":
        raise HTTPException(status_code=403, detail="Owner Admin account required")
    return user


# --- App State & Multi-User Web Auth ---


@app.get("/api/app/state", response_model=AppConfigState)
async def get_app_state(request: Request, response: Response) -> AppConfigState:
    user, banned_notice = await _current_user_or_notice(request)
    if banned_notice:
        response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return AppConfigState(
        edition="web",
        app_version=APP_VERSION,
        google_configured=auth_service.is_google_configured(),
        cloud_configured=cloud_service.is_configured(),
        default_download_dir="Browser Downloads",
        owner_email=OWNER_EMAIL,
        user=user,
        banned_notice=banned_notice,
    )


@app.get("/api/auth/google/start")
async def google_oauth_start(request: Request):
    base_url = _external_base_url(request)
    try:
        auth_url = auth_service.build_auth_url(base_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"auth_url": auth_url}


@app.get("/api/auth/google/callback")
async def google_oauth_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
):
    if error:
        return HTMLResponse(
            f"<html><body style='font-family:system-ui;background:#0b1120;color:#fff;padding:40px;text-align:center;'>"
            f"<h2>Sign-In Cancelled</h2><p>{error}</p>"
            f"<p><a href='/' style='color:#38bdf8;'>Return to Website</a></p></body></html>",
            status_code=400,
        )
    try:
        user = await auth_service.handle_callback(code=code, state=state)
        resp = RedirectResponse(url="/", status_code=302)
        _set_session_cookie(resp, request, user)
        return resp
    except PermissionError as exc:
        return HTMLResponse(
            f"<html><body style='font-family:system-ui;background:#0b1120;color:#fca5a5;padding:40px;text-align:center;'>"
            f"<h2>Access Suspended</h2><p>{exc}</p>"
            f"<p><a href='/' style='color:#38bdf8;'>Return to Website</a></p></body></html>",
            status_code=403,
        )
    except Exception as exc:
        return HTMLResponse(
            f"<html><body style='font-family:system-ui;background:#0b1120;color:#fca5a5;padding:40px;text-align:center;'>"
            f"<h2>Authentication Error</h2><p>{exc}</p>"
            f"<p><a href='/' style='color:#38bdf8;'>Return to Website</a></p></body></html>",
            status_code=400,
        )


class DemoLoginRequest(BaseModel):
    email: str
    name: str = ""


@app.post("/api/auth/local-signin", response_model=UserProfile)
async def local_preview_signin(req: DemoLoginRequest, request: Request, response: Response) -> UserProfile:
    if auth_service.is_google_configured():
        raise HTTPException(status_code=403, detail="Please continue with Google Sign-In.")
    try:
        user = await auth_service.dev_sign_in(req.email, req.name)
        _set_session_cookie(response, request, user)
        return user
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/logout")
async def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"signed_out": True}


# --- History ---


@app.get("/api/history", response_model=list[HistoryEntry])
async def get_history(request: Request):
    user = await _require_user(request)
    return await cloud_service.list_user_history(user_email=user.email)


@app.delete("/api/history/{entry_id}")
async def delete_history_entry(entry_id: str, request: Request):
    await _require_user(request)
    local_db.delete_history(entry_id)
    return {"deleted": True}


@app.post("/api/history/clear")
async def clear_user_history(request: Request):
    user = await _require_user(request)
    local_db.clear_history(user.email)
    return {"cleared": True}


class RecordHistoryRequest(BaseModel):
    url: str
    title: str
    platform: str = "youtube"
    quality_id: str = "1080p"
    save_data: bool = False
    total_bytes: int = 0


@app.post("/api/history/record")
async def record_browser_history(body: RecordHistoryRequest, request: Request):
    import time as _time
    import uuid as _uuid

    user = await _require_user(request)
    entry = HistoryEntry(
        id=f"br_{_uuid.uuid4().hex[:10]}",
        user_email=user.email,
        url=body.url,
        title=body.title,
        platform=body.platform,
        quality_id=body.quality_id,
        save_data=body.save_data,
        total_bytes=body.total_bytes,
        file_paths=[],
        created_at=_time.time(),
    )
    local_db.add_history(entry)
    await cloud_service.sync_download_event(entry)
    return {"recorded": True, "id": entry.id}


# --- Updates & Admin / Moderator Console ---


@app.get("/api/updates/check", response_model=UpdateCheckResponse)
async def check_for_updates() -> UpdateCheckResponse:
    return UpdateCheckResponse(
        current_version=APP_VERSION,
        latest_version=APP_VERSION,
        update_available=False,
        release=None,
    )


@app.get("/api/updates/files/{filename}")
async def download_release_file(filename: str):
    target = (LOCAL_RELEASES_DIR / Path(filename).name).resolve()
    if not target.exists() or target.parent != LOCAL_RELEASES_DIR.resolve():
        raise HTTPException(status_code=404, detail="Release file not found")
    return FileResponse(path=target, filename=target.name)


@app.get("/api/admin/overview", response_model=AdminOverviewResponse)
async def admin_overview(request: Request) -> AdminOverviewResponse:
    await _require_staff(request)
    return await cloud_service.admin_overview()


@app.get("/api/admin/config")
async def get_admin_integrations_config(request: Request):
    await _require_owner(request)
    cfg = load_runtime_config()
    return {
        "google_client_id": cfg["google_client_id"],
        "google_client_secret_set": bool(cfg["google_client_secret"]),
        "admin_emails": cfg["admin_emails"],
        "supabase_url": cfg["supabase_url"],
        "supabase_key_set": bool(cfg["supabase_key"]),
        "github_releases_repo": cfg["github_releases_repo"],
        "github_token_set": bool(cfg["github_token"]),
    }


@app.post("/api/admin/config")
async def update_admin_integrations_config(body: IntegrationsConfigUpdate, request: Request):
    await _require_owner(request)
    updates = {
        k: v
        for k, v in body.model_dump(exclude_none=True).items()
        if isinstance(v, str)
    }
    save_runtime_config(updates)
    return {"saved": True}


@app.post("/api/admin/releases", response_model=ReleaseInfo)
async def publish_app_release(
    request: Request,
    version: str = Form(...),
    notes: str = Form(""),
    mandatory: bool = Form(False),
    direct_url: Optional[str] = Form(None),
    installer: Optional[UploadFile] = File(None),
) -> ReleaseInfo:
    await _require_owner(request)
    file_bytes = await installer.read() if installer else None
    file_name = installer.filename if installer else None
    return await cloud_service.publish_release(
        version=version,
        notes=notes,
        mandatory=mandatory,
        installer_bytes=file_bytes,
        installer_filename=file_name,
        direct_url=direct_url,
    )


@app.post("/api/admin/moderators/add")
async def add_moderator_admin(body: ModeratorRequest, request: Request):
    owner = await _require_owner(request)
    clean_email = body.email.strip().lower()
    if clean_email == OWNER_EMAIL:
        raise HTTPException(status_code=400, detail="Owner already has full Admin privileges")
    try:
        mod = await cloud_service.add_moderator(clean_email, added_by=owner.email)
        return mod
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/admin/moderators/remove")
async def remove_moderator_admin(body: ModeratorRequest, request: Request):
    await _require_owner(request)
    clean_email = body.email.strip().lower()
    if clean_email == OWNER_EMAIL:
        raise HTTPException(status_code=400, detail="Cannot remove the Owner Admin account")
    await cloud_service.remove_moderator(clean_email)
    return {"removed": True, "email": clean_email}


@app.post("/api/admin/users/ban")
async def ban_customer_admin(body: BanUserRequest, request: Request):
    await _require_staff(request)
    clean_email = body.email.strip().lower()
    if clean_email == OWNER_EMAIL or await cloud_service.is_moderator(clean_email):
        raise HTTPException(status_code=400, detail="Cannot ban Owner or Moderator accounts")
    await cloud_service.ban_user(clean_email, body.reason)
    return {"banned": True, "email": clean_email}


@app.post("/api/admin/users/unban")
async def unban_customer_admin(body: UnbanUserRequest, request: Request):
    await _require_staff(request)
    clean_email = body.email.strip().lower()
    await cloud_service.unban_user(clean_email)
    return {"banned": False, "email": clean_email}


# --- Live Support Chat & Feedback Tickets ---


@app.get("/api/chat/tickets", response_model=list[SupportTicket])
async def list_user_tickets(request: Request):
    user = await _require_user(request)
    return await cloud_service.list_tickets(user_email=user.email, for_role="user")


@app.post("/api/chat/tickets", response_model=TicketThreadResponse)
async def create_user_ticket(body: CreateTicketRequest, request: Request):
    user = await _require_user(request)
    try:
        return await cloud_service.create_ticket(
            user=user,
            subject=body.subject,
            category=body.category,
            initial_message=body.initial_message,
            initial_image_data=body.initial_image_data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/chat/tickets/{ticket_id}", response_model=TicketThreadResponse)
async def get_user_ticket_thread(ticket_id: str, request: Request):
    user = await _require_user(request)
    try:
        thread = await cloud_service.get_thread(ticket_id=ticket_id, viewer=user, viewer_role="user")
        if thread.ticket.user_email.lower() != user.email.lower():
            raise HTTPException(status_code=403, detail="Access denied")
        return thread
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/chat/messages", response_model=SupportMessage)
async def send_user_chat_message(body: SendChatMessageRequest, request: Request):
    user = await _require_user(request)
    try:
        return await cloud_service.send_message(
            ticket_id=body.ticket_id,
            sender=user,
            sender_role="user",
            body=body.body,
            image_data=body.image_data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/admin/chat/tickets", response_model=list[SupportTicket])
async def list_all_tickets_admin(request: Request):
    await _require_staff(request)
    return await cloud_service.list_tickets(user_email=None, for_role="admin")


@app.get("/api/admin/chat/tickets/{ticket_id}", response_model=TicketThreadResponse)
async def get_admin_ticket_thread(ticket_id: str, request: Request):
    staff = await _require_staff(request)
    try:
        return await cloud_service.get_thread(ticket_id=ticket_id, viewer=staff, viewer_role="admin")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/admin/chat/messages", response_model=SupportMessage)
async def send_admin_chat_message(body: SendChatMessageRequest, request: Request):
    staff = await _require_staff(request)
    try:
        return await cloud_service.send_message(
            ticket_id=body.ticket_id,
            sender=staff,
            sender_role="admin",
            body=body.body,
            image_data=body.image_data,
            sender_alias=body.sender_alias,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/admin/chat/tickets/{ticket_id}/alias")
async def update_ticket_alias_admin(ticket_id: str, body: UpdateTicketAliasRequest, request: Request):
    await _require_staff(request)
    await cloud_service.set_ticket_alias(ticket_id, body.alias)
    return {"alias": body.alias.strip()}


@app.post("/api/admin/chat/tickets/{ticket_id}/resolve")
async def resolve_ticket_admin(ticket_id: str, request: Request):
    await _require_staff(request)
    await cloud_service.resolve_ticket(ticket_id)
    return {"resolved": True}


@app.post("/api/admin/chat/tickets/{ticket_id}/archive")
async def archive_ticket_admin(ticket_id: str, request: Request):
    await _require_staff(request)
    await cloud_service.archive_ticket(ticket_id)
    return {"archived": True}


@app.post("/api/admin/chat/tickets/{ticket_id}/reopen")
async def reopen_ticket_admin(ticket_id: str, request: Request):
    await _require_staff(request)
    await cloud_service.reopen_ticket(ticket_id)
    return {"reopened": True}


# --- Core Media Engine Endpoints ---


@app.get("/api/health", response_model=SystemHealthResponse)
async def get_health() -> SystemHealthResponse:
    return SystemHealthResponse(
        overall_status="operational",
        yt_dlp_version=yt_dlp.version.__version__,
        ffmpeg_available=bool(shutil.which(FFMPEG_BIN) or Path(FFMPEG_BIN).exists()),
        active_jobs=job_manager.active_count(),
        total_jobs_tracked=job_manager.total_count(),
        last_cleanup_at=automation.last_cleanup_at,
        engines=orchestrator.health_snapshot(),
    )


@app.post("/api/inspect", response_model=VideoInspectResponse)
async def inspect_video(req: InspectRequest, request: Request) -> VideoInspectResponse:
    await _require_user(request)
    try:
        with ephemeral_cookie_file(req.cookies_txt) as cookie_file:
            result, attempted = await orchestrator.inspect(
                url=req.url.strip(),
                platform_hint=req.platform,
                cookie_file=cookie_file,
                browser_cookies=req.browser_cookies,
            )
    except ExtractionError as exc:
        status_code = 401 if exc.requires_auth else 422
        raise HTTPException(
            status_code=status_code,
            detail={"message": str(exc), "requires_auth": exc.requires_auth},
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail={"message": str(exc), "requires_auth": False})

    raw = result.raw_info
    qualities, audio_options = analyze_qualities(raw)
    subtitles = extract_subtitles_list(raw)
    chapters = extract_chapters_list(raw)

    return VideoInspectResponse(
        id=str(raw.get("id") or "video"),
        url=req.url.strip(),
        platform=result.platform,
        title=str(raw.get("title") or "Untitled Media"),
        channel=str(raw.get("uploader") or raw.get("channel") or "Unknown Creator"),
        duration=float(raw.get("duration") or 0.0),
        thumbnail=raw.get("thumbnail"),
        preview_available=bool(result.preview_url),
        engine_used=result.engine_name,
        fallback_chain=attempted,
        qualities=qualities,
        audio_options=audio_options,
        subtitles=subtitles,
        chapters=chapters,
        warnings=result.warnings,
    )


class InvidiousRelayPayloadRequest(BaseModel):
    url: str
    vid: str
    host: str
    payload: dict


@app.post("/api/inspect/invidious", response_model=VideoInspectResponse)
async def inspect_from_browser_relay(req: InvidiousRelayPayloadRequest, request: Request) -> VideoInspectResponse:
    await _require_user(request)
    try:
        result = parse_invidious_payload(req.payload, req.host, req.vid, req.url.strip())
    except ExtractionError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc), "requires_auth": False})
    raw = result.raw_info
    qualities, audio_options = analyze_qualities(raw)
    subtitles = extract_subtitles_list(raw)
    chapters = extract_chapters_list(raw)
    return VideoInspectResponse(
        id=str(raw.get("id") or req.vid),
        url=req.url.strip(),
        platform="youtube",
        title=str(raw.get("title") or "Untitled Media"),
        channel=str(raw.get("uploader") or "YouTube"),
        duration=float(raw.get("duration") or 0.0),
        thumbnail=raw.get("thumbnail"),
        preview_available=bool(result.preview_url),
        engine_used="Browser Relay Bridge",
        fallback_chain=["Browser CORS Relay"],
        qualities=qualities,
        audio_options=audio_options,
        subtitles=subtitles,
        chapters=chapters,
        warnings=result.warnings,
    )


@app.get("/api/preview")
async def stream_preview(
    request: Request,
    url: str = Query(..., min_length=4),
    platform: Optional[PlatformId] = Query(default=None),
):
    await _require_user(request)
    try:
        result, _ = await orchestrator.inspect(url=url.strip(), platform_hint=platform)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    stream_url = result.preview_url
    if not stream_url:
        raise HTTPException(status_code=404, detail="No direct progressive preview stream available")

    req_headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
    }
    if "range" in request.headers:
        req_headers["Range"] = request.headers["range"]

    client = httpx.AsyncClient(timeout=30, follow_redirects=True)
    upstream_req = client.build_request("GET", stream_url, headers=req_headers)
    upstream_resp = await client.send(upstream_req, stream=True)

    forward_headers = {}
    for h in ("content-type", "content-length", "content-range", "accept-ranges"):
        if h in upstream_resp.headers:
            forward_headers[h] = upstream_resp.headers[h]
    forward_headers.setdefault("accept-ranges", "bytes")

    async def _iter_stream():
        try:
            async for chunk in upstream_resp.aiter_bytes(chunk_size=65536):
                yield chunk
        finally:
            await upstream_resp.aclose()
            await client.aclose()

    return StreamingResponse(
        _iter_stream(),
        status_code=upstream_resp.status_code,
        headers=forward_headers,
        media_type=upstream_resp.headers.get("content-type", "video/mp4"),
    )


@app.post("/api/download", response_model=JobStatusResponse)
async def create_download(req: DownloadRequest, request: Request) -> JobStatusResponse:
    user = await _require_user(request)
    job = job_manager.create_job(req, owner_email=user.email)
    return job.to_response()


@app.get("/api/jobs", response_model=list[JobStatusResponse])
async def list_jobs(request: Request) -> list[JobStatusResponse]:
    user = await _require_user(request)
    return job_manager.list_jobs(owner_email=user.email)


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse)
async def get_job(job_id: str, request: Request) -> JobStatusResponse:
    user = await _require_user(request)
    job = job_manager.get_job(job_id, owner_email=user.email)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.to_response()


@app.get("/api/jobs/{job_id}/files/{filename}")
async def download_job_file(job_id: str, filename: str, request: Request):
    user = await _require_user(request)
    job = job_manager.get_job(job_id, owner_email=user.email)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    safe_target = (job.job_dir / Path(filename).name).resolve()
    if not safe_target.exists() or safe_target.parent != job.job_dir.resolve():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path=safe_target, filename=safe_target.name)


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str, request: Request):
    user = await _require_user(request)
    if not job_manager.delete_job(job_id, owner_email=user.email):
        raise HTTPException(status_code=404, detail="Job not found")
    return {"deleted": True}


@app.post("/api/jobs/clear-finished")
async def clear_finished_jobs(request: Request):
    user = await _require_user(request)
    removed = job_manager.clear_finished(owner_email=user.email)
    return {"removed": removed}


# Serve built React Web UI
if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/")
    async def serve_root():
        return FileResponse(FRONTEND_DIST_DIR / "index.html")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = FRONTEND_DIST_DIR / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST_DIR / "index.html")
