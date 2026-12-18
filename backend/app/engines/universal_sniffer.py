from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from ..config import FFMPEG_BIN
from ..models import PlatformId
from .base import EngineStrategy, ExtractionError, ExtractionResult
from .fast_downloader import fast_download_url

SNIFFER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

MEDIA_URL_REGEX = re.compile(
    r'https?://[^\s"\'<>\\]+\.(?:mp4|m3u8|mpd|webm|mov|m4v)(?:\?[^\s"\'<>\\]*)?',
    re.IGNORECASE,
)


def _guess_title(soup: BeautifulSoup, url: str) -> str:
    og_t = soup.find("meta", attrs={"property": "og:title"})
    if og_t and og_t.get("content"):
        return og_t["content"].strip()
    if soup.title and soup.title.text:
        return soup.title.text.strip()
    return urlparse(url).hostname or "Web Video"


class UniversalStreamSnifferEngine(EngineStrategy):
    """Deep HTML/JSON-LD/OG/HLS/DASH media sniffer for arbitrary or unknown sites."""

    name = "Universal Deep Stream Sniffer"
    tier = 8
    supported_platforms = ("universal",)

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        # Handle direct media links right away
        parsed_path = urlparse(url).path.lower()
        if parsed_path.endswith((".mp4", ".webm", ".mov", ".m3u8", ".mpd")):
            ext = parsed_path.rsplit(".", 1)[-1]
            info = {
                "id": str(abs(hash(url)))[:10],
                "title": Path(parsed_path).name or "Direct Media Stream",
                "uploader": urlparse(url).hostname or "Direct Stream",
                "duration": 0.0,
                "thumbnail": None,
                "formats": [
                    {
                        "format_id": "direct-stream",
                        "url": url,
                        "ext": "mp4" if ext in ("m3u8", "mpd") else ext,
                        "height": 1080,
                        "vcodec": "h264",
                        "acodec": "aac",
                        "protocol": "m3u8" if ext == "m3u8" else "https",
                    }
                ],
                "webpage_url": url,
            }
            return ExtractionResult(
                raw_info=info,
                engine_name=self.name,
                platform=platform,
                preview_url=url if ext in ("mp4", "webm") else None,
                is_direct_stream=True,
            )

        async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
            resp = await client.get(url, headers=SNIFFER_HEADERS)
            if resp.status_code in (401, 403):
                raise ExtractionError(
                    f"Target site returned HTTP {resp.status_code} (login or session cookies may be required)",
                    requires_auth=True,
                )
            resp.raise_for_status()
            html = resp.text

        soup = BeautifulSoup(html, "html.parser")
        candidates: list[str] = []

        # 1. OpenGraph & Twitter meta tags
        for attr_name, attr_vals in (
            ("property", ("og:video:secure_url", "og:video:url", "og:video")),
            ("name", ("twitter:player:stream",)),
        ):
            for val in attr_vals:
                tag = soup.find("meta", attrs={attr_name: val})
                if tag and tag.get("content"):
                    candidates.append(urljoin(url, tag["content"].strip()))

        # 2. HTML5 <video> and <source>
        for video_tag in soup.find_all("video"):
            if video_tag.get("src"):
                candidates.append(urljoin(url, video_tag["src"].strip()))
            for src_tag in video_tag.find_all("source"):
                if src_tag.get("src"):
                    candidates.append(urljoin(url, src_tag["src"].strip()))

        # 3. JSON-LD VideoObject
        for script_tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
            try:
                data = json.loads(script_tag.string or "{}")
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if isinstance(item, dict) and item.get("contentUrl"):
                        candidates.append(urljoin(url, str(item["contentUrl"])))
            except Exception:
                continue

        # 4. Regex scan for direct mp4 / m3u8 / mpd / webm URLs in scripts
        for match in MEDIA_URL_REGEX.findall(html):
            clean = match.replace("\\/", "/")
            candidates.append(clean)

        # Deduplicate preserving discovery priority
        seen: set[str] = set()
        unique_candidates: list[str] = []
        for c in candidates:
            if c and c not in seen and c.startswith("http"):
                seen.add(c)
                unique_candidates.append(c)

        if not unique_candidates:
            raise ExtractionError(
                "No public downloadable video streams detected on this page. "
                "If this page requires sign-in, attach session cookies.",
                requires_auth=False,
            )

        formats: list[dict[str, Any]] = []
        for idx, media_url in enumerate(unique_candidates[:10]):
            low = urlparse(media_url).path.lower()
            is_hls = ".m3u8" in low
            is_dash = ".mpd" in low
            formats.append(
                {
                    "format_id": f"sniffed-{idx}",
                    "url": media_url,
                    "ext": "mp4" if (is_hls or is_dash) else (low.rsplit(".", 1)[-1] if "." in low else "mp4"),
                    "height": 1080 if idx == 0 else 720,
                    "vcodec": "h264",
                    "acodec": "aac",
                    "protocol": "m3u8" if is_hls else ("mpd" if is_dash else "https"),
                    "http_headers": {"Referer": url},
                }
            )

        thumb_tag = soup.find("meta", attrs={"property": "og:image"})
        preview = next((f["url"] for f in formats if f["protocol"] == "https"), None)
        info = {
            "id": str(abs(hash(url)))[:10],
            "title": _guess_title(soup, url)[:140],
            "uploader": urlparse(url).hostname or "Web Source",
            "duration": 0.0,
            "thumbnail": urljoin(url, thumb_tag["content"]) if thumb_tag and thumb_tag.get("content") else None,
            "formats": formats,
            "webpage_url": url,
        }
        return ExtractionResult(
            raw_info=info,
            engine_name=self.name,
            platform=platform,
            preview_url=preview,
            is_direct_stream=True,
            warnings=["Resolved via Universal Deep Stream Sniffer fallback."],
        )

    async def download_media(
        self,
        url: str,
        platform: PlatformId,
        output_template: str,
        format_selector: str,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
        merge_output_format: Optional[str] = "mp4",
        progress_cb: Optional[Any] = None,
        extra_opts: Optional[dict[str, Any]] = None,
    ) -> str:
        res = await self.extract_info(url, platform, cookie_file, browser_cookies)
        formats = res.raw_info.get("formats") or []
        chosen = formats[0]
        media_url = chosen["url"]
        out_path = Path(output_template.replace("%(ext)s", chosen.get("ext") or "mp4"))
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # HLS / DASH streams are remuxed via ffmpeg
        if chosen.get("protocol") in ("m3u8", "mpd"):
            cmd = [
                FFMPEG_BIN,
                "-y",
                "-headers",
                f"Referer: {url}\r\nUser-Agent: {SNIFFER_HEADERS['User-Agent']}\r\n",
                "-i",
                media_url,
                "-c",
                "copy",
                "-bsf:a",
                "aac_adtstoasc",
                str(out_path),
            ]
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0 or not out_path.exists():
                raise ExtractionError(f"FFmpeg stream capture failed: {stderr.decode(errors='ignore')[:240]}")
            if progress_cb:
                progress_cb(99.0, "Captured live stream via FFmpeg")
            return str(out_path)

        try:
            return await fast_download_url(
                url=media_url,
                headers={**SNIFFER_HEADERS, "Referer": url},
                out_path=out_path,
                progress_cb=progress_cb,
                label="Downloading media stream",
                connections=8,
            )
        except ValueError as exc:
            raise ExtractionError(f"Sniffed URL returned non-media content ({exc})") from exc
