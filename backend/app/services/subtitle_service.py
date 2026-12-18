from __future__ import annotations

import asyncio
import html
import re
from pathlib import Path
from typing import Optional

import httpx
import yt_dlp

from ..config import ENABLE_LOCAL_BROWSER_COOKIES

TIMECODE_RE = re.compile(r"^\d{2}:\d{2}[:.]\d{2,3}\s*-->\s*\d{2}:\d{2}[:.]\d{2,3}")


def srt_or_vtt_to_transcript(content: str) -> str:
    lines: list[str] = []
    last_line = ""
    for raw in content.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE")):
            continue
        if line.isdigit():
            continue
        if TIMECODE_RE.match(line):
            continue
        # Strip inline VTT/SRT formatting tags
        clean = re.sub(r"<[^>]+>", "", line)
        clean = html.unescape(clean).strip()
        if not clean or clean == last_line:
            continue
        last_line = clean
        lines.append(clean)
    return "\n".join(lines)


async def fetch_subtitle_files(
    url: str,
    lang: str,
    output_dir: Path,
    base_name: str,
    cookie_file: Optional[str] = None,
    browser_cookies: Optional[str] = None,
    raw_info: Optional[dict] = None,
) -> tuple[Optional[Path], Optional[Path]]:
    """
    Downloads subtitle in SRT/VTT and produces clean plain-text transcript.
    Returns (sub_path, txt_path).
    """
    out_tmpl = str(output_dir / f"{base_name}.%(ext)s")
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": [lang],
        "subtitlesformat": "srt/vtt/best",
        "outtmpl": out_tmpl,
        "convertsubtitles": "srt",
        "socket_timeout": 12,
        "retries": 2,
    }
    if cookie_file:
        opts["cookiefile"] = cookie_file
    elif browser_cookies and ENABLE_LOCAL_BROWSER_COOKIES:
        opts["cookiesfrombrowser"] = (browser_cookies.strip().lower(),)

    def _run() -> None:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

    try:
        await asyncio.to_thread(_run)
    except Exception:
        pass

    srt_candidates = sorted(output_dir.glob(f"{base_name}*.srt"))
    vtt_candidates = sorted(output_dir.glob(f"{base_name}*.vtt"))

    sub_path: Optional[Path] = srt_candidates[0] if srt_candidates else (vtt_candidates[0] if vtt_candidates else None)

    # Relay fallback: fetch caption URL directly from raw_info if yt-dlp couldn't download it
    if not sub_path and raw_info:
        tracks = (raw_info.get("subtitles") or {}).get(lang) or (raw_info.get("automatic_captions") or {}).get(lang) or []
        cap_url = next((t.get("url") for t in tracks if isinstance(t, dict) and t.get("url")), None)
        if cap_url:
            try:
                async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
                    resp = await client.get(cap_url, headers={"User-Agent": "Mozilla/5.0"})
                    if resp.status_code == 200 and resp.text.strip():
                        vtt_target = output_dir / f"{base_name}.{lang}.vtt"
                        vtt_target.write_text(resp.text, encoding="utf-8")
                        sub_path = vtt_target
            except Exception:
                pass

    if not sub_path:
        return None, None

    raw_text = sub_path.read_text(encoding="utf-8", errors="ignore")
    transcript_text = srt_or_vtt_to_transcript(raw_text)
    txt_path = output_dir / f"{base_name}_{lang}.txt"
    txt_path.write_text(transcript_text, encoding="utf-8")

    return sub_path, txt_path
