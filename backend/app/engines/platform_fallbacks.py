from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any, Optional

import httpx
from bs4 import BeautifulSoup

from ..config import FFMPEG_BIN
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


async def _download_with_proxy_fallback(
    fmt: dict[str, Any],
    out_path: Path,
    progress_cb: Optional[Any] = None,
    label: str = "Downloading media stream",
) -> str:
    urls = [u for u in (fmt.get("url"), fmt.get("proxy_url")) if isinstance(u, str) and u.startswith("http")]
    headers = fmt.get("http_headers") or BROWSER_HEADERS
    last_err: Optional[Exception] = None
    for candidate in urls:
        try:
            return await _download_direct_stream(
                candidate,
                headers,
                out_path,
                progress_cb=progress_cb,
                label=label,
            )
        except Exception as exc:
            last_err = exc
            continue
    raise ExtractionError(f"All stream mirrors failed: {last_err}")


def _parse_selector_prefs(format_selector: str) -> tuple[bool, int, bool]:
    """Extract (audio_only, max_height, prefer_save_data) from format_selector."""
    audio_only = format_selector.strip().startswith("bestaudio")
    m = re.search(r"height<=(\d+)", format_selector)
    max_h = int(m.group(1)) if m else 1080
    prefer_save = "av01" in format_selector or "vp0" in format_selector
    return audio_only, max_h, prefer_save


def _pick_video_and_audio(
    formats: list[dict[str, Any]],
    format_selector: str,
) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]], bool]:
    audio_only, max_h, prefer_save = _parse_selector_prefs(format_selector)
    audios = [
        f
        for f in formats
        if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none") and f.get("url")
    ]
    audios.sort(
        key=lambda f: (
            1 if str(f.get("ext")) in ("m4a", "mp4") else 0,
            float(f.get("abr") or f.get("tbr") or 0),
        ),
        reverse=True,
    )
    best_audio = audios[0] if audios else None

    if audio_only:
        if best_audio:
            return None, best_audio, True
        # Fall back to any stream with audio
        with_a = [f for f in formats if f.get("acodec") not in (None, "none") and f.get("url")]
        return (None, with_a[0] if with_a else (formats[0] if formats else None), True)

    videos = [f for f in formats if f.get("vcodec") not in (None, "none") and f.get("url")]
    if not videos:
        return None, best_audio, False

    under = [f for f in videos if (int(f.get("height") or 0) or 720) <= max_h]
    pool = under or videos
    max_avail_h = max(int(f.get("height") or 0) for f in pool)
    best_tier = [f for f in pool if int(f.get("height") or 0) == max_avail_h] or pool

    def _video_score(f: dict[str, Any]) -> tuple:
        vc = str(f.get("vcodec") or "").lower()
        is_lite = ("av01" in vc or "av1" in vc or "vp9" in vc or "vp09" in vc)
        is_h264 = ("avc" in vc or "h264" in vc)
        codec_rank = (1 if is_lite else 0) if prefer_save else (1 if is_h264 else 0)
        has_audio = 1 if f.get("acodec") not in (None, "none") else 0
        return (codec_rank, has_audio, float(f.get("fps") or 30), float(f.get("tbr") or 0))

    best_video = max(best_tier, key=_video_score)
    needs_audio = best_video.get("acodec") in (None, "none")
    return best_video, (best_audio if needs_audio else None), False


