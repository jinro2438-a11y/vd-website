from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

import httpx
from bs4 import BeautifulSoup

from ..models import PlatformId
from .base import EngineStrategy, ExtractionError, ExtractionResult
from .fast_downloader import fast_download_url

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


async def _download_direct_stream(
    url: str,
    headers: dict[str, str],
    out_path: Path,
    progress_cb: Optional[Any] = None,
    label: str = "Downloading media stream",
) -> str:
    try:
        return await fast_download_url(
            url=url,
            headers=headers,
            out_path=out_path,
            progress_cb=progress_cb,
            label=label,
            connections=8,
        )
    except ValueError as exc:
        raise ExtractionError(str(exc)) from exc


class DirectStreamBaseEngine(EngineStrategy):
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
        best = next(
            (f for f in reversed(formats) if f.get("vcodec") != "none" and f.get("url")),
            formats[0] if formats else None,
        )
        if not best or not best.get("url"):
            raise ExtractionError(f"No downloadable stream resolved in {self.name}")

        out_path = Path(output_template.replace("%(ext)s", best.get("ext") or "mp4"))
        return await _download_direct_stream(
            best["url"],
            best.get("http_headers") or BROWSER_HEADERS,
            out_path,
            progress_cb=progress_cb,
            label=f"Downloading via {self.name}",
        )


class CobaltMirrorEngine(DirectStreamBaseEngine):
    name = "Cobalt Federated Mirror"
    tier = 3
    supported_platforms = ("youtube", "facebook", "instagram", "tiktok", "x")

    MIRRORS = (
        "https://api.cobalt.tools/",
        "https://cobalt-api.kwiatekmiki.com/",
    )

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": BROWSER_HEADERS["User-Agent"],
        }
        async with httpx.AsyncClient(timeout=14, follow_redirects=True) as client:
            for endpoint in self.MIRRORS:
                try:
                    resp = await client.post(
                        endpoint,
                        headers=headers,
                        json={"url": url, "videoQuality": "1080", "filenameStyle": "basic"},
                    )
                    if resp.status_code != 200:
                        continue
                    data = resp.json()
                    stream_url = data.get("url")
                    if not stream_url:
                        continue
                    info = {
                        "id": str(abs(hash(url)))[:10],
                        "title": data.get("filename") or f"{platform.title()} Video",
                        "uploader": platform.title(),
                        "duration": 0.0,
                        "thumbnail": None,
                        "formats": [
                            {
                                "format_id": "cobalt-1080",
                                "url": stream_url,
                                "ext": "mp4",
                                "height": 1080,
                                "vcodec": "h264",
                                "acodec": "aac",
                                "protocol": "https",
                            }
                        ],
                        "webpage_url": url,
                    }
                    return ExtractionResult(
                        raw_info=info,
                        engine_name=self.name,
                        platform=platform,
                        preview_url=stream_url,
                        is_direct_stream=True,
                    )
                except Exception:
                    continue
        raise ExtractionError("Cobalt mirrors unreachable or rate-limited")


