from __future__ import annotations

import hashlib
import re
import time
import uuid
from typing import Optional
from urllib.parse import quote

import httpx

from ..config import APP_VERSION, LOCAL_RELEASES_DIR, load_runtime_config
from ..models import (
    AdminOverviewResponse,
    CustomerSummary,
    HistoryEntry,
    ModeratorSummary,
    ReleaseInfo,
    SupportMessage,
    SupportTicket,
    TicketThreadResponse,
    UpdateCheckResponse,
    UserProfile,
)
from .storage_db import local_db


ALLOWED_IMAGE_PREFIXES = (
    "data:image/png;base64,",
    "data:image/jpeg;base64,",
    "data:image/jpg;base64,",
    "data:image/webp;base64,",
    "data:image/gif;base64,",
)
PACKED_IMG_RE = re.compile(r"^\[\[VDPM_IMG:(data:image/(?:png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+)\]\]\n?(.*)$", re.DOTALL)


def _validate_image_data(image_data: Optional[str]) -> Optional[str]:
    if not image_data or not image_data.strip():
        return None
    clean = image_data.strip()
    if not clean.startswith(ALLOWED_IMAGE_PREFIXES):
        raise ValueError("Only image attachments (PNG, JPG, WEBP, GIF) are allowed.")
    if len(clean) > 2_500_000:
        raise ValueError("Image attachment is too large (max ~1.8 MB).")
    return clean


def _pack_message_body(text: str, image_data: Optional[str]) -> str:
    clean_text = (text or "").strip()
    if image_data:
        return f"[[VDPM_IMG:{image_data}]]\n{clean_text}" if clean_text else f"[[VDPM_IMG:{image_data}]]"
    return clean_text


def _unpack_message(msg_dict: dict) -> SupportMessage:
    raw_body = str(msg_dict.get("body") or "")
    image_data: Optional[str] = msg_dict.get("image_data")
    clean_body = raw_body
    m = PACKED_IMG_RE.match(raw_body)
    if m:
        image_data = m.group(1)
        clean_body = (m.group(2) or "").strip()
    role = str(msg_dict.get("sender_role") or "user")
    raw_email = str(msg_dict.get("sender_email") or "")
    safe_email = "support@vdpromax.app" if role == "admin" else raw_email
    return SupportMessage(
        id=msg_dict["id"],
        ticket_id=msg_dict["ticket_id"],
        sender_role=role,  # type: ignore[arg-type]
        sender_name=msg_dict["sender_name"],
        sender_email=safe_email,
        body=clean_body,
        image_data=image_data,
        seen_by_admin=bool(msg_dict.get("seen_by_admin", False)),
        seen_by_user=bool(msg_dict.get("seen_by_user", False)),
        created_at=float(msg_dict.get("created_at") or time.time()),
    )


def _parse_semver(v: str) -> tuple[int, ...]:
    parts: list[int] = []
    for p in v.strip().lstrip("v").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits or "0"))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