async def _run_ffmpeg_cmd(args: list[str]) -> None:
    proc = await asyncio.create_subprocess_exec(
        FFMPEG_BIN,
        "-y",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise ExtractionError(f"FFmpeg mux failed: {stderr.decode(errors='ignore')[-240:]}")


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
        if not formats:
            raise ExtractionError(f"No downloadable stream resolved in {self.name}")

        best_video, best_audio, audio_only = _pick_video_and_audio(formats, format_selector)

        clip_range = extra_opts.get("vdpm_clip_range") if extra_opts else None

        if audio_only:
            chosen = best_audio or formats[0]
            out_path = Path(output_template.replace("%(ext)s", chosen.get("ext") or "m4a"))
            raw_path = Path(await _download_with_proxy_fallback(
                chosen,
                out_path,
                progress_cb=progress_cb,
                label=f"Downloading audio via {self.name}",
            ))
            if clip_range:
                st, et, _ = clip_range
                trimmed = raw_path.with_name(f"{raw_path.stem}_trim{raw_path.suffix}")
                trim_args = ["-ss", f"{st:.3f}"]
                if et and et > st and et != float("inf"):
                    trim_args.extend(["-i", str(raw_path), "-t", f"{et - st:.3f}"])
                else:
                    trim_args.extend(["-i", str(raw_path)])
                trim_args.extend(["-c", "copy", str(trimmed)])
                await _run_ffmpeg_cmd(trim_args)
                raw_path.unlink(missing_ok=True)
                trimmed.rename(raw_path)
            return str(raw_path)

        if not best_video:
            raise ExtractionError(f"No video stream resolved in {self.name}")

        # Case 1: Single muxed stream (already has audio or no separate audio stream exists)
        if not best_audio:
            out_path = Path(output_template.replace("%(ext)s", best_video.get("ext") or "mp4"))
            raw_path = Path(await _download_with_proxy_fallback(
                best_video,
                out_path,
                progress_cb=progress_cb,
                label=f"Downloading via {self.name}",
            ))
            if clip_range:
                st, et, exact = clip_range
                trimmed = raw_path.with_name(f"{raw_path.stem}_trim.mp4")
                trim_args = ["-ss", f"{st:.3f}", "-i", str(raw_path)]
                if et and et > st and et != float("inf"):
                    trim_args.extend(["-t", f"{et - st:.3f}"])
                if exact:
                    trim_args.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-c:a", "aac", "-b:a", "192k", str(trimmed)])
                else:
                    trim_args.extend(["-c", "copy", "-avoid_negative_ts", "make_zero", str(trimmed)])
                await _run_ffmpeg_cmd(trim_args)
                raw_path.unlink(missing_ok=True)
                trimmed.rename(raw_path)
            return str(raw_path)

        # Case 2: Adaptive video + audio -> parallel download + FFmpeg mux (+ optional trim)
        v_tmp = Path(output_template.replace("%(ext)s", f"vtmp.{best_video.get('ext') or 'mp4'}"))
        a_tmp = Path(output_template.replace("%(ext)s", f"atmp.{best_audio.get('ext') or 'm4a'}"))
        final_ext = merge_output_format or "mp4"
        out_path = Path(output_template.replace("%(ext)s", final_ext))

        def _v_cb(pct: float, lbl: str) -> None:
            if progress_cb:
                progress_cb(min(90.0, pct * 0.85), lbl)

        try:
            await asyncio.gather(
                _download_with_proxy_fallback(best_video, v_tmp, progress_cb=_v_cb, label=f"Downloading video via {self.name}"),
                _download_with_proxy_fallback(best_audio, a_tmp, progress_cb=None, label=f"Downloading audio via {self.name}"),
            )
            if progress_cb:
                progress_cb(94.0, "Muxing video & audio streams")
            mux_args: list[str] = []
            if clip_range:
                st, et, _ = clip_range
                mux_args.extend(["-ss", f"{st:.3f}", "-i", str(v_tmp), "-ss", f"{st:.3f}", "-i", str(a_tmp)])
                if et and et > st and et != float("inf"):
                    mux_args.extend(["-t", f"{et - st:.3f}"])
            else:
                mux_args.extend(["-i", str(v_tmp), "-i", str(a_tmp)])

            try:
                await _run_ffmpeg_cmd([*mux_args, "-c", "copy", "-movflags", "+faststart", str(out_path)])
            except Exception:
                await _run_ffmpeg_cmd([
                    *mux_args,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path),
                ])
            return str(out_path)
        finally:
            v_tmp.unlink(missing_ok=True)
            a_tmp.unlink(missing_ok=True)


class CobaltMirrorEngine(DirectStreamBaseEngine):
    name = "Cobalt Federated Mirror"
    tier = 4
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
        async with httpx.AsyncClient(timeout=3.5, follow_redirects=True) as client:
            async def _probe(endpoint: str) -> ExtractionResult:
                resp = await client.post(
                    endpoint,
                    headers=headers,
                    json={"url": url, "videoQuality": "1080", "filenameStyle": "basic"},
                )
                if resp.status_code != 200:
                    raise ExtractionError(f"Cobalt {resp.status_code}")
                data = resp.json()
                stream_url = data.get("url")
                if not stream_url:
                    raise ExtractionError("Cobalt empty URL")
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

            tasks = [asyncio.create_task(_probe(ep)) for ep in self.MIRRORS]
            for coro in asyncio.as_completed(tasks):
                try:
                    res = await coro
                    for t in tasks:
                        if not t.done():
                            t.cancel()
                    return res
                except Exception:
                    continue
        raise ExtractionError("Cobalt mirrors unreachable or rate-limited")


