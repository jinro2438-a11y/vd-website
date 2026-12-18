from __future__ import annotations

import asyncio
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Optional
from urllib.parse import quote

import httpx
from yt_dlp.utils import download_range_func

from ..config import FFMPEG_BIN, FFPROBE_BIN, SESSIONS_DIR
from ..engines.orchestrator import orchestrator
from ..models import ClipPiece, DownloadRequest, OutputArtifact
from .format_analyzer import build_ytdlp_format_selector
from .subtitle_service import fetch_subtitle_files


def safe_filename(name: str, max_len: int = 80) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|#%&+\[\]{}\r\n\t]+', "_", name).strip(" ._")
    return (cleaned or "media")[:max_len]


def _resolve_downloaded_file(job_dir: Path, expected_path: Path, prefix: str) -> Path:
    if expected_path.exists() and expected_path.stat().st_size > 0:
        return expected_path
    # Check common post-merge extensions first (.mp4, .mkv, .webm, .m4a)
    for ext in (".mp4", ".mkv", ".webm", ".m4a", ".mp3", ".wav"):
        candidate = expected_path.with_suffix(ext)
        if candidate.exists() and candidate.stat().st_size > 0:
            return candidate
    for item in sorted(job_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if item.is_file() and item.name.startswith(prefix) and not item.name.endswith(".part"):
            if item.stat().st_size > 0:
                return item
    raise RuntimeError("Downloaded media file was not found on disk")


def _normalize_cookies_to_netscape(raw: str) -> str:
    text = raw.strip()
    if "# Netscape HTTP Cookie File" in text or "\t" in text:
        return text if text.startswith("# Netscape") else f"# Netscape HTTP Cookie File\n{text}"
    # Fallback: parse single-line `k1=v1; k2=v2` cookie header into wildcard Netscape format
    lines = ["# Netscape HTTP Cookie File"]
    for part in text.split(";"):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        lines.append(f".youtube.com\tTRUE\t/\tTRUE\t0\t{k.strip()}\t{v.strip()}")
    return "\n".join(lines) + "\n"


@contextmanager
def ephemeral_cookie_file(cookies_txt: Optional[str]) -> Iterator[Optional[str]]:
    if not cookies_txt or not cookies_txt.strip():
        yield None
        return
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".txt",
        dir=SESSIONS_DIR,
        delete=False,
    ) as tmp:
        tmp.write(_normalize_cookies_to_netscape(cookies_txt))
        path = Path(tmp.name)
    try:
        yield str(path)
    finally:
        path.unlink(missing_ok=True)


async def _run_ffmpeg(args: list[str]) -> None:
    proc = await asyncio.create_subprocess_exec(
        FFMPEG_BIN,
        "-y",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg error: {stderr.decode(errors='ignore')[-300:]}")


async def _probe_vcodec(path: Path) -> str:
    proc = await asyncio.create_subprocess_exec(
        FFPROBE_BIN,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_name",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await proc.communicate()
    return stdout.decode(errors="ignore").strip().lower()


async def _compress_save_data(source_path: Path, out_path: Path) -> Path:
    await _run_ffmpeg(
        [
            "-i",
            str(source_path),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "27",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(out_path),
        ]
    )
    return out_path


async def _convert_audio(source_path: Path, target_path: Path, audio_format: str) -> Path:
    if audio_format == "mp3":
        args = ["-i", str(source_path), "-vn", "-c:a", "libmp3lame", "-b:a", "320k", str(target_path)]
    elif audio_format == "m4a":
        args = ["-i", str(source_path), "-vn", "-c:a", "aac", "-b:a", "256k", str(target_path)]
    else:
        args = ["-i", str(source_path), "-vn", "-c:a", "pcm_s16le", "-ar", "44100", str(target_path)]
    await _run_ffmpeg(args)
    return target_path


async def _cut_piece(
    source_path: Path,
    target_path: Path,
    piece: ClipPiece,
    exact_cut: bool,
    is_audio_only: bool,
    audio_format: str,
) -> Path:
    args: list[str] = ["-ss", f"{piece.start_time:.3f}"]
    if piece.end_time is not None and piece.end_time > piece.start_time:
        duration = piece.end_time - piece.start_time
        args.extend(["-i", str(source_path), "-t", f"{duration:.3f}"])
    else:
        args.extend(["-i", str(source_path)])

    if is_audio_only:
        if audio_format == "mp3":
            args.extend(["-vn", "-c:a", "libmp3lame", "-b:a", "320k", str(target_path)])
        elif audio_format == "m4a":
            args.extend(["-vn", "-c:a", "aac", "-b:a", "256k", str(target_path)])
        else:
            args.extend(["-vn", "-c:a", "pcm_s16le", "-ar", "44100", str(target_path)])
        await _run_ffmpeg(args)
        return target_path

    if exact_cut:
        args.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(target_path),
            ]
        )
        await _run_ffmpeg(args)
        return target_path

    copy_args = [*args, "-c", "copy", "-avoid_negative_ts", "make_zero", str(target_path)]
    try:
        await _run_ffmpeg(copy_args)
        if target_path.exists() and target_path.stat().st_size > 1024:
            return target_path
    except Exception:
        target_path.unlink(missing_ok=True)

    # Reliable frame-accurate re-encode fallback when stream copy fails near keyframe boundaries
    reencode_args = [
        *args,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(target_path),
    ]
    await _run_ffmpeg(reencode_args)
    return target_path


