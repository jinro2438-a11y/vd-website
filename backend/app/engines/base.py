from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlparse

from ..models import PlatformId


@dataclass
class ExtractionResult:
    raw_info: dict[str, Any]
    engine_name: str
    platform: PlatformId
    preview_url: Optional[str] = None
    is_direct_stream: bool = False
    warnings: list[str] = field(default_factory=list)


class ExtractionError(Exception):
    def __init__(self, message: str, requires_auth: bool = False, retryable: bool = True):
        super().__init__(message)
        self.requires_auth = requires_auth
        self.retryable = retryable


class EngineStrategy(ABC):
    name: str = "base"
    tier: int = 1
    supported_platforms: tuple[PlatformId, ...] = ("universal",)

    @abstractmethod
    async def extract_info(
        self,
        url: str,
        platform: PlatformId,
        cookie_file: Optional[str] = None,
        browser_cookies: Optional[str] = None,
    ) -> ExtractionResult:
        """Inspect media URL and return normalized info dict + metadata."""

    @abstractmethod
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
        """Download selected media to output_template and return resolved file path."""


def detect_platform(url: str, hint: Optional[PlatformId] = None) -> PlatformId:
    host = (urlparse(url).hostname or "").lower()
    if any(k in host for k in ("youtube.com", "youtu.be", "youtube-nocookie.com")):
        return "youtube"
    if any(k in host for k in ("facebook.com", "fb.watch", "fb.com")):
        return "facebook"
    if any(k in host for k in ("instagram.com", "instagr.am")):
        return "instagram"
    if "tiktok.com" in host:
        return "tiktok"
    if any(k in host for k in ("twitter.com", "x.com", "t.co")):
        return "x"
    return hint or "universal"