def _parse_codecs_from_type(mime_type: str) -> tuple[str, str]:
    low = (mime_type or "").lower()
    m = re.search(r'codecs="([^"]+)"', low)
    codecs = m.group(1) if m else ""
    if low.startswith("audio/"):
        return "none", (codecs or ("opus" if "webm" in low else "aac"))
    if "," in codecs:
        vc, ac = codecs.split(",", 1)
        return vc.strip(), ac.strip()
    return (codecs or "h264"), "none"


def _parse_height(label: Any, size_str: Any) -> tuple[Optional[int], Optional[int]]:
    h: Optional[int] = None
    w: Optional[int] = None
    if isinstance(size_str, str) and "x" in size_str:
        parts = size_str.lower().split("x", 1)
        if parts[0].isdigit() and parts[1].isdigit():
            w, h = int(parts[0]), int(parts[1])
    if h is None and label:
        digits = re.match(r"(\d{3,4})p", str(label).strip().lower())
        if digits:
            h = int(digits.group(1))
    return w, h


def parse_invidious_payload(
    data: dict[str, Any],
    host: str,
    vid: str,
    url: str,
) -> ExtractionResult:
    clean_host = host.rstrip("/")
    formats: list[dict[str, Any]] = []

    for i, fs in enumerate(data.get("formatStreams") or []):
        if not fs.get("url"):
            continue
        w, h = _parse_height(fs.get("qualityLabel"), fs.get("size"))
        itag = str(fs.get("itag") or i)
        proxy_u = f"{clean_host}/latest_version?id={vid}&itag={itag}&local=true"
        formats.append(
            {
                "format_id": f"inv-fs-{itag}",
                "url": fs["url"],
                "proxy_url": proxy_u,
                "ext": (fs.get("container") or "mp4").lower(),
                "width": w,
                "height": h or 720,
                "fps": fs.get("fps"),
                "vcodec": "h264",
                "acodec": "aac",
                "protocol": "https",
            }
        )

    for i, af in enumerate(data.get("adaptiveFormats") or []):
        if not af.get("url"):
            continue
        itag = str(af.get("itag") or f"af{i}")
        mime_type = str(af.get("type") or "")
        vc, ac = _parse_codecs_from_type(mime_type)
        w, h = _parse_height(af.get("qualityLabel"), af.get("size"))
        if vc != "none" and not h:
            continue
        ext = "webm" if "webm" in mime_type.lower() else ("m4a" if vc == "none" else "mp4")
        clen = int(af["clen"]) if str(af.get("clen") or "").isdigit() else None
        bitrate_bps = int(af["bitrate"]) if str(af.get("bitrate") or "").isdigit() else None
        proxy_u = f"{clean_host}/latest_version?id={vid}&itag={itag}&local=true"
        formats.append(
            {
                "format_id": f"inv-af-{itag}",
                "url": af["url"],
                "proxy_url": proxy_u,
                "ext": ext,
                "width": w,
                "height": h,
                "fps": af.get("fps"),
                "vcodec": vc,
                "acodec": ac,
                "filesize": clen,
                "tbr": int(bitrate_bps / 1000) if bitrate_bps and vc != "none" else None,
                "abr": int(bitrate_bps / 1000) if bitrate_bps and vc == "none" else None,
                "protocol": "https",
            }
        )

    if not formats:
        raise ExtractionError("Invidious empty formats")

    subtitles: dict[str, list[dict[str, str]]] = {}
    auto_captions: dict[str, list[dict[str, str]]] = {}
    for cap in data.get("captions") or []:
        code = str(cap.get("language_code") or "").strip()
        cap_url = cap.get("url")
        if not code or not cap_url:
            continue
        full_cap_url = f"{clean_host}{cap_url}" if str(cap_url).startswith("/") else str(cap_url)
        label = str(cap.get("label") or "")
        bucket = auto_captions if "auto" in label.lower() else subtitles
        bucket.setdefault(code, []).append({"url": full_cap_url, "ext": "vtt"})

    thumbs = data.get("videoThumbnails") or []
    best_thumb = next((t.get("url") for t in thumbs if t.get("quality") in ("maxresdefault", "sddefault", "high")), None)
    if not best_thumb and thumbs:
        best_thumb = thumbs[0].get("url")

    muxed_preview = next(
        (f.get("proxy_url") or f["url"] for f in formats if f.get("acodec") != "none" and f.get("vcodec") != "none"),
        None,
    )
    info = {
        "id": vid,
        "title": data.get("title") or f"YouTube {vid}",
        "uploader": data.get("author") or "YouTube",
        "duration": float(data.get("lengthSeconds") or 0),
        "thumbnail": best_thumb,
        "formats": formats,
        "subtitles": subtitles,
        "automatic_captions": auto_captions,
        "webpage_url": url,
    }
    return ExtractionResult(
        raw_info=info,
        engine_name="YouTube Invidious Relay",
        platform="youtube",
        preview_url=muxed_preview,
        is_direct_stream=True,
    )


