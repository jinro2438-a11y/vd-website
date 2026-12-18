from __future__ import annotations

import asyncio
import copy
import shutil
from pathlib import Path
from typing import Any, Optional

import yt_dlp

from ..config import ENABLE_LOCAL_BROWSER_COOKIES, FFMPEG_BIN
from ..models import PlatformId
from .base import EngineStrategy, ExtractionError, ExtractionResult

AUTH_KEYWORDS = (
    "sign in",
    "login required",
    "log in",
    "use --cookies",
    "cookies-from-browser",
    "members-only",
    "private video",
    "this video is private",
    "requested content is not available",
    "confirm your age",
    "inappropriate",
    "http error 401",
    "http error 403",
)


def _is_auth_error(msg: str) -> bool:
    low = msg.lower()
    return any(k in low for k in AUTH_KEYWORDS)


def _pick_preview_url(info: dict[str, Any]) -> Optional[str]:
    formats = info.get("formats") or []
    progressive = [
        f
        for f in formats
        if f.get("url")
        and f.get("vcodec") not in (None, "none")
        and f.get("acodec") not in (None, "none")
        and f.get("protocol", "").startswith("http")
    ]
    if progressive:
        progressive.sort(key=lambda f: abs((f.get("height") or 0) - 480))
        return progressive[0].get("url")
    direct = info.get("url")
    if isinstance(direct, str) and direct.startswith("http"):
        return direct
    return None


def _base_ydl_opts(
    cookie_file: Optional[str] = None,
    browser_cookies: Optional[str] = None,
    for_inspect: bool = False,
) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
        "socket_timeout": 8 if for_inspect else 60,
        "retries": 1 if for_inspect else 10,
        "fragment_retries": 1 if for_inspect else 10,
        "file_access_retries": 2 if for_inspect else 5,
        "concurrent_fragment_downloads": 8,
        "http_chunk_size": 10485760,
        "buffersize": 65536,
        "ffmpeg_location": str(Path(FFMPEG_BIN).parent) if Path(FFMPEG_BIN).is_absolute() else None,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    if opts["ffmpeg_location"] is None:
        opts.pop("ffmpeg_location")
    node_bin = shutil.which("node")
    if not node_bin and Path(FFMPEG_BIN).is_absolute():
        bundled_node = Path(FFMPEG_BIN).parent / "node.exe"
        if bundled_node.exists():
            node_bin = str(bundled_node)
    if node_bin:
        opts["js_runtimes"] = {"node": {"path": node_bin}}
        opts["remote_components"] = ["ejs:github"]
    if cookie_file:
        opts["cookiefile"] = cookie_file
    elif browser_cookies and ENABLE_LOCAL_BROWSER_COOKIES:
        opts["cookiesfrombrowser"] = (browser_cookies.strip().lower(),)
    return opts


class YtDlpPrimaryEngine(EngineStrategy):
    name = "yt-dlp Core High-Fidelity"
    tier = 1
    supported_platforms = ("youtube", "facebook", "instagram", "tiktok", "x", "universal")

    def _platform_opts(self, platform: PlatformId) -> dict[str, Any]:
        if platform == "youtube":
            return {
                "extractor_args": {
                    "youtube": {
                        "player_client": ["default", "-tv"],
                    }
                }
            }
        return {}

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        opts = _base_ydl_opts(cookie_file, browser_cookies, for_inspect=True)
        opts.update(self._platform_opts(platform))
        opts["skip_download"] = True

        def _run() -> dict[str, Any]:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    raise ExtractionError("Empty metadata returned from primary extractor")
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                return copy.deepcopy(info)

        try:
            info = await asyncio.to_thread(_run)
            return ExtractionResult(
                raw_info=info,
                engine_name=self.name,
                platform=platform,
                preview_url=_pick_preview_url(info),
            )
        except Exception as exc:
            msg = str(exc)
            raise ExtractionError(msg, requires_auth=_is_auth_error(msg), retryable=True) from exc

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
        opts = _base_ydl_opts(cookie_file, browser_cookies)
        opts.update(self._platform_opts(platform))
        opts["format"] = format_selector
        opts["outtmpl"] = output_template
        if merge_output_format:
            opts["merge_output_format"] = merge_output_format
        if extra_opts:
            cleaned_extra = {k: v for k, v in extra_opts.items() if not str(k).startswith("vdpm_")}
            opts.update(cleaned_extra)

        if progress_cb:
            def _hook(d: dict[str, Any]) -> None:
                if d.get("status") == "downloading":
                    total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    downloaded = d.get("downloaded_bytes") or 0
                    pct = (downloaded / total * 100.0) if total > 0 else 0.0
                    progress_cb(min(99.0, pct), "Downloading media stream")
                elif d.get("status") == "finished":
                    progress_cb(99.0, "Finalizing media file")

            opts["progress_hooks"] = [_hook]

        def _run() -> str:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                return ydl.prepare_filename(info)

        try:
            return await asyncio.to_thread(_run)
        except Exception as exc:
            msg = str(exc)
            raise ExtractionError(msg, requires_auth=_is_auth_error(msg), retryable=True) from exc


