from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from ..config import FFPROBE_BIN
from ..models import EngineHealthItem, PlatformId
from .base import EngineStrategy, ExtractionError, ExtractionResult, detect_platform
from .platform_fallbacks import (
    CobaltMirrorEngine,
    SocialMediaParserEngine,
    XTwitterMirrorEngine,
    YouTubeRelayFallbackEngine,
)
from .universal_sniffer import UniversalStreamSnifferEngine
from .ytdlp_engine import (
    YtDlpClientRotationEngine,
    YtDlpGenericFallbackEngine,
    YtDlpPrimaryEngine,
)


@dataclass
class EngineMetrics:
    success_count: int = 0
    failure_count: int = 0
    last_error: Optional[str] = None


class ExtractionOrchestrator:
    """
    8-Tier priority-ordered multi-engine silent failover orchestrator.
    Always attempts the highest-priority / highest-fidelity engine first,
    silently switching to backup tiers if an engine fails.
    """

    def __init__(self) -> None:
        self.engines: list[EngineStrategy] = [
            YtDlpPrimaryEngine(),             # Tier 1
            YtDlpClientRotationEngine(),      # Tier 2
            YouTubeRelayFallbackEngine(),     # Tier 3
            CobaltMirrorEngine(),             # Tier 4
            SocialMediaParserEngine(),        # Tier 5
            XTwitterMirrorEngine(),           # Tier 6
            YtDlpGenericFallbackEngine(),     # Tier 7
            UniversalStreamSnifferEngine(),   # Tier 8
        ]
        # Update sniffer tier to 8 so priority order is strictly 1 -> 8
        self.engines[-1].tier = 8
        self.metrics: dict[str, EngineMetrics] = {e.name: EngineMetrics() for e in self.engines}

    def pipeline_for(self, platform: PlatformId) -> list[EngineStrategy]:
        if platform == "universal":
            return sorted(
                [e for e in self.engines if "universal" in e.supported_platforms],
                key=lambda e: e.tier,
            )
        return sorted(
            [e for e in self.engines if platform in e.supported_platforms],
            key=lambda e: e.tier,
        )

    async def inspect(
        self,
        url: str,
        platform_hint: Optional[PlatformId] = None,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> tuple[ExtractionResult, list[str]]:
        platform = detect_platform(url, platform_hint)
        pipeline = self.pipeline_for(platform)
        attempted: list[str] = []
        auth_failures: list[str] = []
        errors: list[str] = []

        if platform == "youtube" and not cookie_file and not browser_cookies:
            # Start YouTube Relay concurrently so cloud/datacenter failover is instant when YouTube blocks yt-dlp
            relay_engine = next((e for e in pipeline if e.name == "YouTube Piped & Invidious Relay"), None)
            primary_engine = next((e for e in pipeline if e.name == "yt-dlp Core High-Fidelity"), None)
            if relay_engine and primary_engine:
                relay_task = asyncio.create_task(
                    relay_engine.extract_info(url=url, platform=platform, cookie_file=None, browser_cookies=None)
                )
                attempted.append(primary_engine.name)
                try:
                    result = await primary_engine.extract_info(
                        url=url,
                        platform=platform,
                        cookie_file=cookie_file,
                        browser_cookies=browser_cookies,
                    )
                    if not relay_task.done():
                        relay_task.cancel()
                    self.metrics[primary_engine.name].success_count += 1
                    self.metrics[primary_engine.name].last_error = None
                    return result, attempted
                except Exception as exc:
                    self.metrics[primary_engine.name].failure_count += 1
                    self.metrics[primary_engine.name].last_error = str(exc)[:200]
                    errors.append(f"{primary_engine.name}: {exc}")

                attempted.append(relay_engine.name)
                try:
                    result = await relay_task
                    self.metrics[relay_engine.name].success_count += 1
                    self.metrics[relay_engine.name].last_error = None
                    return result, attempted
                except Exception as exc:
                    self.metrics[relay_engine.name].failure_count += 1
                    self.metrics[relay_engine.name].last_error = str(exc)[:200]
                    errors.append(f"{relay_engine.name}: {exc}")
                pipeline = [e for e in pipeline if e not in (primary_engine, relay_engine)]

        for engine in pipeline:
            attempted.append(engine.name)
            try:
                result = await engine.extract_info(
                    url=url,
                    platform=platform,
                    cookie_file=cookie_file,
                    browser_cookies=browser_cookies,
                )
                self.metrics[engine.name].success_count += 1
                self.metrics[engine.name].last_error = None
                return result, attempted
            except ExtractionError as exc:
                self.metrics[engine.name].failure_count += 1
                self.metrics[engine.name].last_error = str(exc)[:200]
                errors.append(f"{engine.name}: {exc}")
                if exc.requires_auth:
                    auth_failures.append(str(exc))
            except Exception as exc:
                self.metrics[engine.name].failure_count += 1
                self.metrics[engine.name].last_error = str(exc)[:200]
                errors.append(f"{engine.name}: {exc}")

        if auth_failures and not (cookie_file or browser_cookies):
            raise ExtractionError(
                "This video appears restricted or private on the source platform and cannot be downloaded without access.",
                requires_auth=True,
                retryable=False,
            )

        raise ExtractionError(
            f"Could not extract a downloadable video from this link after trying {len(attempted)} engines.",
            requires_auth=bool(auth_failures),
            retryable=False,
        )

    async def _is_valid_media(self, file_path: str) -> bool:
        p = Path(file_path)
        if not p.exists() or p.stat().st_size == 0:
            return False
        # Quick HTML/text guard before running ffprobe
        try:
            head = p.read_bytes()[:64].lstrip().lower()
            if head.startswith((b"<!doctype", b"<html", b"{")):
                return False
        except Exception:
            return False
        try:
            proc = await asyncio.create_subprocess_exec(
                FFPROBE_BIN,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(p),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            return proc.returncode == 0 and bool(stdout.strip())
        except Exception:
            return p.stat().st_size > 0

    async def download(
        self,
        url: str,
        platform_hint: Optional[PlatformId],
        output_template: str,
        format_selector: str,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
        merge_output_format: Optional[str] = "mp4",
        progress_cb: Optional[Any] = None,
        extra_opts: Optional[dict[str, Any]] = None,
    ) -> tuple[str, str]:
        platform = detect_platform(url, platform_hint)
        pipeline = self.pipeline_for(platform)
        errors: list[str] = []

        if platform == "youtube" and not cookie_file and not browser_cookies:
            # Start YouTube Relay concurrently so cloud/datacenter failover is instant when YouTube blocks yt-dlp
            relay_engine = next((e for e in pipeline if e.name == "YouTube Piped & Invidious Relay"), None)
            primary_engine = next((e for e in pipeline if e.name == "yt-dlp Core High-Fidelity"), None)
            if relay_engine and primary_engine:
                relay_task = asyncio.create_task(
                    relay_engine.extract_info(url=url, platform=platform, cookie_file=None, browser_cookies=None)
                )
                attempted.append(primary_engine.name)
                try:
                    result = await primary_engine.extract_info(
                        url=url,
                        platform=platform,
                        cookie_file=cookie_file,
                        browser_cookies=browser_cookies,
                    )
                    if not relay_task.done():
                        relay_task.cancel()
                    self.metrics[primary_engine.name].success_count += 1
                    self.metrics[primary_engine.name].last_error = None
                    return result, attempted
                except Exception as exc:
                    self.metrics[primary_engine.name].failure_count += 1
                    self.metrics[primary_engine.name].last_error = str(exc)[:200]
                    errors.append(f"{primary_engine.name}: {exc}")

                attempted.append(relay_engine.name)
                try:
                    result = await relay_task
                    self.metrics[relay_engine.name].success_count += 1
                    self.metrics[relay_engine.name].last_error = None
                    return result, attempted
                except Exception as exc:
                    self.metrics[relay_engine.name].failure_count += 1
                    self.metrics[relay_engine.name].last_error = str(exc)[:200]
                    errors.append(f"{relay_engine.name}: {exc}")
                pipeline = [e for e in pipeline if e not in (primary_engine, relay_engine)]

        for engine in pipeline:
            try:
                file_path = await engine.download_media(
                    url=url,
                    platform=platform,
                    output_template=output_template,
                    format_selector=format_selector,
                    cookie_file=cookie_file,
                    browser_cookies=browser_cookies,
                    merge_output_format=merge_output_format,
                    progress_cb=progress_cb,
                    extra_opts=extra_opts,
                )
                if Path(file_path).exists() and not await self._is_valid_media(file_path):
                    Path(file_path).unlink(missing_ok=True)
                    raise ExtractionError(f"{engine.name} produced invalid/corrupted media output")
                self.metrics[engine.name].success_count += 1
                self.metrics[engine.name].last_error = None
                return file_path, engine.name
            except Exception as exc:
                self.metrics[engine.name].failure_count += 1
                self.metrics[engine.name].last_error = str(exc)[:200]
                errors.append(f"{engine.name}: {exc}")

        raise ExtractionError(
            f"Download failed across all fallback engines. Last error: {errors[-1] if errors else 'Unknown error'}",
            retryable=False,
        )

    def health_snapshot(self) -> list[EngineHealthItem]:
        items: list[EngineHealthItem] = []
        for eng in self.engines:
            m = self.metrics[eng.name]
            status = "healthy"
            if m.failure_count > 0 and m.success_count == 0:
                status = "degraded"
            items.append(
                EngineHealthItem(
                    name=eng.name,
                    tier=eng.tier,
                    platforms=list(eng.supported_platforms),
                    status=status,
                    success_count=m.success_count,
                    failure_count=m.failure_count,
                    last_error=m.last_error,
                )
            )
        return items


orchestrator = ExtractionOrchestrator()