class YouTubeRelayFallbackEngine(DirectStreamBaseEngine):
    name = "YouTube Piped & Invidious Relay"
    tier = 4
    supported_platforms = ("youtube",)

    PIPED_HOSTS = (
        "https://pipedapi.kavin.rocks",
        "https://api.piped.private.coffee",
        "https://pipedapi.adminforge.de",
    )
    INVIDIOUS_HOSTS = (
        "https://inv.nadeko.net",
        "https://invidious.nerdvpn.de",
    )

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        vid_match = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})", url)
        if not vid_match:
            raise ExtractionError("Could not parse YouTube video ID")
        vid = vid_match.group(1)

        async with httpx.AsyncClient(timeout=14, follow_redirects=True) as client:
            for host in self.PIPED_HOSTS:
                try:
                    resp = await client.get(f"{host}/streams/{vid}", headers=BROWSER_HEADERS)
                    if resp.status_code != 200:
                        continue
                    data = resp.json()
                    formats: list[dict[str, Any]] = []
                    for i, vs in enumerate(data.get("videoStreams") or []):
                        if not vs.get("url"):
                            continue
                        h = int(re.sub(r"\D", "", str(vs.get("quality") or "0")) or 0)
                        formats.append(
                            {
                                "format_id": f"piped-v-{i}",
                                "url": vs["url"],
                                "ext": (vs.get("format") or "mp4").lower(),
                                "height": h,
                                "width": vs.get("width"),
                                "fps": vs.get("fps"),
                                "vcodec": vs.get("codec") or "h264",
                                "acodec": "none" if vs.get("videoOnly") else "aac",
                                "tbr": int((vs.get("bitrate") or 0) / 1000) or None,
                                "protocol": "https",
                            }
                        )
                    for i, aus in enumerate(data.get("audioStreams") or []):
                        if not aus.get("url"):
                            continue
                        formats.append(
                            {
                                "format_id": f"piped-a-{i}",
                                "url": aus["url"],
                                "ext": "m4a",
                                "vcodec": "none",
                                "acodec": aus.get("codec") or "aac",
                                "abr": int((aus.get("bitrate") or 128000) / 1000),
                                "protocol": "https",
                            }
                        )
                    if not formats:
                        continue
                    info = {
                        "id": vid,
                        "title": data.get("title") or f"YouTube {vid}",
                        "uploader": data.get("uploader") or "YouTube",
                        "duration": float(data.get("duration") or 0),
                        "thumbnail": data.get("thumbnailUrl"),
                        "formats": formats,
                        "chapters": [
                            {
                                "title": ch.get("title") or f"Chapter {idx + 1}",
                                "start_time": float(ch.get("start") or 0),
                                "end_time": float(
                                    data["chapters"][idx + 1].get("start")
                                    if idx + 1 < len(data.get("chapters") or [])
                                    else (data.get("duration") or 0)
                                ),
                            }
                            for idx, ch in enumerate(data.get("chapters") or [])
                        ],
                        "webpage_url": url,
                    }
                    return ExtractionResult(
                        raw_info=info,
                        engine_name="YouTube Piped Relay",
                        platform="youtube",
                        preview_url=next(
                            (f["url"] for f in formats if f.get("acodec") != "none" and f.get("vcodec") != "none"),
                            None,
                        ),
                        is_direct_stream=True,
                    )
                except Exception:
                    continue

            for host in self.INVIDIOUS_HOSTS:
                try:
                    resp = await client.get(f"{host}/api/v1/videos/{vid}", headers=BROWSER_HEADERS)
                    if resp.status_code != 200:
                        continue
                    data = resp.json()
                    formats = []
                    for i, fs in enumerate(data.get("formatStreams") or []):
                        if not fs.get("url"):
                            continue
                        h = int(re.sub(r"\D", "", str(fs.get("qualityLabel") or "720")) or 720)
                        formats.append(
                            {
                                "format_id": f"inv-{i}",
                                "url": fs["url"],
                                "ext": "mp4",
                                "height": h,
                                "vcodec": "h264",
                                "acodec": "aac",
                                "protocol": "https",
                            }
                        )
                    if not formats:
                        continue
                    thumbs = data.get("videoThumbnails") or []
                    info = {
                        "id": vid,
                        "title": data.get("title") or f"YouTube {vid}",
                        "uploader": data.get("author") or "YouTube",
                        "duration": float(data.get("lengthSeconds") or 0),
                        "thumbnail": thumbs[0].get("url") if thumbs else None,
                        "formats": formats,
                        "webpage_url": url,
                    }
                    return ExtractionResult(
                        raw_info=info,
                        engine_name="YouTube Invidious Relay",
                        platform="youtube",
                        preview_url=formats[0]["url"],
                        is_direct_stream=True,
                    )
                except Exception:
                    continue

        raise ExtractionError("YouTube relay mirrors unavailable")