async def _embed_subtitles_mp4(video_path: Path, sub_path: Path, out_path: Path) -> Path:
    await _run_ffmpeg(
        [
            "-i",
            str(video_path),
            "-i",
            str(sub_path),
            "-c",
            "copy",
            "-c:s",
            "mov_text",
            str(out_path),
        ]
    )
    return out_path


async def _download_thumbnail(thumb_url: str, output_dir: Path, base_name: str) -> Optional[Path]:
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        resp = await client.get(thumb_url)
        if resp.status_code != 200:
            return None
        raw_path = output_dir / f"{base_name}_raw.img"
        raw_path.write_bytes(resp.content)
        jpg_path = output_dir / f"{base_name}_thumbnail.jpg"
        try:
            await _run_ffmpeg(["-i", str(raw_path), "-q:v", "2", str(jpg_path)])
            raw_path.unlink(missing_ok=True)
            return jpg_path
        except Exception:
            jpg_path = output_dir / f"{base_name}_thumbnail.jpg"
            raw_path.rename(jpg_path)
            return jpg_path


async def process_download_job(
    job_id: str,
    req: DownloadRequest,
    job_dir: Path,
    update_cb: Callable[[float, str, Optional[str]], None],
) -> tuple[str, str, list[OutputArtifact]]:
    """
    Executes the full download, subtitle, thumbnail, audio conversion, and clipping workflow.
    Returns (title, engine_used, artifacts).
    """
    job_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[OutputArtifact] = []

    with ephemeral_cookie_file(req.cookies_txt) as cookie_file:
        update_cb(5.0, "Inspecting media & selecting optimal engine", None)
        inspect_res, _ = await orchestrator.inspect(
            url=req.url,
            platform_hint=req.platform,
            cookie_file=cookie_file,
            browser_cookies=req.browser_cookies,
        )
        raw_info = inspect_res.raw_info
        title = str(raw_info.get("title") or "Video")
        base_name = safe_filename(title)
        engine_used = inspect_res.engine_name
        update_cb(15.0, f"Resolved via {engine_used}", engine_used)

        def _make_artifact(path: Path, kind: str) -> OutputArtifact:
            return OutputArtifact(
                filename=path.name,
                size_bytes=path.stat().st_size,
                kind=kind,  # type: ignore[arg-type]
                download_url=f"/api/jobs/{job_id}/files/{quote(path.name)}",
                local_path=str(path),
            )

        # 1. Optional Thumbnail
        if req.thumbnail_only and raw_info.get("thumbnail"):
            update_cb(45.0, "Downloading JPG thumbnail", engine_used)
            thumb_path = await _download_thumbnail(str(raw_info["thumbnail"]), job_dir, base_name)
            if thumb_path and thumb_path.exists():
                artifacts.append(_make_artifact(thumb_path, "thumbnail"))

        # 2. Optional Subtitles / Transcript
        sub_path: Optional[Path] = None
        txt_path: Optional[Path] = None
        if req.subtitle_lang and (req.subtitles_only or req.transcript_only or req.embed_subtitles):
            update_cb(30.0, f"Fetching subtitles ({req.subtitle_lang})", engine_used)
            sub_path, txt_path = await fetch_subtitle_files(
                url=req.url,
                lang=req.subtitle_lang,
                output_dir=job_dir,
                base_name=base_name,
                cookie_file=cookie_file,
                browser_cookies=req.browser_cookies,
                raw_info=raw_info,
            )
            if req.subtitles_only and sub_path and sub_path.exists():
                artifacts.append(_make_artifact(sub_path, "subtitles"))
            if req.transcript_only and txt_path and txt_path.exists():
                artifacts.append(_make_artifact(txt_path, "transcript"))

        # If user only wanted sidecar assets (thumbnail / subtitles / transcript) without video/audio
        sidecar_only = (
            (req.thumbnail_only or req.subtitles_only or req.transcript_only)
            and not req.embed_subtitles
            and not req.pieces
            and req.quality_id == "none"
        )
        if sidecar_only and artifacts:
            update_cb(100.0, "Completed", engine_used)
            return title, engine_used, artifacts

        # 3. Download Main Media (if not strictly sidecar-only mode)
        if req.quality_id != "none":
            is_audio_only = req.quality_id == "audio"
            format_selector = build_ytdlp_format_selector(req.quality_id, req.save_data)
            duration_sec = float(raw_info.get("duration") or 0.0)

            async def _finalize_video_file(src_file: Path, out_video: Path) -> Path:
                if src_file != out_video:
                    if src_file.suffix.lower() != ".mp4":
                        update_cb(85.0, "Remuxing to MP4", engine_used)
                        await _run_ffmpeg(["-i", str(src_file), "-c", "copy", str(out_video)])
                        src_file.unlink(missing_ok=True)
                    else:
                        src_file.rename(out_video)
                if req.save_data:
                    vcodec = await _probe_vcodec(out_video)
                    if vcodec not in ("av1", "vp9"):
                        update_cb(88.0, "Optimizing video size (Save Data)", engine_used)
                        compact_video = out_video.with_name(f"{out_video.stem}_lite.mp4")
                        await _compress_save_data(out_video, compact_video)
                        out_video.unlink(missing_ok=True)
                        out_video = compact_video
                if req.embed_subtitles and sub_path and sub_path.exists():
                    update_cb(92.0, "Embedding subtitles into video", engine_used)
                    subbed_video = out_video.with_name(f"{out_video.stem}_sub.mp4")
                    await _embed_subtitles_mp4(out_video, sub_path, subbed_video)
                    out_video.unlink(missing_ok=True)
                    out_video = subbed_video
                return out_video

            if req.pieces:
                total_pieces = len(req.pieces)
                # Direct remote section downloading avoids pulling multi-hour videos when only clips are needed
                prefer_section_dl = duration_sec >= 900 or total_pieces <= 8
                completed_indices: set[int] = set()

                if prefer_section_dl:
                    for idx, piece in enumerate(req.pieces, start=1):
                        start_t = max(0.0, float(piece.start_time))
                        end_t = (
                            float(piece.end_time)
                            if piece.end_time is not None and piece.end_time > start_t
                            else (duration_sec if duration_sec > start_t else float("inf"))
                        )
                        piece_label = safe_filename(piece.label or f"part_{idx}", 30)
                        piece_prefix = f"{base_name}_{idx:02d}_{piece_label}_sec"
                        piece_tmpl = str(job_dir / f"{piece_prefix}.%(ext)s")

                        def _piece_progress(pct: float, label: str, i: int = idx) -> None:
                            base_p = 20.0 + ((i - 1) / total_pieces) * 70.0
                            span = 70.0 / total_pieces
                            update_cb(base_p + (pct / 100.0) * span, f"Downloading clip {i} of {total_pieces}", engine_used)

                        extra_sec: dict[str, Any] = {
                            "download_ranges": download_range_func(None, [(start_t, end_t)]),
                            "vdpm_clip_range": (start_t, end_t, req.exact_cut),
                        }
                        if req.exact_cut:
                            extra_sec["force_keyframes_at_cuts"] = True

                        try:
                            downloaded_piece_str, engine_used = await orchestrator.download(
                                url=req.url,
                                platform_hint=req.platform,
                                output_template=piece_tmpl,
                                format_selector=format_selector,
                                cookie_file=cookie_file,
                                browser_cookies=req.browser_cookies,
                                merge_output_format=None if is_audio_only else "mp4",
                                progress_cb=_piece_progress,
                                extra_opts=extra_sec,
                            )
                            piece_src = _resolve_downloaded_file(job_dir, Path(downloaded_piece_str), piece_prefix)
                            ext = req.audio_format if is_audio_only else "mp4"
                            out_piece = job_dir / f"{base_name}_{idx:02d}_{piece_label}.{ext}"
                            if is_audio_only:
                                if piece_src.suffix.lower() == f".{req.audio_format}":
                                    piece_src.rename(out_piece)
                                else:
                                    await _convert_audio(piece_src, out_piece, req.audio_format)
                                    piece_src.unlink(missing_ok=True)
                            else:
                                out_piece = await _finalize_video_file(piece_src, out_piece)
                            artifacts.append(_make_artifact(out_piece, "audio" if is_audio_only else "video"))
                            completed_indices.add(idx)
                        except Exception:
                            # Clean partial temp artifacts for this clip and fall back to full-source cutting
                            for stale in job_dir.iterdir():
                                if stale.is_file() and stale.name.startswith(piece_prefix):
                                    stale.unlink(missing_ok=True)
                            break

                remaining = [(idx, p) for idx, p in enumerate(req.pieces, start=1) if idx not in completed_indices]
                if remaining:
                    src_prefix = f"{base_name}_source"
                    out_template = str(job_dir / f"{src_prefix}.%(ext)s")

                    def _dl_progress(pct: float, label: str) -> None:
                        mapped = 20.0 + (pct * 0.55)
                        update_cb(mapped, label, engine_used)

                    downloaded_str, engine_used = await orchestrator.download(
                        url=req.url,
                        platform_hint=req.platform,
                        output_template=out_template,
                        format_selector=format_selector,
                        cookie_file=cookie_file,
                        browser_cookies=req.browser_cookies,
                        merge_output_format=None if is_audio_only else "mp4",
                        progress_cb=_dl_progress,
                    )
                    source_path = _resolve_downloaded_file(job_dir, Path(downloaded_str), src_prefix)

                    for pos_i, (idx, piece) in enumerate(remaining, start=1):
                        pct = 75.0 + ((pos_i - 1) / len(remaining)) * 20.0
                        update_cb(pct, f"Cutting piece {idx} of {total_pieces}", engine_used)
                        piece_label = safe_filename(piece.label or f"part_{idx}", 30)
                        ext = req.audio_format if is_audio_only else "mp4"
                        out_piece = job_dir / f"{base_name}_{idx:02d}_{piece_label}.{ext}"
                        await _cut_piece(
                            source_path=source_path,
                            target_path=out_piece,
                            piece=piece,
                            exact_cut=req.exact_cut,
                            is_audio_only=is_audio_only,
                            audio_format=req.audio_format,
                        )
                        if not is_audio_only and req.embed_subtitles and sub_path and sub_path.exists():
                            subbed = job_dir / f"{base_name}_{idx:02d}_{piece_label}_sub.mp4"
                            await _embed_subtitles_mp4(out_piece, sub_path, subbed)
                            out_piece.unlink(missing_ok=True)
                            out_piece = subbed
                        artifacts.append(_make_artifact(out_piece, "audio" if is_audio_only else "video"))
                    source_path.unlink(missing_ok=True)
            else:
                src_prefix = f"{base_name}_source"
                out_template = str(job_dir / f"{src_prefix}.%(ext)s")

                def _dl_progress(pct: float, label: str) -> None:
                    mapped = 20.0 + (pct * 0.65)
                    update_cb(mapped, label, engine_used)

                downloaded_str, engine_used = await orchestrator.download(
                    url=req.url,
                    platform_hint=req.platform,
                    output_template=out_template,
                    format_selector=format_selector,
                    cookie_file=cookie_file,
                    browser_cookies=req.browser_cookies,
                    merge_output_format=None if is_audio_only else "mp4",
                    progress_cb=_dl_progress,
                )
                source_path = _resolve_downloaded_file(job_dir, Path(downloaded_str), src_prefix)

                if is_audio_only:
                    update_cb(88.0, f"Converting audio to {req.audio_format.upper()}", engine_used)
                    final_audio = job_dir / f"{base_name}.{req.audio_format}"
                    if source_path.suffix.lower() == f".{req.audio_format}":
                        source_path.rename(final_audio)
                    else:
                        await _convert_audio(source_path, final_audio, req.audio_format)
                        source_path.unlink(missing_ok=True)
                    artifacts.append(_make_artifact(final_audio, "audio"))
                else:
                    final_video = job_dir / f"{base_name}_{req.quality_id}.mp4"
                    final_video = await _finalize_video_file(source_path, final_video)
                    artifacts.append(_make_artifact(final_video, "video"))

        # 4. Copy every individual artifact directly into the user's local save directory (no ZIP archive)
        if req.save_dir:
            dest_dir = Path(req.save_dir)
            dest_dir.mkdir(parents=True, exist_ok=True)
            for art in artifacts:
                src = job_dir / art.filename
                if src.exists():
                    dest_file = dest_dir / art.filename
                    if dest_file.exists():
                        dest_file = dest_dir / f"{src.stem}_{job_id[:4]}{src.suffix}"
                    shutil.copy2(src, dest_file)
                    art.local_path = str(dest_file)

        update_cb(100.0, "Completed", engine_used)
        return title, engine_used, artifacts
