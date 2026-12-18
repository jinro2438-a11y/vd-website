import type { PlatformId } from "../types";

export interface PlatformMeta {
  id: PlatformId;
  name: string;
  tagline: string;
  description: string;
  placeholder: string;
  accentGradient: string;
  glowColor: string;
  badgeText: string;
  capabilities: string[];
  enginesSummary: string;
}

export const PLATFORMS: PlatformMeta[] = [
  {
    id: "youtube",
    name: "YouTube",
    tagline: "4K Studio, Chapters & Subtitles",
    description:
      "Full 480p to 4K downloads, Save Data (AV1/VP9), automatic transcripts, chapters import, and frame-accurate clipping.",
    placeholder: "https://www.youtube.com/watch?v=...",
    accentGradient: "from-red-500 via-rose-500 to-orange-500",
    glowColor: "rgba(239, 68, 68, 0.35)",
    badgeText: "4K · 60fps · Chapters",
    capabilities: ["4K / 2K / 1080p", "AV1 Save Data", "SRT & TXT", "Auto Chapters"],
    enginesSummary: "Web + Android/iOS Client Rotation + Piped Relay",
  },
  {
    id: "tiktok",
    name: "TikTok",
    tagline: "Watermark-Free HD & Audio",
    description:
      "Clean HD TikTok videos, original sound extraction in MP3/WAV, and mobile API failover without watermarks.",
    placeholder: "https://www.tiktok.com/@creator/video/...",
    accentGradient: "from-cyan-400 via-teal-400 to-fuchsia-500",
    glowColor: "rgba(34, 211, 238, 0.35)",
    badgeText: "No Watermark · HD",
    capabilities: ["Clean MP4", "Original Audio", "Mobile API Failover"],
    enginesSummary: "yt-dlp TikTok + API Host Rotation + Rehydration Parser",
  },
  {
    id: "instagram",
    name: "Instagram",
    tagline: "Reels, Posts & Stories",
    description:
      "Download public Reels and videos in crisp quality, or attach your own session cookies for account-gated media.",
    placeholder: "https://www.instagram.com/reel/...",
    accentGradient: "from-amber-400 via-pink-500 to-purple-600",
    glowColor: "rgba(236, 72, 153, 0.35)",
    badgeText: "Reels · Posts · HD",
    capabilities: ["Reels HD", "Audio Rip", "Session Support"],
    enginesSummary: "yt-dlp IG + Mobile UA Rotation + Graph/Meta Embed",
  },
  {
    id: "facebook",
    name: "Facebook",
    tagline: "Watch, Reels & Live VODs",
    description:
      "Extract HD/SD streams from Facebook Watch, public pages, and Reels with automatic playable URL discovery.",
    placeholder: "https://www.facebook.com/watch/?v=...",
    accentGradient: "from-blue-500 via-blue-600 to-indigo-600",
    glowColor: "rgba(59, 130, 246, 0.35)",
    badgeText: "Watch · Reels · HD",
    capabilities: ["HD / SD Switch", "Reels", "Audio Extraction"],
    enginesSummary: "yt-dlp FB + Mobile Fallback + Playable URL Parser",
  },
  {
    id: "x",
    name: "X (Twitter)",
    tagline: "Multi-Bitrate Clips & GIFs",
    description:
      "Fetch X video posts and GIFs across all bitrates via yt-dlp and direct syndication stream mirrors.",
    placeholder: "https://x.com/user/status/...",
    accentGradient: "from-zinc-200 via-slate-400 to-zinc-600",
    glowColor: "rgba(161, 161, 170, 0.32)",
    badgeText: "MP4 · Multi-Bitrate",
    capabilities: ["All Resolutions", "GIF to MP4", "Syndication Mirror"],
    enginesSummary: "yt-dlp X + Syndication CDN Direct Fallback",
  },
  {
    id: "universal",
    name: "Universal / Any Link",
    tagline: "1,000+ Sites & Unknown Sources",
    description:
      "Paste any link from Vimeo, Reddit, Twitch, Dailymotion, SoundCloud, or unknown websites using our Deep Stream Sniffer.",
    placeholder: "https://any-website.com/video-page...",
    accentGradient: "from-indigo-500 via-violet-500 to-purple-500",
    glowColor: "rgba(139, 92, 246, 0.38)",
    badgeText: "1,000+ Sites · Sniffer",
    capabilities: ["HLS (.m3u8)", "DASH (.mpd)", "HTML5 / OG Sniffer"],
    enginesSummary: "yt-dlp 1000+ Extractors + Generic + Deep HTML/HLS Sniffer",
  },
];

export const PLATFORM_MAP: Record<PlatformId, PlatformMeta> = PLATFORMS.reduce(
  (acc, item) => {
    acc[item.id] = item;
    return acc;
  },
  {} as Record<PlatformId, PlatformMeta>
);

export function detectPlatformFromUrl(rawUrl: string): PlatformId | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  try {
    const normalized = /^https?:\/\//i.test(trimmed)
      ? trimmed
      : `https://${trimmed}`;
    const parsed = new URL(normalized);
    const host = parsed.hostname.toLowerCase();
    if (!host || !host.includes(".")) return null;
    if (
      host.includes("youtube.com") ||
      host.includes("youtu.be") ||
      host.includes("youtube-nocookie.com")
    ) {
      return "youtube";
    }
    if (
      host.includes("facebook.com") ||
      host.includes("fb.watch") ||
      host.includes("fb.com")
    ) {
      return "facebook";
    }
    if (host.includes("instagram.com") || host.includes("instagr.am")) {
      return "instagram";
    }
    if (host.includes("tiktok.com")) {
      return "tiktok";
    }
    if (
      host === "x.com" ||
      host.endsWith(".x.com") ||
      host.includes("twitter.com") ||
      host === "t.co"
    ) {
      return "x";
    }
    return "universal";
  } catch {
    return null;
  }
}