class SocialMediaParserEngine(DirectStreamBaseEngine):
    name = "Social Rehydration & Embed Parser"
    tier = 5
    supported_platforms = ("tiktok", "instagram", "facebook")

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        if platform == "tiktok":
            try:
                return await self._extract_tiktok_html(url)
            except Exception:
                return await self._extract_tiktok_tikwm(url)
        return await self._extract_meta_embed(url, platform)

    async def _extract_tiktok_html(self, url: str) -> ExtractionResult:
        async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
            resp = await client.get(url, headers=BROWSER_HEADERS)
            resp.raise_for_status()
            html = resp.text

        m = re.search(
            r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',
            html,
            re.DOTALL,
        )
        if not m:
            raise ExtractionError("TikTok rehydration JSON not found")

        payload = json.loads(m.group(1))
        scope = payload.get("__DEFAULT_SCOPE__", {})
        detail = (scope.get("webapp.video-detail") or {}).get("itemInfo", {}).get("itemStruct")
        if not detail:
            raise ExtractionError("TikTok itemStruct missing")

        video = detail.get("video") or {}
        play_url = video.get("playAddr") or video.get("downloadAddr")
        if not play_url:
            raise ExtractionError("TikTok play URL missing")

        formats = [
            {
                "format_id": "tiktok-direct",
                "url": play_url,
                "ext": "mp4",
                "width": int(video.get("width") or 1080),
                "height": int(video.get("height") or 1920),
                "vcodec": "h264",
                "acodec": "aac",
                "protocol": "https",
                "http_headers": {"Referer": "https://www.tiktok.com/"},
            }
        ]
        info = {
            "id": str(detail.get("id") or "tiktok"),
            "title": detail.get("desc") or "TikTok Video",
            "uploader": (detail.get("author") or {}).get("nickname") or "TikTok Creator",
            "duration": float(video.get("duration") or 0),
            "thumbnail": video.get("cover") or video.get("originCover"),
            "formats": formats,
            "webpage_url": url,
        }
        return ExtractionResult(
            raw_info=info,
            engine_name="TikTok Rehydration Parser",
            platform="tiktok",
            preview_url=play_url,
            is_direct_stream=True,
        )

    async def _extract_tiktok_tikwm(self, url: str) -> ExtractionResult:
        async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
            resp = await client.post("https://www.tikwm.com/api/", data={"url": url, "hd": 1})
            resp.raise_for_status()
            body = resp.json()
        data = body.get("data") or {}
        play = data.get("hdplay") or data.get("play")
        if not play:
            raise ExtractionError("TikWM fallback returned no playable stream")
        info = {
            "id": str(data.get("id") or "tiktok"),
            "title": data.get("title") or "TikTok Video",
            "uploader": (data.get("author") or {}).get("nickname") or "TikTok Creator",
            "duration": float(data.get("duration") or 0),
            "thumbnail": data.get("cover"),
            "formats": [
                {
                    "format_id": "tikwm-hd",
                    "url": play,
                    "ext": "mp4",
                    "height": 1080 if data.get("hdplay") else 720,
                    "vcodec": "h264",
                    "acodec": "aac",
                    "protocol": "https",
                }
            ],
            "webpage_url": url,
        }
        return ExtractionResult(
            raw_info=info,
            engine_name="TikTok HD Mirror",
            platform="tiktok",
            preview_url=play,
            is_direct_stream=True,
        )

    async def _extract_meta_embed(self, url: str, platform: PlatformId) -> ExtractionResult:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            resp = await client.get(url, headers=BROWSER_HEADERS)
            resp.raise_for_status()
            html = resp.text

        soup = BeautifulSoup(html, "html.parser")
        og_video = None
        for prop in ("og:video:secure_url", "og:video:url", "og:video"):
            tag = soup.find("meta", attrs={"property": prop})
            if tag and tag.get("content"):
                og_video = tag["content"]
                break
        if not og_video:
            m = re.search(
                r'"(?:video_url|playable_url_quality_hd|playable_url)"\s*:\s*"(https:[^"]+)"',
                html,
            )
            if m:
                og_video = m.group(1).encode("utf-8").decode("unicode_escape").replace(r"\/", "/")

        if not og_video:
            raise ExtractionError(
                f"No public media stream exposed on {platform} embed parser",
                requires_auth="login" in html.lower(),
            )

        title_tag = soup.find("meta", attrs={"property": "og:title"}) or soup.find("title")
        thumb_tag = soup.find("meta", attrs={"property": "og:image"})
        title = (
            title_tag.get("content")
            if title_tag and title_tag.has_attr("content")
            else (title_tag.text if title_tag else f"{platform.title()} Video")
        )
        thumb = thumb_tag.get("content") if thumb_tag else None

        info = {
            "id": str(abs(hash(url)))[:10],
            "title": (title or f"{platform.title()} Video").strip()[:140],
            "uploader": platform.title(),
            "duration": 0.0,
            "thumbnail": thumb,
            "formats": [
                {
                    "format_id": f"{platform}-og-hd",
                    "url": og_video,
                    "ext": "mp4",
                    "height": 720,
                    "vcodec": "h264",
                    "acodec": "aac",
                    "protocol": "https",
                }
            ],
            "webpage_url": url,
        }
        return ExtractionResult(
            raw_info=info,
            engine_name=f"{platform.title()} Meta/Embed Parser",
            platform=platform,
            preview_url=og_video,
            is_direct_stream=True,
        )