class YouTubeRelayFallbackEngine(DirectStreamBaseEngine):
    name = "YouTube Piped & Invidious Relay"
    tier = 3
    supported_platforms = ("youtube",)

    PIPED_HOSTS = (
        "https://pipedapi.kavin.rocks",
        "https://api.piped.private.coffee",
        "https://pipedapi.adminforge.de",
    )
    DEFAULT_INVIDIOUS_HOSTS = (
        "https://yt.chocolatemoo53.com",
        "https://inv.nadeko.net",
        "https://invidious.nerdvpn.de",
        "https://invidious.tiekoetter.com",
    )

    _cached_invidious_hosts: list[str] = []
    _cache_ts: float = 0.0

    async def _discover_invidious_hosts(self, client: httpx.AsyncClient) -> list[str]:
        now = time.time()
        if self._cached_invidious_hosts and (now - self._cache_ts) < 600:
            return self._cached_invidious_hosts

        hosts: list[str] = list(self.DEFAULT_INVIDIOUS_HOSTS)
        try:
            r = await client.get("https://api.invidious.io/instances.json", timeout=2.5)
            if r.status_code == 200:
                for entry in r.json():
                    if not (isinstance(entry, list) and len(entry) >= 2 and isinstance(entry[1], dict)):
                        continue
                    domain, meta = entry[0], entry[1]
                    if meta.get("type") == "https" and domain:
                        url_h = f"https://{domain}".rstrip("/")
                        if url_h not in hosts:
                            hosts.append(url_h)
        except Exception:
            pass
        self._cached_invidious_hosts = hosts[:8]
        self._cache_ts = now
        return self._cached_invidious_hosts

    async def _query_piped(self, client: httpx.AsyncClient, host: str, vid: str, url: str) -> ExtractionResult:
        resp = await client.get(f"{host}/streams/{vid}", headers=BROWSER_HEADERS)
        if resp.status_code != 200:
            raise ExtractionError(f"Piped {resp.status_code}")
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
            raise ExtractionError("Piped empty formats")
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

    async def _query_invidious(self, client: httpx.AsyncClient, host: str, vid: str, url: str) -> ExtractionResult:
        last_status = "err"
        for attempt in range(2):
            resp = await client.get(f"{host}/api/v1/videos/{vid}", headers=BROWSER_HEADERS)
            if resp.status_code != 200:
                last_status = str(resp.status_code)
                raise ExtractionError(f"{host}: HTTP {last_status}")
            data = resp.json()
            try:
                return parse_invidious_payload(data, host, vid, url)
            except ExtractionError:
                last_status = "empty_formats"
                if attempt == 0:
                    await asyncio.sleep(0.4)
                    continue
        raise ExtractionError(f"{host}: {last_status}")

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

        errs: list[str] = []
        async with httpx.AsyncClient(timeout=4.5, follow_redirects=True) as client:
            inv_hosts = await self._discover_invidious_hosts(client)
            tasks = [
                *[asyncio.create_task(self._query_invidious(client, h, vid, url)) for h in inv_hosts],
                *[asyncio.create_task(self._query_piped(client, h, vid, url)) for h in self.PIPED_HOSTS],
            ]
            try:
                for coro in asyncio.as_completed(tasks):
                    try:
                        res = await coro
                        for t in tasks:
                            if not t.done():
                                t.cancel()
                        return res
                    except Exception as exc:
                        errs.append(str(exc))
                        continue
            finally:
                for t in tasks:
                    if not t.done():
                        t.cancel()

        raise ExtractionError(f"YouTube relays unavailable ({'; '.join(errs[:4])})")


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