class YtDlpClientRotationEngine(EngineStrategy):
    name = "yt-dlp Multi-Client Rotation"
    tier = 2
    supported_platforms = ("youtube", "facebook", "instagram", "tiktok", "x", "universal")

    def _client_profiles(self, platform: PlatformId) -> list[dict[str, Any]]:
        if platform == "youtube":
            return [
                {"extractor_args": {"youtube": {"player_client": ["android_vr"]}}},
                {"extractor_args": {"youtube": {"player_client": ["ios", "mweb"]}}},
                {"extractor_args": {"youtube": {"player_client": ["tv_simply", "tv_embedded"]}}},
            ]
        if platform == "tiktok":
            return [
                {"extractor_args": {"tiktok": {"api_hostname": ["api16-normal-c-useast1a.tiktokv.com"]}}},
                {"extractor_args": {"tiktok": {"api_hostname": ["api22-normal-c-useast2a.tiktokv.com"]}}},
            ]
        if platform in ("facebook", "instagram", "x"):
            return [
                {
                    "http_headers": {
                        "User-Agent": (
                            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) "
                            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1"
                        )
                    }
                },
            ]
        return [{"force_generic_extractor": False}]

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        profiles = self._client_profiles(platform)

        async def _try_profile(idx: int, profile: dict[str, Any]) -> ExtractionResult:
            opts = _base_ydl_opts(cookie_file, browser_cookies, for_inspect=True)
            opts.update(profile)
            opts["skip_download"] = True

            def _run(o: dict[str, Any] = opts) -> dict[str, Any]:
                with yt_dlp.YoutubeDL(o) as ydl:
                    info = ydl.extract_info(url, download=False)
                    if not info:
                        raise ExtractionError("Empty metadata from rotated client")
                    if "entries" in info and info["entries"]:
                        info = info["entries"][0]
                    return copy.deepcopy(info)

            info = await asyncio.to_thread(_run)
            return ExtractionResult(
                raw_info=info,
                engine_name=f"{self.name} (#{idx + 1})",
                platform=platform,
                preview_url=_pick_preview_url(info),
            )

        tasks = [asyncio.create_task(_try_profile(i, p)) for i, p in enumerate(profiles)]
        last_err: Optional[Exception] = None
        try:
            for coro in asyncio.as_completed(tasks):
                try:
                    res = await coro
                    for t in tasks:
                        if not t.done():
                            t.cancel()
                    return res
                except Exception as exc:
                    last_err = exc
        finally:
            for t in tasks:
                if not t.done():
                    t.cancel()

        msg = str(last_err or "All rotated yt-dlp clients failed")
        raise ExtractionError(msg, requires_auth=_is_auth_error(msg), retryable=True)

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
        last_err: Optional[Exception] = None
        for profile in self._client_profiles(platform):
            opts = _base_ydl_opts(cookie_file, browser_cookies)
            opts.update(profile)
            opts["format"] = format_selector
            opts["outtmpl"] = output_template
            if merge_output_format:
                opts["merge_output_format"] = merge_output_format
            if extra_opts:
                cleaned_extra = {k: v for k, v in extra_opts.items() if not str(k).startswith("vdpm_")}
                opts.update(cleaned_extra)
            if progress_cb:
                def _hook(d: dict[str, Any]) -> None:
                    if d.get("status") == "downloading":
                        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                        downloaded = d.get("downloaded_bytes") or 0
                        pct = (downloaded / total * 100.0) if total > 0 else 0.0
                        progress_cb(min(99.0, pct), "Downloading media stream")
                    elif d.get("status") == "finished":
                        progress_cb(99.0, "Finalizing media file")

                opts["progress_hooks"] = [_hook]

            def _run(o: dict[str, Any] = opts) -> str:
                with yt_dlp.YoutubeDL(o) as ydl:
                    info = ydl.extract_info(url, download=True)
                    if "entries" in info and info["entries"]:
                        info = info["entries"][0]
                    return ydl.prepare_filename(info)

            try:
                return await asyncio.to_thread(_run)
            except Exception as exc:
                last_err = exc
                continue

        msg = str(last_err or "All rotated download profiles failed")
        raise ExtractionError(msg, requires_auth=_is_auth_error(msg), retryable=True)


class YtDlpGenericFallbackEngine(EngineStrategy):
    name = "yt-dlp Generic & Legacy Extractor"
    tier = 7
    supported_platforms = ("universal",)

    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        opts = _base_ydl_opts(cookie_file, browser_cookies)
        opts["force_generic_extractor"] = True
        opts["nocheckcertificate"] = True
        opts["skip_download"] = True

        def _run() -> dict[str, Any]:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    raise ExtractionError("Generic extractor returned empty result")
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                return copy.deepcopy(info)

        try:
            info = await asyncio.to_thread(_run)
            return ExtractionResult(
                raw_info=info,
                engine_name=self.name,
                platform=platform,
                preview_url=_pick_preview_url(info),
            )
        except Exception as exc:
            msg = str(exc)
            raise ExtractionError(msg, requires_auth=_is_auth_error(msg), retryable=True) from exc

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
        opts = _base_ydl_opts(cookie_file, browser_cookies)
        opts["force_generic_extractor"] = True
        opts["nocheckcertificate"] = True
        opts["format"] = "best"
        opts["outtmpl"] = output_template

        def _run() -> str:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                return ydl.prepare_filename(info)

        try:
            return await asyncio.to_thread(_run)
        except Exception as exc:
            raise ExtractionError(str(exc), retryable=True) from exc
