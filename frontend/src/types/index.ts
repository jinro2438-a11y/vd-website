export type PlatformId =
  | "youtube"
  | "facebook"
  | "instagram"
  | "tiktok"
  | "x"
  | "universal";

export type AudioFormat = "mp3" | "m4a" | "wav";

export type JobState =
  | "queued"
  | "extracting"
  | "downloading"
  | "processing"
  | "completed"
  | "failed";

export interface QualityTier {
  id: string;
  label: string;
  sublabel: string;
  height: number;
  width?: number | null;
  fps?: number | null;
  available: boolean;
  standard_size_bytes?: number | null;
  save_data_size_bytes?: number | null;
  save_data_percent?: number | null;
  standard_codec?: string | null;
  save_data_codec?: string | null;
}

export interface AudioOption {
  format: AudioFormat;
  label: string;
  bitrate_label: string;
  size_bytes?: number | null;
}

export interface SubtitleTrack {
  lang: string;
  name: string;
  is_auto: boolean;
}

export interface ChapterItem {
  title: string;
  start_time: number;
  end_time: number;
}

export interface VideoInspectResponse {
  id: string;
  url: string;
  platform: PlatformId;
  title: string;
  channel: string;
  duration: number;
  thumbnail?: string | null;
  preview_available: boolean;
  engine_used: string;
  fallback_chain: string[];
  qualities: QualityTier[];
  audio_options: AudioOption[];
  subtitles: SubtitleTrack[];
  chapters: ChapterItem[];
  warnings: string[];
}

export interface ClipPiece {
  id: string;
  start_time: number;
  end_time: number | null;
  label?: string;
}

export interface DownloadRequest {
  url: string;
  platform?: PlatformId;
  quality_id: string;
  audio_format: AudioFormat;
  save_data: boolean;
  subtitle_lang?: string | null;
  embed_subtitles: boolean;
  subtitles_only: boolean;
  transcript_only: boolean;
  thumbnail_only: boolean;
  pieces: Array<{
    start_time: number;
    end_time: number | null;
    label?: string;
  }>;
  exact_cut: boolean;
  save_dir?: string | null;
  cookies_txt?: string | null;
  browser_cookies?: string | null;
}

export interface OutputArtifact {
  filename: string;
  size_bytes: number;
  kind: "video" | "audio" | "subtitles" | "transcript" | "thumbnail" | "archive";
  download_url: string;
  local_path?: string | null;
}

export interface JobStatusResponse {
  job_id: string;
  status: JobState;
  progress: number;
  stage_label: string;
  engine_used?: string | null;
  title: string;
  platform: string;
  artifacts: OutputArtifact[];
  error?: string | null;
  created_at: number;
}

export interface UserProfile {
  id: string;
  email: string;
  name: string;
  avatar_url?: string | null;
  role: "user" | "moderator" | "admin";
  is_owner?: boolean;
  signed_in_at: number;
}

export interface AppConfigState {
  edition: "user" | "admin" | "web";
  app_version: string;
  google_configured: boolean;
  cloud_configured: boolean;
  default_download_dir: string;
  owner_email?: string;
  user?: UserProfile | null;
  banned_notice?: string | null;
}

export interface HistoryEntry {
  id: string;
  user_email: string;
  url: string;
  title: string;
  platform: string;
  quality_id: string;
  save_data: boolean;
  total_bytes: number;
  file_paths: string[];
  thumbnail?: string | null;
  created_at: number;
}

export interface ReleaseInfo {
  version: string;
  notes: string;
  download_url?: string | null;
  filename?: string | null;
  published_at: number;
  mandatory: boolean;
}

export interface UpdateCheckResponse {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  release?: ReleaseInfo | null;
}

export interface CustomerSummary {
  email: string;
  name: string;
  avatar_url?: string | null;
  total_downloads: number;
  app_version: string;
  last_seen_at: number;
  is_banned?: boolean;
  ban_reason?: string | null;
}

export interface ModeratorSummary {
  email: string;
  added_by: string;
  added_at: number;
}

export interface AdminOverviewResponse {
  total_customers: number;
  total_downloads: number;
  cloud_connected: boolean;
  customers: CustomerSummary[];
  recent_downloads: HistoryEntry[];
  releases: ReleaseInfo[];
  moderators?: ModeratorSummary[];
}

export interface IntegrationsConfigState {
  google_client_id: string;
  google_client_secret_set: boolean;
  admin_emails: string;
  supabase_url: string;
  supabase_key_set: boolean;
  github_releases_repo: string;
  github_token_set: boolean;
}

export interface SupportMessage {
  id: string;
  ticket_id: string;
  sender_role: "user" | "admin";
  sender_name: string;
  sender_email: string;
  body: string;
  image_data?: string | null;
  seen_by_admin: boolean;
  seen_by_user: boolean;
  created_at: number;
}

export interface SupportTicket {
  id: string;
  user_email: string;
  user_name: string;
  user_avatar?: string | null;
  subject: string;
  category: "support" | "feedback" | "bug";
  status: "waiting" | "active" | "resolved" | "archived";
  admin_joined: boolean;
  admin_name?: string | null;
  admin_last_seen_at?: number | null;
  user_last_seen_at?: number | null;
  last_message_preview: string;
  unread_count: number;
  updated_at: number;
  created_at: number;
}

export interface TicketThreadResponse {
  ticket: SupportTicket;
  messages: SupportMessage[];
}
