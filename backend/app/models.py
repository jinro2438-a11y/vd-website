from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

PlatformId = Literal["youtube", "facebook", "instagram", "tiktok", "x", "universal"]
AudioFormat = Literal["mp3", "m4a", "wav"]
JobState = Literal["queued", "extracting", "downloading", "processing", "completed", "failed"]


class InspectRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    platform: Optional[PlatformId] = None
    cookies_txt: Optional[str] = None
    browser_cookies: Optional[str] = None


class QualityTier(BaseModel):
    id: str
    label: str
    sublabel: str
    height: int
    width: Optional[int] = None
    fps: Optional[float] = None
    available: bool = True
    standard_size_bytes: Optional[int] = None
    save_data_size_bytes: Optional[int] = None
    save_data_percent: Optional[int] = None
    standard_codec: Optional[str] = None
    save_data_codec: Optional[str] = None


class AudioOption(BaseModel):
    format: AudioFormat
    label: str
    bitrate_label: str
    size_bytes: Optional[int] = None


class SubtitleTrack(BaseModel):
    lang: str
    name: str
    is_auto: bool = False


class ChapterItem(BaseModel):
    title: str
    start_time: float
    end_time: float


class VideoInspectResponse(BaseModel):
    id: str
    url: str
    platform: PlatformId
    title: str
    channel: str
    duration: float
    thumbnail: Optional[str] = None
    preview_available: bool = False
    engine_used: str
    fallback_chain: list[str] = Field(default_factory=list)
    qualities: list[QualityTier]
    audio_options: list[AudioOption]
    subtitles: list[SubtitleTrack] = Field(default_factory=list)
    chapters: list[ChapterItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ClipPiece(BaseModel):
    start_time: float = Field(..., ge=0)
    end_time: Optional[float] = Field(default=None, ge=0)
    label: Optional[str] = None


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)
    platform: Optional[PlatformId] = None
    quality_id: str = "1080p"
    audio_format: AudioFormat = "mp3"
    save_data: bool = False
    subtitle_lang: Optional[str] = None
    embed_subtitles: bool = False
    subtitles_only: bool = False
    transcript_only: bool = False
    thumbnail_only: bool = False
    pieces: list[ClipPiece] = Field(default_factory=list)
    exact_cut: bool = False
    save_dir: Optional[str] = None
    cookies_txt: Optional[str] = None
    browser_cookies: Optional[str] = None


class OutputArtifact(BaseModel):
    filename: str
    size_bytes: int
    kind: Literal["video", "audio", "subtitles", "transcript", "thumbnail", "archive"]
    download_url: str
    local_path: Optional[str] = None


class JobStatusResponse(BaseModel):
    job_id: str
    status: JobState
    progress: float = 0.0
    stage_label: str = "Queued"
    engine_used: Optional[str] = None
    title: str = "Media Download"
    platform: str = "universal"
    artifacts: list[OutputArtifact] = Field(default_factory=list)
    error: Optional[str] = None
    created_at: float


class EngineHealthItem(BaseModel):
    name: str
    tier: int
    platforms: list[str]
    status: Literal["healthy", "degraded", "offline"]
    success_count: int = 0
    failure_count: int = 0
    last_error: Optional[str] = None


class SystemHealthResponse(BaseModel):
    overall_status: str
    yt_dlp_version: str
    ffmpeg_available: bool
    active_jobs: int
    total_jobs_tracked: int
    last_cleanup_at: Optional[float] = None
    engines: list[EngineHealthItem]


class UserProfile(BaseModel):
    id: str
    email: str
    name: str
    avatar_url: Optional[str] = None
    role: Literal["user", "moderator", "admin"] = "user"
    is_owner: bool = False
    signed_in_at: float


class AppConfigState(BaseModel):
    edition: Literal["user", "admin", "web"] = "web"
    app_version: str
    google_configured: bool
    cloud_configured: bool
    default_download_dir: str
    owner_email: str = ""
    user: Optional[UserProfile] = None
    banned_notice: Optional[str] = None


class HistoryEntry(BaseModel):
    id: str
    user_email: str
    url: str
    title: str
    platform: str
    quality_id: str
    save_data: bool
    total_bytes: int
    file_paths: list[str] = Field(default_factory=list)
    thumbnail: Optional[str] = None
    created_at: float


class ReleaseInfo(BaseModel):
    version: str
    notes: str
    download_url: Optional[str] = None
    filename: Optional[str] = None
    published_at: float
    mandatory: bool = False


class UpdateCheckResponse(BaseModel):
    current_version: str
    latest_version: str
    update_available: bool
    release: Optional[ReleaseInfo] = None


class CustomerSummary(BaseModel):
    email: str
    name: str
    avatar_url: Optional[str] = None
    total_downloads: int = 0
    app_version: str = "1.0.0"
    last_seen_at: float
    is_banned: bool = False
    ban_reason: Optional[str] = None


class BanUserRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    reason: str = Field(default="", max_length=300)


class UnbanUserRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)


class UpdateTicketAliasRequest(BaseModel):
    alias: str = Field(..., min_length=1, max_length=80)


class ModeratorSummary(BaseModel):
    email: str
    added_by: str
    added_at: float


class ModeratorRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)


class AdminOverviewResponse(BaseModel):
    total_customers: int
    total_downloads: int
    cloud_connected: bool
    customers: list[CustomerSummary] = Field(default_factory=list)
    recent_downloads: list[HistoryEntry] = Field(default_factory=list)
    releases: list[ReleaseInfo] = Field(default_factory=list)
    moderators: list[ModeratorSummary] = Field(default_factory=list)


class IntegrationsConfigUpdate(BaseModel):
    google_client_id: Optional[str] = None
    google_client_secret: Optional[str] = None
    admin_emails: Optional[str] = None
    supabase_url: Optional[str] = None
    supabase_key: Optional[str] = None
    github_releases_repo: Optional[str] = None
    github_token: Optional[str] = None


class SupportMessage(BaseModel):
    id: str
    ticket_id: str
    sender_role: Literal["user", "admin"]
    sender_name: str
    sender_email: str
    body: str = ""
    image_data: Optional[str] = None
    seen_by_admin: bool = False
    seen_by_user: bool = False
    created_at: float


class SupportTicket(BaseModel):
    id: str
    user_email: str
    user_name: str
    user_avatar: Optional[str] = None
    subject: str = "Live Support"
    category: Literal["support", "feedback", "bug"] = "support"
    status: Literal["waiting", "active", "resolved", "archived"] = "waiting"
    admin_joined: bool = False
    admin_name: Optional[str] = None
    admin_last_seen_at: Optional[float] = None
    user_last_seen_at: Optional[float] = None
    last_message_preview: str = ""
    unread_count: int = 0
    updated_at: float
    created_at: float


class CreateTicketRequest(BaseModel):
    subject: str = "Live Support"
    category: Literal["support", "feedback", "bug"] = "support"
    initial_message: Optional[str] = None
    initial_image_data: Optional[str] = Field(default=None, max_length=2_500_000)


class SendChatMessageRequest(BaseModel):
    ticket_id: str
    body: str = Field(default="", max_length=4000)
    image_data: Optional[str] = Field(default=None, max_length=2_500_000)
    sender_alias: Optional[str] = Field(default=None, max_length=80)


class TicketThreadResponse(BaseModel):
    ticket: SupportTicket
    messages: list[SupportMessage] = Field(default_factory=list)
