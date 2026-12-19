import React, { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  ClipboardPaste,
  Download,
  Loader2,
  Search,
  X,
} from "lucide-react";
import { ApiError, apiClient } from "../api/client";
import {
  detectPlatformFromUrl,
  PLATFORM_MAP,
  PLATFORMS,
} from "../data/platforms";
import type {
  AudioFormat,
  ClipPiece,
  DownloadRequest,
  JobStatusResponse,
  PlatformId,
  VideoInspectResponse,
} from "../types";
import {
  browserInvidiousInspect,
} from "../utils/browserRelay";
import { ClippingStudio } from "./ClippingStudio";
import { PlatformIcon } from "./PlatformIcon";
import { QualitySelector } from "./QualitySelector";
import { SubtitlesPanel } from "./SubtitlesPanel";
import { VideoPreviewCard } from "./VideoPreviewCard";

interface PlatformWorkspaceProps {
  platform: PlatformId;
  onChangePlatform: (id: PlatformId) => void;
  onSwitchWithUrl: (id: PlatformId, url: string, autoInspect?: boolean) => void;
  initialPending?: {
    platform: PlatformId;
    url: string;
    autoInspect: boolean;
    nonce: number;
  } | null;
  onJobCreated: (job: JobStatusResponse, rawReq?: DownloadRequest, engineUsed?: string) => void;
}