class CloudSyncService:
    """
    Central cloud synchronization via Supabase REST + Storage (when configured),
    with graceful fallback to local SQLite persistence when offline/unconfigured.
    """

    def _creds(self) -> tuple[str, str]:
        cfg = load_runtime_config()
        return cfg["supabase_url"].rstrip("/"), cfg["supabase_key"]

    def is_configured(self) -> bool:
        url, key = self._creds()
        return bool(url and key)

    def _headers(self, key: str) -> dict[str, str]:
        hdrs = {
            "apikey": key,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        if not key.startswith("sb_"):
            hdrs["Authorization"] = f"Bearer {key}"
        return hdrs

    async def sync_customer_login(self, user: UserProfile) -> None:
        url, key = self._creds()
        if not url or not key:
            return
        payload = {
            "email": user.email,
            "name": user.name,
            "avatar_url": user.avatar_url,
            "app_version": APP_VERSION,
            "last_seen_at": time.time(),
        }
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                await client.post(
                    f"{url}/rest/v1/customers?on_conflict=email",
                    headers={**self._headers(key), "Prefer": "resolution=merge-duplicates"},
                    json=payload,
                )
        except Exception:
            pass

    async def sync_download_event(self, entry: HistoryEntry) -> None:
        url, key = self._creds()
        if not url or not key:
            return
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                await client.post(
                    f"{url}/rest/v1/downloads_history",
                    headers=self._headers(key),
                    json={
                        "id": entry.id,
                        "user_email": entry.user_email,
                        "title": entry.title,
                        "platform": entry.platform,
                        "quality_id": entry.quality_id,
                        "save_data": entry.save_data,
                        "total_bytes": entry.total_bytes,
                        "created_at": entry.created_at,
                    },
                )
                r = await client.get(
                    f"{url}/rest/v1/customers?email=eq.{entry.user_email}&select=total_downloads",
                    headers=self._headers(key),
                )
                if r.status_code == 200 and r.json():
                    curr = int(r.json()[0].get("total_downloads") or 0)
                    await client.patch(
                        f"{url}/rest/v1/customers?email=eq.{entry.user_email}",
                        headers=self._headers(key),
                        json={"total_downloads": curr + 1, "last_seen_at": time.time()},
                    )
        except Exception:
            pass

    async def check_for_updates(self) -> UpdateCheckResponse:
        candidates: list[ReleaseInfo] = []
        cfg = load_runtime_config()
        gh_repo = cfg.get("github_releases_repo", "").strip().strip("/")

        # 1. Check public GitHub Releases (unlimited file size, no 50MB cap)
        if gh_repo:
            try:
                async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
                    resp = await client.get(
                        f"https://api.github.com/repos/{gh_repo}/releases/latest",
                        headers={"Accept": "application/vnd.github+json", "User-Agent": "VDProMax-Updater"},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        tag = str(data.get("tag_name") or "").lstrip("v")
                        assets = data.get("assets") or []
                        exe_asset = next(
                            (a for a in assets if str(a.get("name", "")).lower().endswith(".exe")),
                            assets[0] if assets else None,
                        )
                        if tag:
                            candidates.append(
                                ReleaseInfo(
                                    version=tag,
                                    notes=str(data.get("body") or ""),
                                    download_url=exe_asset.get("browser_download_url") if exe_asset else None,
                                    filename=exe_asset.get("name") if exe_asset else None,
                                    published_at=time.time(),
                                    mandatory="[mandatory]" in str(data.get("body") or "").lower(),
                                )
                            )
            except Exception:
                pass

        # 2. Check Supabase app_releases
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    resp = await client.get(
                        f"{url}/rest/v1/app_releases?order=published_at.desc&limit=1",
                        headers=self._headers(key),
                    )
                    if resp.status_code == 200 and resp.json():
                        row = resp.json()[0]
                        candidates.append(
                            ReleaseInfo(
                                version=row["version"],
                                notes=row.get("notes") or "",
                                download_url=row.get("download_url"),
                                filename=row.get("filename"),
                                published_at=float(row.get("published_at") or time.time()),
                                mandatory=bool(row.get("mandatory", False)),
                            )
                        )
            except Exception:
                pass

        local_rels = local_db.list_local_releases()
        if local_rels:
            candidates.append(local_rels[0])

        if not candidates:
            return UpdateCheckResponse(
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                update_available=False,
                release=None,
            )

        latest = max(candidates, key=lambda r: _parse_semver(r.version))
        is_newer = _parse_semver(latest.version) > _parse_semver(APP_VERSION)
        return UpdateCheckResponse(
            current_version=APP_VERSION,
            latest_version=latest.version,
            update_available=is_newer,
            release=latest,
        )

    async def publish_release(
        self,
        version: str,
        notes: str,
        mandatory: bool,
        installer_bytes: Optional[bytes],
        installer_filename: Optional[str],
        direct_url: Optional[str] = None,
    ) -> ReleaseInfo:
        cfg = load_runtime_config()
        url, key = self._creds()
        gh_repo = cfg.get("github_releases_repo", "").strip().strip("/")
        gh_token = cfg.get("github_token", "").strip()
        download_url: Optional[str] = direct_url.strip() if direct_url and direct_url.strip() else None
        safe_name = installer_filename or f"VD-Pro-Max-Setup-{version}.exe"

        # 1. Preferred unlimited upload channel: GitHub Releases (up to 2 GB per file)
        if installer_bytes and not download_url and gh_repo and gh_token:
            gh_headers = {
                "Authorization": f"Bearer {gh_token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "VDProMax-Admin",
            }
            tag = f"v{version.strip().lstrip('v')}"
            body_text = f"{notes.strip()}\n\n[mandatory]" if mandatory else notes.strip()
            async with httpx.AsyncClient(timeout=300, follow_redirects=True) as client:
                rel_resp = await client.post(
                    f"https://api.github.com/repos/{gh_repo}/releases",
                    headers=gh_headers,
                    json={"tag_name": tag, "name": tag, "body": body_text, "draft": False, "prerelease": False},
                )
                if rel_resp.status_code == 422:
                    rel_resp = await client.get(
                        f"https://api.github.com/repos/{gh_repo}/releases/tags/{tag}",
                        headers=gh_headers,
                    )
                if rel_resp.status_code in (200, 201):
                    upload_tmpl = str(rel_resp.json().get("upload_url") or "")
                    upload_base = upload_tmpl.split("{")[0]
                    if upload_base:
                        up_resp = await client.post(
                            f"{upload_base}?name={safe_name}",
                            headers={
                                "Authorization": f"Bearer {gh_token}",
                                "Content-Type": "application/octet-stream",
                                "User-Agent": "VDProMax-Admin",
                            },
                            content=installer_bytes,
                        )
                        if up_resp.status_code in (200, 201):
                            download_url = up_resp.json().get("browser_download_url")

        # 2. Fallback: local + Supabase Storage (if <= 50 MB)
        if installer_bytes and not download_url:
            local_target = LOCAL_RELEASES_DIR / safe_name
            local_target.write_bytes(installer_bytes)
            download_url = f"/api/updates/files/{safe_name}"

            if url and key:
                up_headers = {
                    "apikey": key,
                    "Content-Type": "application/octet-stream",
                    "x-upsert": "true",
                }
                if not key.startswith("sb_"):
                    up_headers["Authorization"] = f"Bearer {key}"
                async with httpx.AsyncClient(timeout=120) as client:
                    up = await client.post(
                        f"{url}/storage/v1/object/releases/{safe_name}",
                        headers=up_headers,
                        content=installer_bytes,
                    )
                    if up.status_code in (200, 201):
                        download_url = f"{url}/storage/v1/object/public/releases/{safe_name}"

        rel = ReleaseInfo(
            version=version.strip(),
            notes=notes.strip(),
            download_url=download_url,
            filename=safe_name if installer_bytes else None,
            published_at=time.time(),
            mandatory=mandatory,
        )
        local_db.save_local_release(rel)

        if url and key:
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    await client.post(
                        f"{url}/rest/v1/app_releases?on_conflict=version",
                        headers={**self._headers(key), "Prefer": "resolution=merge-duplicates"},
                        json={
                            "version": rel.version,
                            "notes": rel.notes,
                            "download_url": rel.download_url,
                            "filename": rel.filename,
                            "published_at": rel.published_at,
                            "mandatory": rel.mandatory,
                        },
                    )
            except Exception:
                pass

        return rel

    async def ban_user(self, email: str, reason: str = "") -> None:
        clean = email.strip().lower()
        if not clean:
            raise ValueError("Email address is required")
        clean_reason = reason.strip() or "Account banned by administrator"
        local_db.ban_user(clean, clean_reason)

        url, key = self._creds()
        if url and key:
            now = time.time()
            ban_id = f"ban_{hashlib.sha256(clean.encode('utf-8')).hexdigest()[:16]}"
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.post(
                        f"{url}/rest/v1/support_tickets?on_conflict=id",
                        headers={**self._headers(key), "Prefer": "resolution=merge-duplicates"},
                        json={
                            "id": ban_id,
                            "user_email": clean,
                            "user_name": "Banned Account",
                            "subject": clean_reason,
                            "category": "ban",
                            "status": "banned",
                            "admin_joined": False,
                            "last_message_preview": clean_reason,
                            "updated_at": now,
                            "created_at": now,
                        },
                    )
                    await client.post(
                        f"{url}/rest/v1/banned_users?on_conflict=email",
                        headers={**self._headers(key), "Prefer": "resolution=merge-duplicates"},
                        json={"email": clean, "reason": clean_reason, "banned_at": now},
                    )
            except Exception:
                pass

    async def unban_user(self, email: str) -> None:
        clean = email.strip().lower()
        local_db.unban_user(clean)
        url, key = self._creds()
        if url and key and clean:
            encoded = quote(clean, safe="")
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.delete(
                        f"{url}/rest/v1/support_tickets?user_email=eq.{encoded}&status=eq.banned",
                        headers=self._headers(key),
                    )
                    await client.delete(
                        f"{url}/rest/v1/banned_users?email=eq.{encoded}",
                        headers=self._headers(key),
                    )
            except Exception:
                pass

    async def list_banned_emails(self) -> dict[str, str]:
        banned = local_db.list_banned()
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    resp = await client.get(
                        f"{url}/rest/v1/support_tickets?status=eq.banned&select=user_email,subject",
                        headers=self._headers(key),
                    )
                    if resp.status_code == 200:
                        for row in resp.json():
                            em = str(row.get("user_email") or "").strip().lower()
                            if em:
                                banned[em] = str(row.get("subject") or "Banned by administrator")
                    resp2 = await client.get(
                        f"{url}/rest/v1/banned_users?select=email,reason",
                        headers=self._headers(key),
                    )
                    if resp2.status_code == 200:
                        for row in resp2.json():
                            em = str(row.get("email") or "").strip().lower()
                            if em:
                                banned[em] = str(row.get("reason") or "Banned by administrator")
            except Exception:
                pass
        return banned

    async def is_email_banned(self, email: str) -> tuple[bool, str]:
        clean = email.strip().lower()
        if not clean:
            return False, ""
        url, key = self._creds()
        if url and key:
            encoded = quote(clean, safe="")
            try:
                async with httpx.AsyncClient(timeout=8) as client:
                    resp = await client.get(
                        f"{url}/rest/v1/support_tickets?user_email=eq.{encoded}&status=eq.banned&select=subject&limit=1",
                        headers=self._headers(key),
                    )
                    if resp.status_code == 200 and resp.json():
                        return True, str(resp.json()[0].get("subject") or "Account banned by administrator")
                    resp2 = await client.get(
                        f"{url}/rest/v1/banned_users?email=eq.{encoded}&select=reason&limit=1",
                        headers=self._headers(key),
                    )
                    if resp2.status_code == 200 and resp2.json():
                        return True, str(resp2.json()[0].get("reason") or "Account banned by administrator")
                    return False, ""
            except Exception:
                pass
        return local_db.is_banned(clean)

    async def add_moderator(self, email: str, added_by: str) -> ModeratorSummary:
        clean = email.strip().lower()
        if not clean or "@" not in clean:
            raise ValueError("Valid moderator email is required")
        now = time.time()
        local_db.add_moderator(clean, added_by)
        url, key = self._creds()
        if url and key:
            mod_id = f"mod_{hashlib.sha256(clean.encode('utf-8')).hexdigest()[:16]}"
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.post(
                        f"{url}/rest/v1/support_tickets?on_conflict=id",
                        headers={**self._headers(key), "Prefer": "resolution=merge-duplicates"},
                        json={
                            "id": mod_id,
                            "user_email": clean,
                            "user_name": clean.split("@")[0],
                            "subject": added_by.strip().lower(),
                            "category": "moderator",
                            "status": "moderator",
                            "admin_joined": False,
                            "last_message_preview": "Assigned Moderator",
                            "updated_at": now,
                            "created_at": now,
                        },
                    )
            except Exception:
                pass
        return ModeratorSummary(email=clean, added_by=added_by.strip().lower(), added_at=now)

    async def remove_moderator(self, email: str) -> None:
        clean = email.strip().lower()
        local_db.remove_moderator(clean)
        url, key = self._creds()
        if url and key and clean:
            encoded = quote(clean, safe="")
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.delete(
                        f"{url}/rest/v1/support_tickets?user_email=eq.{encoded}&status=eq.moderator",
                        headers=self._headers(key),
                    )
            except Exception:
                pass

    async def list_moderators(self) -> list[ModeratorSummary]:
        mods_map: dict[str, ModeratorSummary] = {
            m["email"]: ModeratorSummary(**m) for m in local_db.list_moderators()
        }
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    resp = await client.get(
                        f"{url}/rest/v1/support_tickets?status=eq.moderator&select=user_email,subject,created_at&order=created_at.desc",
                        headers=self._headers(key),
                    )
                    if resp.status_code == 200:
                        for r in resp.json():
                            em = str(r.get("user_email") or "").strip().lower()
                            if em:
                                mods_map[em] = ModeratorSummary(
                                    email=em,
                                    added_by=str(r.get("subject") or ""),
                                    added_at=float(r.get("created_at") or time.time()),
                                )
            except Exception:
                pass
        return sorted(mods_map.values(), key=lambda x: x.added_at, reverse=True)

    async def is_moderator(self, email: str) -> bool:
        clean = email.strip().lower()
        if not clean:
            return False
        mods = await self.list_moderators()
        return any(m.email.lower() == clean for m in mods)

    async def list_user_history(self, user_email: str, limit: int = 200) -> list[HistoryEntry]:
        local_entries = local_db.list_history(user_email=user_email, limit=limit)
        by_id: dict[str, HistoryEntry] = {e.id: e for e in local_entries}
        url, key = self._creds()
        if url and key and user_email:
            encoded = quote(user_email.strip().lower(), safe="")
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    resp = await client.get(
                        f"{url}/rest/v1/downloads_history?user_email=eq.{encoded}&order=created_at.desc&limit={limit}",
                        headers=self._headers(key),
                    )
                    if resp.status_code == 200:
                        for d in resp.json():
                            if d["id"] not in by_id:
                                by_id[d["id"]] = HistoryEntry(
                                    id=d["id"],
                                    user_email=d["user_email"],
                                    url="",
                                    title=d.get("title") or "Download",
                                    platform=d.get("platform") or "universal",
                                    quality_id=d.get("quality_id") or "1080p",
                                    save_data=bool(d.get("save_data")),
                                    total_bytes=int(d.get("total_bytes") or 0),
                                    file_paths=[],
                                    created_at=float(d.get("created_at") or time.time()),
                                )
            except Exception:
                pass
        return sorted(by_id.values(), key=lambda e: e.created_at, reverse=True)[:limit]

    async def admin_overview(self) -> AdminOverviewResponse:
        banned_map = await self.list_banned_emails()
        moderators = await self.list_moderators()
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=12) as client:
                    c_resp = await client.get(
                        f"{url}/rest/v1/customers?order=last_seen_at.desc&limit=200",
                        headers=self._headers(key),
                    )
                    d_resp = await client.get(
                        f"{url}/rest/v1/downloads_history?order=created_at.desc&limit=50",
                        headers=self._headers(key),
                    )
                    r_resp = await client.get(
                        f"{url}/rest/v1/app_releases?order=published_at.desc&limit=20",
                        headers=self._headers(key),
                    )
                    customers = []
                    seen_emails: set[str] = set()
                    for c in (c_resp.json() if c_resp.status_code == 200 else []):
                        em = str(c["email"]).strip().lower()
                        seen_emails.add(em)
                        customers.append(
                            CustomerSummary(
                                email=c["email"],
                                name=c.get("name") or c["email"],
                                avatar_url=c.get("avatar_url"),
                                total_downloads=int(c.get("total_downloads") or 0),
                                app_version=c.get("app_version") or "1.0.0",
                                last_seen_at=float(c.get("last_seen_at") or time.time()),
                                is_banned=em in banned_map,
                                ban_reason=banned_map.get(em),
                            )
                        )
                    for bem, breason in banned_map.items():
                        if bem not in seen_emails:
                            customers.append(
                                CustomerSummary(
                                    email=bem,
                                    name=bem.split("@")[0],
                                    total_downloads=0,
                                    app_version="-",
                                    last_seen_at=time.time(),
                                    is_banned=True,
                                    ban_reason=breason,
                                )
                            )
                    recent = [
                        HistoryEntry(
                            id=d["id"],
                            user_email=d["user_email"],
                            url="",
                            title=d.get("title") or "Download",
                            platform=d.get("platform") or "universal",
                            quality_id=d.get("quality_id") or "1080p",
                            save_data=bool(d.get("save_data")),
                            total_bytes=int(d.get("total_bytes") or 0),
                            created_at=float(d.get("created_at") or time.time()),
                        )
                        for d in (d_resp.json() if d_resp.status_code == 200 else [])
                    ]
                    releases = [
                        ReleaseInfo(
                            version=r["version"],
                            notes=r.get("notes") or "",
                            download_url=r.get("download_url"),
                            filename=r.get("filename"),
                            published_at=float(r.get("published_at") or time.time()),
                            mandatory=bool(r.get("mandatory", False)),
                        )
                        for r in (r_resp.json() if r_resp.status_code == 200 else [])
                    ]
                    total_dl = sum(c.total_downloads for c in customers) or len(recent)
                    return AdminOverviewResponse(
                        total_customers=len(customers),
                        total_downloads=total_dl,
                        cloud_connected=True,
                        customers=customers,
                        recent_downloads=recent,
                        releases=releases,
                        moderators=moderators,
                    )
            except Exception:
                pass

        local_history = local_db.list_history(limit=50)
        curr_user = local_db.get_current_user()
        customers = (
            [
                CustomerSummary(
                    email=curr_user.email,
                    name=curr_user.name,
                    avatar_url=curr_user.avatar_url,
                    total_downloads=len(local_history),
                    app_version=APP_VERSION,
                    last_seen_at=curr_user.signed_in_at,
                    is_banned=curr_user.email.lower() in banned_map,
                    ban_reason=banned_map.get(curr_user.email.lower()),
                )
            ]
            if curr_user
            else []
        )
        for bem, breason in banned_map.items():
            if not any(c.email.lower() == bem for c in customers):
                customers.append(
                    CustomerSummary(
                        email=bem,
                        name=bem.split("@")[0],
                        total_downloads=0,
                        app_version="-",
                        last_seen_at=time.time(),
                        is_banned=True,
                        ban_reason=breason,
                    )
                )
        return AdminOverviewResponse(
            total_customers=len(customers),
            total_downloads=len(local_history),
            cloud_connected=False,
            customers=customers,
            recent_downloads=local_history,
            releases=local_db.list_local_releases(),
            moderators=moderators,
        )

    # --- Live Support Chat & Ticket Sync (Supabase + Local SQLite Fallback) ---

    async def list_tickets(self, user_email: Optional[str], for_role: str) -> list[SupportTicket]:
        await self.purge_expired_closed_tickets()
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    q = f"user_email=eq.{quote(user_email, safe='')}&" if user_email else ""
                    resp = await client.get(
                        f"{url}/rest/v1/support_tickets?{q}category=neq.ban&category=neq.moderator&order=updated_at.desc",
                        headers=self._headers(key),
                    )
                    if resp.status_code == 200:
                        rows = resp.json()
                        tickets: list[SupportTicket] = []
                        for r in rows:
                            if r.get("status") in ("banned", "moderator") or r.get("category") in ("ban", "moderator"):
                                continue
                            unread_col = "seen_by_user" if for_role == "user" else "seen_by_admin"
                            sender_filter = "admin" if for_role == "user" else "user"
                            m_resp = await client.get(
                                f"{url}/rest/v1/support_messages?ticket_id=eq.{r['id']}&sender_role=eq.{sender_filter}&{unread_col}=eq.false&select=id",
                                headers=self._headers(key),
                            )
                            unread = len(m_resp.json()) if m_resp.status_code == 200 else 0
                            tickets.append(
                                SupportTicket(
                                    id=r["id"],
                                    user_email=r["user_email"],
                                    user_name=r["user_name"],
                                    user_avatar=r.get("user_avatar"),
                                    subject=r.get("subject") or "Live Support",
                                    category=r.get("category") or "support",
                                    status=r.get("status") or "waiting",
                                    admin_joined=bool(r.get("admin_joined", False)),
                                    admin_name=r.get("admin_name"),
                                    admin_last_seen_at=r.get("admin_last_seen_at"),
                                    user_last_seen_at=r.get("user_last_seen_at"),
                                    last_message_preview=r.get("last_message_preview") or "",
                                    unread_count=unread,
                                    updated_at=float(r.get("updated_at") or time.time()),
                                    created_at=float(r.get("created_at") or time.time()),
                                )
                            )
                        return tickets
            except Exception:
                pass
        return local_db.list_tickets(user_email=user_email, for_role=for_role)

    async def create_ticket(
        self,
        user: UserProfile,
        subject: str,
        category: str,
        initial_message: Optional[str],
        initial_image_data: Optional[str] = None,
    ) -> TicketThreadResponse:
        clean_img = _validate_image_data(initial_image_data)
        clean_text = (initial_message or "").strip()
        preview = (
            f"📷 Screenshot · {clean_text[:90]}"
            if clean_img and clean_text
            else ("📷 Screenshot" if clean_img else clean_text[:120])
        )
        now = time.time()
        ticket = SupportTicket(
            id=f"tkt_{uuid.uuid4().hex[:10]}",
            user_email=user.email,
            user_name=user.name,
            user_avatar=user.avatar_url,
            subject=subject.strip() or "Live Support",
            category=category,  # type: ignore[arg-type]
            status="waiting",
            admin_joined=False,
            user_last_seen_at=now,
            last_message_preview=preview,
            updated_at=now,
            created_at=now,
        )
        local_db.upsert_ticket(ticket)

        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.post(
                        f"{url}/rest/v1/support_tickets",
                        headers=self._headers(key),
                        json=ticket.model_dump(exclude={"unread_count"}),
                    )
            except Exception:
                pass

        messages: list[SupportMessage] = []
        if clean_text or clean_img:
            msg = await self.send_message(
                ticket_id=ticket.id,
                sender=user,
                sender_role="user",
                body=clean_text,
                image_data=clean_img,
            )
            messages.append(msg)

        return TicketThreadResponse(ticket=ticket, messages=messages)

    async def get_thread(self, ticket_id: str, viewer: UserProfile, viewer_role: str) -> TicketThreadResponse:
        now = time.time()
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    # Mark opposite side's messages as seen & update last seen
                    if viewer_role == "admin":
                        await client.patch(
                            f"{url}/rest/v1/support_messages?ticket_id=eq.{ticket_id}&sender_role=eq.user",
                            headers=self._headers(key),
                            json={"seen_by_admin": True},
                        )
                        await client.patch(
                            f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}",
                            headers=self._headers(key),
                            json={
                                "admin_joined": True,
                                "admin_last_seen_at": now,
                            },
                        )
                        await client.patch(
                            f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}&admin_name=is.null",
                            headers=self._headers(key),
                            json={"admin_name": "Support Team"},
                        )
                        await client.patch(
                            f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}&status=eq.waiting",
                            headers=self._headers(key),
                            json={"status": "active"},
                        )
                    else:
                        await client.patch(
                            f"{url}/rest/v1/support_messages?ticket_id=eq.{ticket_id}&sender_role=eq.admin",
                            headers=self._headers(key),
                            json={"seen_by_user": True},
                        )
                        await client.patch(
                            f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}",
                            headers=self._headers(key),
                            json={"user_last_seen_at": now},
                        )

                    t_resp = await client.get(
                        f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}",
                        headers=self._headers(key),
                    )
                    m_resp = await client.get(
                        f"{url}/rest/v1/support_messages?ticket_id=eq.{ticket_id}&order=created_at.asc",
                        headers=self._headers(key),
                    )
                    if t_resp.status_code == 200 and t_resp.json():
                        r = t_resp.json()[0]
                        ticket = SupportTicket(
                            id=r["id"],
                            user_email=r["user_email"],
                            user_name=r["user_name"],
                            user_avatar=r.get("user_avatar"),
                            subject=r.get("subject") or "Live Support",
                            category=r.get("category") or "support",
                            status=r.get("status") or "waiting",
                            admin_joined=bool(r.get("admin_joined", False)),
                            admin_name=r.get("admin_name"),
                            admin_last_seen_at=r.get("admin_last_seen_at"),
                            user_last_seen_at=r.get("user_last_seen_at"),
                            last_message_preview=r.get("last_message_preview") or "",
                            updated_at=float(r.get("updated_at") or now),
                            created_at=float(r.get("created_at") or now),
                        )
                        msgs = [
                            _unpack_message(m)
                            for m in (m_resp.json() if m_resp.status_code == 200 else [])
                        ]
                        return TicketThreadResponse(ticket=ticket, messages=msgs)
            except Exception:
                pass

        local_db.mark_ticket_seen(ticket_id, viewer_role, viewer.name)
        t = local_db.get_ticket(ticket_id)
        if not t:
            raise ValueError("Ticket not found")
        unpacked = [_unpack_message(m.model_dump()) for m in local_db.list_messages(ticket_id)]
        return TicketThreadResponse(ticket=t, messages=unpacked)

    async def send_message(
        self,
        ticket_id: str,
        sender: UserProfile,
        sender_role: str,
        body: str,
        image_data: Optional[str] = None,
        sender_alias: Optional[str] = None,
    ) -> SupportMessage:
        clean_img = _validate_image_data(image_data)
        clean_text = (body or "").strip()
        if not clean_text and not clean_img:
            raise ValueError("Message cannot be empty.")

        packed_body = _pack_message_body(clean_text, clean_img)
        preview = (
            f"📷 Screenshot · {clean_text[:90]}"
            if clean_img and clean_text
            else ("📷 Screenshot" if clean_img else clean_text[:120])
        )
        now = time.time()

        t_local = local_db.get_ticket(ticket_id)
        if sender_role == "admin":
            alias = (sender_alias or "").strip() or (t_local.admin_name if t_local and t_local.admin_name else "") or "Support Team"
            effective_name = alias
            effective_email = "support@vdpromax.app"
        else:
            effective_name = sender.name
            effective_email = sender.email

        stored_msg = SupportMessage(
            id=f"msg_{uuid.uuid4().hex[:12]}",
            ticket_id=ticket_id,
            sender_role="admin" if sender_role == "admin" else "user",
            sender_name=effective_name,
            sender_email=effective_email,
            body=packed_body,
            seen_by_admin=(sender_role == "admin"),
            seen_by_user=(sender_role == "user"),
            created_at=now,
        )
        local_db.add_message(stored_msg)
        # Keep clean preview in local SQLite ticket row
        if t_local:
            t_local.last_message_preview = preview
            t_local.updated_at = now
            if sender_role == "admin":
                t_local.admin_name = effective_name
                t_local.admin_joined = True
                t_local.admin_last_seen_at = now
            local_db.upsert_ticket(t_local)
        if sender_role == "admin":
            local_db.mark_ticket_seen(ticket_id, "admin", effective_name)

        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    await client.post(
                        f"{url}/rest/v1/support_messages",
                        headers=self._headers(key),
                        json=stored_msg.model_dump(exclude={"image_data"}),
                    )
                    patch_payload: dict = {
                        "last_message_preview": preview,
                        "updated_at": now,
                    }
                    if sender_role == "admin":
                        patch_payload.update(
                            {
                                "admin_joined": True,
                                "admin_name": effective_name,
                                "admin_last_seen_at": now,
                                "status": "active",
                            }
                        )
                    else:
                        patch_payload["user_last_seen_at"] = now
                    await client.patch(
                        f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}",
                        headers=self._headers(key),
                        json=patch_payload,
                    )
            except Exception:
                pass

        return SupportMessage(
            id=stored_msg.id,
            ticket_id=stored_msg.ticket_id,
            sender_role=stored_msg.sender_role,
            sender_name=stored_msg.sender_name,
            sender_email=stored_msg.sender_email,
            body=clean_text,
            image_data=clean_img,
            seen_by_admin=stored_msg.seen_by_admin,
            seen_by_user=stored_msg.seen_by_user,
            created_at=stored_msg.created_at,
        )

    async def set_ticket_alias(self, ticket_id: str, alias: str) -> None:
        clean_alias = alias.strip() or "Support Team"
        t = local_db.get_ticket(ticket_id)
        if t:
            t.admin_name = clean_alias
            local_db.upsert_ticket(t)
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.patch(
                        f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}",
                        headers=self._headers(key),
                        json={"admin_name": clean_alias},
                    )
            except Exception:
                pass

    async def set_ticket_status(self, ticket_id: str, status: str) -> None:
        now = time.time()
        t = local_db.get_ticket(ticket_id)
        if t:
            t.status = status  # type: ignore[assignment]
            t.updated_at = now
            local_db.upsert_ticket(t)
        url, key = self._creds()
        if url and key:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.patch(
                        f"{url}/rest/v1/support_tickets?id=eq.{ticket_id}",
                        headers=self._headers(key),
                        json={"status": status, "updated_at": now},
                    )
            except Exception:
                pass

    async def purge_expired_closed_tickets(self, days: int = 30) -> None:
        max_age = days * 86400
        local_db.purge_old_closed_tickets(max_age)
        url, key = self._creds()
        if url and key:
            cutoff = time.time() - max_age
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.delete(
                        f"{url}/rest/v1/support_tickets?status=in.(resolved,archived)&updated_at=lt.{cutoff}",
                        headers=self._headers(key),
                    )
            except Exception:
                pass

    async def resolve_ticket(self, ticket_id: str) -> None:
        await self.set_ticket_status(ticket_id, "resolved")

    async def archive_ticket(self, ticket_id: str) -> None:
        await self.set_ticket_status(ticket_id, "archived")

    async def reopen_ticket(self, ticket_id: str) -> None:
        await self.set_ticket_status(ticket_id, "active")


cloud_service = CloudSyncService()