class XTwitterMirrorEngine(DirectStreamBaseEngine):
    name = "X Syndication & FxTwitter Mirror"
    tier = 6
    supported_platforms = ("x",)

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        try:
            return await self._extract_syndication(url)
        except Exception:
            return await self._extract_fxtwitter(url)

    async def _extract_syndication(self, url: str) -> ExtractionResult:
        m = re.search(r"/status/(\d+)", url)
        if not m:
            raise ExtractionError("Could not parse X status ID")
        tweet_id = m.group(1)
        api_url = f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=4"
        async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
            resp = await client.get(api_url, headers=BROWSER_HEADERS)
            resp.raise_for_status()
            data = resp.json()

        media = data.get("mediaDetails") or []
        formats: list[dict[str, Any]] = []
        thumb = None
        duration = 0.0
        for item in media:
            if item.get("type") in ("video", "animated_gif"):
                thumb = thumb or item.get("media_url_https")
                vinfo = item.get("video_info") or {}
                duration = float(vinfo.get("duration_millis", 0)) / 1000.0
                for idx, v in enumerate(vinfo.get("variants") or []):
                    vurl = v.get("url")
                    if not vurl or v.get("content_type") != "video/mp4":
                        continue
                    dims = re.search(r"/(\d+)x(\d+)/", vurl)
                    formats.append(
                        {
                            "format_id": f"x-mp4-{idx}",
                            "url": vurl,
                            "ext": "mp4",
                            "width": int(dims.group(1)) if dims else None,
                            "height": int(dims.group(2)) if dims else 720,
                            "vcodec": "h264",
                            "acodec": "aac",
                            "tbr": int((v.get("bitrate") or 1000000) / 1000),
                            "protocol": "https",
                        }
                    )
        if not formats:
            raise ExtractionError("No video variants in X syndication")
        formats.sort(key=lambda f: (f.get("height") or 0, f.get("tbr") or 0))
        info = {
            "id": tweet_id,
            "title": (data.get("text") or f"X Video {tweet_id}")[:120],
            "uploader": (data.get("user") or {}).get("name") or "X User",
            "duration": duration,
            "thumbnail": thumb,
            "formats": formats,
            "webpage_url": url,
        }
        return ExtractionResult(
            raw_info=info,
            engine_name="X Syndication Mirror",
            platform="x",
            preview_url=formats[0]["url"],
            is_direct_stream=True,
        )

    async def _extract_fxtwitter(self, url: str) -> ExtractionResult:
        m = re.search(r"(?:twitter\.com|x\.com)/([^/]+)/status/(\d+)", url)
        if not m:
            raise ExtractionError("Invalid X URL for FxTwitter mirror")
        user, status_id = m.group(1), m.group(2)
        async with httpx.AsyncClient(timeout=18, follow_redirects=True) as client:
            resp = await client.get(
                f"https://api.fxtwitter.com/{user}/status/{status_id}",
                headers=BROWSER_HEADERS,
            )
            resp.raise_for_status()
            data = resp.json().get("tweet") or {}
        videos = (data.get("media") or {}).get("videos") or []
        if not videos:
            raise ExtractionError("No videos in FxTwitter payload")
        formats = [
            {
                "format_id": f"fx-{i}",
                "url": v["url"],
                "ext": "mp4",
                "width": v.get("width"),
                "height": v.get("height") or 720,
                "vcodec": "h264",
                "acodec": "aac",
                "protocol": "https",
            }
            for i, v in enumerate(videos)
            if v.get("url")
        ]
        info = {
            "id": status_id,
            "title": (data.get("text") or f"X Video {status_id}")[:120],
            "uploader": (data.get("author") or {}).get("name") or user,
            "duration": float(videos[0].get("duration") or 0),
            "thumbnail": videos[0].get("thumbnail_url"),
            "formats": formats,
            "webpage_url": url,
        }
        return ExtractionResult(
            raw_info=info,
            engine_name="FxTwitter API Mirror",
            platform="x",
            preview_url=formats[0]["url"],
            is_direct_stream=True,
        )