export const PlatformWorkspace: React.FC<PlatformWorkspaceProps> = ({
  platform,
  onChangePlatform,
  onSwitchWithUrl,
  initialPending,
  onJobCreated,
}) => {
  const meta = PLATFORM_MAP[platform];
  const [url, setUrl] = useState(initialPending?.url || "");
  const [inspecting, setInspecting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [video, setVideo] = useState<VideoInspectResponse | null>(null);

  const [selectedQuality, setSelectedQuality] = useState("1080p");
  const [audioFormat, setAudioFormat] = useState<AudioFormat>("mp3");
  const [saveData, setSaveData] = useState(false);

  const [subtitleLang, setSubtitleLang] = useState("");
  const [embedSubtitles, setEmbedSubtitles] = useState(false);
  const [subtitlesOnly, setSubtitlesOnly] = useState(false);
  const [transcriptOnly, setTranscriptOnly] = useState(false);
  const [thumbnailOnly, setThumbnailOnly] = useState(false);

  const [clipEnabled, setClipEnabled] = useState(false);
  const [pieces, setPieces] = useState<ClipPiece[]>([]);
  const [currentRange, setCurrentRange] = useState<{
    start: number;
    end: number | null;
  }>({ start: 0, end: null });
  const [exactCut, setExactCut] = useState(false);

  const handleCurrentRangeChange = useCallback(
    (start: number, end: number | null) => {
      setCurrentRange({ start, end });
    },
    []
  );

  const lastAutoNonceRef = useRef<number | null>(null);

  const runInspect = useCallback(
    async (rawUrl: string) => {
      const cleanUrl = rawUrl.trim();
      if (!cleanUrl) return;
      const normalized = /^https?:\/\//i.test(cleanUrl)
        ? cleanUrl
        : `https://${cleanUrl}`;
      const detected = detectPlatformFromUrl(normalized);
      if (detected && detected !== platform) {
        onSwitchWithUrl(detected, normalized, true);
        return;
      }

      setInspecting(true);
      setError(null);
      try {
        let res: VideoInspectResponse;
        if (platform === "youtube") {
          // Race Render server extraction against Browser CORS Relay (capped wait so inspect stays ~2-3s!)
          const serverP = apiClient.inspectVideo({ url: normalized, platform });
          const browserP = browserInvidiousInspect(normalized);

          res = await new Promise<VideoInspectResponse>((resolve, reject) => {
            let settled = false;
            let serverErr: unknown = null;
            let browserDone = false;
            let browserRes: VideoInspectResponse | null = null;
            let fastGraceTimer: ReturnType<typeof setTimeout> | null = null;

            const finish = (val: VideoInspectResponse) => {
              if (settled) return;
              settled = true;
              if (fastGraceTimer) clearTimeout(fastGraceTimer);
              resolve(val);
            };

            serverP
              .then((sVal) => finish(sVal))
              .catch((err) => {
                serverErr = err;
                if (browserRes) finish(browserRes);
                else if (browserDone && !settled) {
                  settled = true;
                  reject(err);
                }
              });

            browserP
              .then((bVal) => {
                browserDone = true;
                browserRes = bVal;
                if (bVal) {
                  if (serverErr) {
                    finish(bVal);
                  } else {
                    // Give server up to 1s extra if it's about to finish; otherwise display browser relay immediately
                    fastGraceTimer = setTimeout(() => {
                      if (!settled && browserRes) finish(browserRes);
                    }, 1000);
                  }
                } else if (serverErr && !settled) {
                  settled = true;
                  reject(serverErr);
                }
              })
              .catch(() => {
                browserDone = true;
                if (serverErr && !settled) {
                  settled = true;
                  reject(serverErr);
                }
              });
          });
        } else {
          res = await apiClient.inspectVideo({
            url: normalized,
            platform,
          });
        }
        if (res.platform && res.platform !== platform) {
          onSwitchWithUrl(res.platform, normalized, true);
          return;
        }
        setVideo(res);
        const preferred =
          res.qualities.find((q) => q.id === "1080p" && q.available) ||
          res.qualities.find((q) => q.available) ||
          res.qualities[0];
        if (preferred) setSelectedQuality(preferred.id);
        if (res.subtitles.length > 0) {
          const eng =
            res.subtitles.find((s) => s.lang.startsWith("en")) || res.subtitles[0];
          setSubtitleLang(eng.lang);
        } else {
          setSubtitleLang("");
        }
        setPieces([]);
        setClipEnabled(false);
      } catch (err) {
        if (err instanceof ApiError) {
          setError(err.message);
        } else {
          setError(err instanceof Error ? err.message : "Failed to inspect URL");
        }
      } finally {
        setInspecting(false);
      }
    },
    [onSwitchWithUrl, platform]
  );

  useEffect(() => {
    if (
      initialPending &&
      initialPending.platform === platform &&
      initialPending.autoInspect &&
      lastAutoNonceRef.current !== initialPending.nonce
    ) {
      lastAutoNonceRef.current = initialPending.nonce;
      setUrl(initialPending.url);
      void runInspect(initialPending.url);
    }
  }, [initialPending, platform, runInspect]);

  const handlePaste = async () => {
    try {
      const clip = await navigator.clipboard.readText();
      if (clip) {
        const trimmed = clip.trim();
        const detected = detectPlatformFromUrl(trimmed);
        if (detected && detected !== platform) {
          onSwitchWithUrl(detected, trimmed, true);
          return;
        }
        setUrl(trimmed);
      }
    } catch {
      // Clipboard API may require permission
    }
  };

  const handleInspect = async (e?: React.FormEvent) => {
    e?.preventDefault();
    await runInspect(url);
  };

  const effectivePieces = (): Array<{
    start_time: number;
    end_time: number | null;
    label?: string;
  }> => {
    if (!clipEnabled) return [];
    if (pieces.length > 0) {
      return pieces.map((p) => ({
        start_time: p.start_time,
        end_time: p.end_time,
        label: p.label,
      }));
    }
    return [
      {
        start_time: currentRange.start,
        end_time: currentRange.end,
        label: "Clip",
      },
    ];
  };

  const handleStartDownload = async () => {
    if (!video) return;
    setSubmitting(true);
    setError(null);
    const reqPayload: DownloadRequest = {
      url: video.url,
      platform: video.platform,
      quality_id: selectedQuality,
      audio_format: audioFormat,
      save_data: saveData,
      subtitle_lang: subtitleLang || null,
      embed_subtitles: embedSubtitles,
      subtitles_only: subtitlesOnly,
      transcript_only: transcriptOnly,
      thumbnail_only: thumbnailOnly,
      pieces: effectivePieces(),
      exact_cut: exactCut,
    };
    try {
      if (video.engine_used === "Browser Relay Bridge") {
        const localJob: JobStatusResponse = {
          job_id: `local_${Date.now()}`,
          status: "downloading",
          progress: 5,
          stage_label: "Starting browser stream transfer...",
          engine_used: "Browser Relay Bridge",
          title: video.title,
          platform: video.platform,
          artifacts: [],
          created_at: Date.now() / 1000,
        };
        onJobCreated(localJob, reqPayload, video.engine_used);
        return;
      }
      const job = await apiClient.startDownload(reqPayload);
      onJobCreated(job, reqPayload, video.engine_used);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not queue download"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const ctaLabel = () => {
    const qLabel =
      selectedQuality === "audio" ? audioFormat.toUpperCase() : selectedQuality;
    if (clipEnabled) {
      const count = pieces.length > 0 ? pieces.length : 1;
      return `Download ${count} ${count === 1 ? "piece" : "pieces"} · ${qLabel}`;
    }
    if (embedSubtitles && subtitleLang) {
      return `Download ${qLabel} + subtitles`;
    }
    return `Download ${qLabel}`;
  };

  return (
    <div className="space-y-6">
      {/* Platform Domain Header + Input */}
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        className="rounded-[32px] p-6 sm:p-8 apple-glass relative overflow-hidden"
      >
        <div
          className="pointer-events-none absolute -top-24 -right-24 w-72 h-72 rounded-full blur-3xl opacity-25"
          style={{ background: meta.glowColor }}
        />

        <div className="relative space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3.5">
              <div
                className={`w-12 h-12 rounded-2xl bg-gradient-to-br ${meta.accentGradient} flex items-center justify-center text-white shadow-lg`}
              >
                <PlatformIcon id={platform} className="w-6 h-6" />
              </div>
              <div>
                <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
                  {meta.id === "universal" ? "Any Website" : meta.name} Downloader
                </h1>
                <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
                  Video from 480p up to 4K, or just the sound (MP3, M4A or WAV).
                </p>
              </div>
            </div>
          </div>

          {/* URL Form */}
          <form onSubmit={handleInspect} className="flex flex-col sm:flex-row gap-2.5">
            <div className="relative flex-1 flex items-center">
              <Search className="w-4 h-4 text-slate-400 absolute left-4 pointer-events-none" />
              <input
                type="url"
                required
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                onPaste={(e) => {
                  const pasted = e.clipboardData?.getData("text")?.trim();
                  if (!pasted) return;
                  const detected = detectPlatformFromUrl(pasted);
                  if (detected && detected !== platform) {
                    e.preventDefault();
                    onSwitchWithUrl(detected, pasted, true);
                  }
                }}
                placeholder={meta.placeholder}
                className="w-full pl-11 pr-10 py-3.5 rounded-2xl text-sm bg-white/80 dark:bg-white/[0.07] text-slate-900 dark:text-white border border-slate-300/70 dark:border-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              {url ? (
                <button
                  type="button"
                  onClick={() => setUrl("")}
                  className="absolute right-3 p-1 rounded-full hover:bg-slate-200 dark:hover:bg-white/10 text-slate-400"
                  aria-label="Clear link"
                >
                  <X className="w-4 h-4" />
                </button>
              ) : null}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handlePaste}
                className="inline-flex items-center gap-1.5 px-4 py-3.5 rounded-2xl text-xs font-semibold bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-800 dark:text-white transition"
              >
                <ClipboardPaste className="w-4 h-4" />
                <span>Paste</span>
              </button>

              <button
                type="submit"
                disabled={inspecting}
                className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-2xl text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white shadow-lg shadow-blue-500/25 disabled:opacity-60 transition min-w-[130px]"
              >
                {inspecting ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Analyzing...</span>
                  </>
                ) : (
                  <span>Get video</span>
                )}
              </button>
            </div>
          </form>

          {/* Platform Quick Switcher Pills */}
          <div className="flex flex-wrap items-center gap-2">
            {PLATFORMS.map((p) => {
              const active = p.id === platform;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => onChangePlatform(p.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium transition ${
                    active
                      ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow"
                      : "bg-slate-900/5 dark:bg-white/[0.06] text-slate-700 dark:text-slate-300 hover:bg-slate-900/10 dark:hover:bg-white/10"
                  }`}
                >
                  <PlatformIcon id={p.id} className="w-3.5 h-3.5" />
                  <span>{p.id === "universal" ? "Any Website" : p.name}</span>
                </button>
              );
            })}
            <span className="text-[11px] text-slate-500 dark:text-slate-400 ml-auto">
              1,000+ websites supported
            </span>
          </div>
        </div>
      </motion.div>

      {/* Error Banner */}
      {error ? (
        <div className="rounded-2xl p-4 bg-red-500/10 border border-red-500/25 flex items-start gap-2.5 text-xs text-red-600 dark:text-red-300">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      ) : null}

      {/* Loaded Media Controls */}
      {video ? (
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35 }}
          className="rounded-[32px] p-6 apple-glass space-y-6"
        >
          <VideoPreviewCard video={video} />

          <QualitySelector
            qualities={video.qualities}
            audioOptions={video.audio_options}
            selectedQuality={selectedQuality}
            onSelectQuality={setSelectedQuality}
            audioFormat={audioFormat}
            onSelectAudioFormat={setAudioFormat}
            saveData={saveData}
            onToggleSaveData={setSaveData}
          />

          <SubtitlesPanel
            subtitles={video.subtitles}
            selectedLang={subtitleLang}
            onSelectLang={setSubtitleLang}
            embedSubtitles={embedSubtitles}
            onToggleEmbed={setEmbedSubtitles}
            subtitlesOnly={subtitlesOnly}
            onToggleSubtitlesOnly={setSubtitlesOnly}
            transcriptOnly={transcriptOnly}
            onToggleTranscriptOnly={setTranscriptOnly}
            thumbnailOnly={thumbnailOnly}
            onToggleThumbnailOnly={setThumbnailOnly}
          />

          <ClippingStudio
            enabled={clipEnabled}
            onToggleEnabled={setClipEnabled}
            videoUrl={video.url}
            platform={video.platform}
            duration={video.duration}
            thumbnail={video.thumbnail}
            previewAvailable={video.preview_available}
            chapters={video.chapters}
            pieces={pieces}
            onChangePieces={setPieces}
            exactCut={exactCut}
            onToggleExactCut={setExactCut}
            onCurrentRangeChange={handleCurrentRangeChange}
          />

          <div className="flex justify-end pt-2">
            <button
              type="button"
              onClick={handleStartDownload}
              disabled={submitting}
              className="inline-flex items-center gap-2 px-7 py-3.5 rounded-full text-sm font-semibold bg-gradient-to-r from-blue-600 to-cyan-500 hover:from-blue-500 hover:to-cyan-400 text-white shadow-xl shadow-blue-500/30 disabled:opacity-60 transition"
            >
              {submitting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Download className="w-4 h-4" />
              )}
              <span>{ctaLabel()}</span>
            </button>
          </div>
        </motion.div>
      ) : null}
    </div>
  );
};
