import React, { useEffect, useRef, useState } from "react";
import {
  ListPlus,
  Play,
  Plus,
  Scissors,
  SkipForward,
  Trash2,
  X,
} from "lucide-react";
import { apiClient } from "../api/client";
import type { ChapterItem, ClipPiece, PlatformId } from "../types";
import {
  formatTime,
  parseBatchTimestampList,
  parseTimeString,
} from "../utils/formatters";

interface ClippingStudioProps {
  enabled: boolean;
  onToggleEnabled: (v: boolean) => void;
  videoUrl: string;
  platform: PlatformId;
  duration: number;
  thumbnail?: string | null;
  previewAvailable: boolean;
  chapters: ChapterItem[];
  pieces: ClipPiece[];
  onChangePieces: (next: ClipPiece[]) => void;
  exactCut: boolean;
  onToggleExactCut: (v: boolean) => void;
  onCurrentRangeChange?: (start: number, end: number | null) => void;
}

export const ClippingStudio: React.FC<ClippingStudioProps> = ({
  enabled,
  onToggleEnabled,
  videoUrl,
  platform,
  duration,
  thumbnail,
  previewAvailable,
  chapters,
  pieces,
  onChangePieces,
  exactCut,
  onToggleExactCut,
  onCurrentRangeChange,
}) => {
  const safeDuration = duration > 0 ? duration : 120;
  const [startSec, setStartSec] = useState(0);
  const [endSec, setEndSec] = useState(safeDuration);
  const [fromText, setFromText] = useState("0:00");
  const [toText, setToText] = useState(formatTime(safeDuration));
  const [activeHandle, setActiveHandle] = useState<"start" | "end">("start");
  const [batchInput, setBatchInput] = useState("");
  const [showBatch, setShowBatch] = useState(false);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const trackRef = useRef<HTMLDivElement | null>(null);
  const stopAtRef = useRef<number | null>(null);

  useEffect(() => {
    const dur = duration > 0 ? duration : 120;
    setStartSec(0);
    setEndSec(dur);
    setFromText("0:00");
    setToText(formatTime(dur));
  }, [duration, videoUrl]);

  useEffect(() => {
    onCurrentRangeChange?.(startSec, endSec);
  }, [startSec, endSec, onCurrentRangeChange]);

  const seekPreview = (sec: number) => {
    if (videoRef.current && Number.isFinite(sec)) {
      videoRef.current.currentTime = Math.max(0, Math.min(safeDuration, sec));
    }
  };

  const updateStart = (val: number) => {
    const clamped = Math.max(0, Math.min(val, endSec - 0.1));
    setStartSec(clamped);
    setFromText(formatTime(clamped, true));
    setActiveHandle("start");
    seekPreview(clamped);
  };

  const updateEnd = (val: number) => {
    const clamped = Math.min(safeDuration, Math.max(val, startSec + 0.1));
    setEndSec(clamped);
    setToText(formatTime(clamped, true));
    setActiveHandle("end");
    seekPreview(clamped);
  };

  // Click anywhere along the track bar to jump whichever handle (start or end) is closer
  const handleTrackClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!trackRef.current) return;
    const rect = trackRef.current.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const clickedSec = ratio * safeDuration;
    if (Math.abs(clickedSec - startSec) <= Math.abs(clickedSec - endSec)) {
      updateStart(clickedSec);
    } else {
      updateEnd(clickedSec);
    }
  };

  const handleSliderKeyDown = (e: React.KeyboardEvent) => {
    if (!e.altKey || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    e.preventDefault();
    const delta = e.key === "ArrowRight" ? 0.1 : -0.1;
    if (activeHandle === "start") {
      updateStart(startSec + delta);
    } else {
      updateEnd(endSec + delta);
    }
  };

  const handlePlayPart = () => {
    if (!videoRef.current) return;
    stopAtRef.current = endSec;
    videoRef.current.currentTime = startSec;
    videoRef.current.play().catch(() => {});
  };

  const handleLastThreeSeconds = () => {
    if (!videoRef.current) return;
    stopAtRef.current = endSec;
    videoRef.current.currentTime = Math.max(startSec, endSec - 3);
    videoRef.current.play().catch(() => {});
  };

  const handleTimeUpdate = () => {
    if (
      videoRef.current &&
      stopAtRef.current !== null &&
      videoRef.current.currentTime >= stopAtRef.current
    ) {
      videoRef.current.pause();
      stopAtRef.current = null;
    }
  };

  const handleAddPiece = () => {
    const parsedFrom = parseTimeString(fromText) ?? startSec;
    const parsedTo =
      toText.trim() === "" ? null : parseTimeString(toText) ?? endSec;
    if (parsedTo !== null && parsedTo <= parsedFrom) return;
    const next: ClipPiece = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      start_time: parsedFrom,
      end_time: parsedTo,
      label: `Part ${pieces.length + 1}`,
    };
    onChangePieces([...pieces, next]);
  };

  const handleAddAllChapters = () => {
    const mapped: ClipPiece[] = chapters.map((ch, idx) => ({
      id: `ch-${idx}-${ch.start_time}`,
      start_time: ch.start_time,
      end_time: ch.end_time,
      label: ch.title,
    }));
    onChangePieces(mapped);
  };

  const handleImportBatch = () => {
    const parsed = parseBatchTimestampList(batchInput, duration);
    if (parsed.length === 0) return;
    const mapped: ClipPiece[] = parsed.map((p, idx) => ({
      id: `batch-${Date.now()}-${idx}`,
      start_time: p.start_time,
      end_time: p.end_time,
      label: p.label,
    }));
    onChangePieces([...pieces, ...mapped]);
    setBatchInput("");
    setShowBatch(false);
  };

  const partLength = Math.max(0, endSec - startSec);
  const startPct = (startSec / safeDuration) * 100;
  const endPct = (endSec / safeDuration) * 100;

  return (
    <div className="rounded-3xl p-4 apple-card-elevated space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="inline-flex items-center gap-2.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => onToggleEnabled(e.target.checked)}
            className="rounded border-slate-400 text-blue-600 focus:ring-blue-500"
          />
          <span className="text-sm font-semibold inline-flex items-center gap-1.5 text-slate-900 dark:text-white">
            <Scissors className="w-4 h-4 text-blue-500" />
            Download only part of it
          </span>
        </label>

        {enabled && chapters.length > 0 ? (
          <button
            type="button"
            onClick={handleAddAllChapters}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-blue-500/15 text-blue-600 dark:text-blue-400 hover:bg-blue-500/25 transition"
          >
            <ListPlus className="w-3.5 h-3.5" />
            <span>Add all {chapters.length} chapters</span>
          </button>
        ) : null}
      </div>

      {enabled ? (
        <div className="space-y-4 pt-1">
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Drag either handle (blue = start, cyan = end) and the picture
            follows, or type the times below.
          </p>

          {/* Built-in Preview Player */}
          <div className="rounded-2xl overflow-hidden bg-black aspect-video max-h-[300px] mx-auto relative">
            {previewAvailable ? (
              <video
                ref={videoRef}
                src={apiClient.previewUrl(videoUrl, platform)}
                poster={thumbnail || undefined}
                controls
                onTimeUpdate={handleTimeUpdate}
                className="w-full h-full object-contain"
              />
            ) : (
              <div className="w-full h-full relative flex items-center justify-center">
                {thumbnail ? (
                  <img
                    src={thumbnail}
                    alt="Preview"
                    className="w-full h-full object-cover opacity-50"
                  />
                ) : null}
                <div className="absolute inset-0 flex flex-col items-center justify-center text-white text-xs bg-black/45 px-4 text-center">
                  <span>Direct browser preview stream unavailable for this source.</span>
                  <span className="text-neutral-300 mt-1">
                    Use the timeline handles or From/To timestamps below — clipping still works!
                  </span>
                </div>
              </div>
            )}
          </div>

          {/* Quick Preview Actions */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => {
                if (videoRef.current) updateStart(videoRef.current.currentTime);
              }}
              className="px-3.5 py-1.5 rounded-full text-xs font-medium bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-800 dark:text-white transition"
            >
              Start here
            </button>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handlePlayPart}
                disabled={!previewAvailable}
                className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-40 transition"
              >
                <Play className="w-3.5 h-3.5" />
                <span>Play the part</span>
              </button>

              <button
                type="button"
                onClick={handleLastThreeSeconds}
                disabled={!previewAvailable}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-xs font-medium bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-800 dark:text-white disabled:opacity-40 transition"
              >
                <SkipForward className="w-3.5 h-3.5" />
                <span>Last 3 seconds</span>
              </button>
            </div>

            <button
              type="button"
              onClick={() => {
                if (videoRef.current) updateEnd(videoRef.current.currentTime);
              }}
              className="px-3.5 py-1.5 rounded-full text-xs font-medium bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-800 dark:text-white transition"
            >
              End here
            </button>
          </div>

          {/* Dual-Handle Timeline Slider — both thumbs freely draggable */}
          <div
            className="space-y-2 pt-2"
            tabIndex={0}
            onKeyDown={handleSliderKeyDown}
          >
            <div className="relative h-9 flex items-center select-none">
              <div
                ref={trackRef}
                onClick={handleTrackClick}
                className="w-full h-2.5 rounded-full bg-slate-300/80 dark:bg-white/15 relative overflow-hidden cursor-pointer"
              >
                <div
                  className="absolute top-0 bottom-0 bg-gradient-to-r from-blue-600 to-cyan-400 rounded-full"
                  style={{
                    left: `${startPct}%`,
                    width: `${Math.max(1, endPct - startPct)}%`,
                  }}
                />
              </div>

              <input
                type="range"
                min={0}
                max={safeDuration}
                step={0.1}
                value={startSec}
                onChange={(e) => updateStart(parseFloat(e.target.value))}
                style={{ zIndex: startSec > safeDuration * 0.85 ? 4 : 3 }}
                className="dual-range-input absolute inset-0 w-full"
                aria-label="Clip start time"
              />
              <input
                type="range"
                min={0}
                max={safeDuration}
                step={0.1}
                value={endSec}
                onChange={(e) => updateEnd(parseFloat(e.target.value))}
                style={{ zIndex: startSec > safeDuration * 0.85 ? 3 : 4 }}
                className="dual-range-input end-thumb absolute inset-0 w-full"
                aria-label="Clip end time"
              />
            </div>

            <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400 font-mono">
              <span className="text-blue-600 dark:text-blue-400 font-semibold">
                Start {formatTime(startSec, true)}
              </span>
              <span className="font-semibold text-slate-800 dark:text-white font-sans">
                length {formatTime(partLength)}
              </span>
              <span className="text-cyan-600 dark:text-cyan-400 font-semibold">
                End {formatTime(endSec, true)}
              </span>
            </div>
          </div>

          {/* Manual From / To + Add Piece */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-1.5">
              <span className="text-xs text-slate-500 dark:text-slate-400">From</span>
              <input
                type="text"
                value={fromText}
                onChange={(e) => {
                  setFromText(e.target.value);
                  const parsed = parseTimeString(e.target.value);
                  if (parsed !== null && parsed < endSec) {
                    setStartSec(parsed);
                    seekPreview(parsed);
                  }
                }}
                className="w-24 rounded-xl px-2.5 py-1.5 text-xs font-mono bg-white dark:bg-slate-900 text-slate-900 dark:text-white border border-slate-300/80 dark:border-white/15"
              />
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-xs text-slate-500 dark:text-slate-400">To</span>
              <input
                type="text"
                value={toText}
                placeholder="End"
                onChange={(e) => {
                  setToText(e.target.value);
                  const parsed = parseTimeString(e.target.value);
                  if (parsed !== null && parsed > startSec) {
                    setEndSec(parsed);
                    seekPreview(parsed);
                  }
                }}
                className="w-24 rounded-xl px-2.5 py-1.5 text-xs font-mono bg-white dark:bg-slate-900 text-slate-900 dark:text-white border border-slate-300/80 dark:border-white/15"
              />
            </div>

            <button
              type="button"
              onClick={handleAddPiece}
              className="inline-flex items-center gap-1 px-4 py-1.5 rounded-full text-xs font-semibold bg-slate-900 text-white dark:bg-white dark:text-slate-900 hover:opacity-90 transition"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add</span>
            </button>

            <button
              type="button"
              onClick={() => setShowBatch((v) => !v)}
              className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline ml-auto"
            >
              {showBatch ? "Hide timestamp paste" : "Paste list of times"}
            </button>
          </div>

          {showBatch ? (
            <div className="rounded-2xl p-3 bg-slate-900/[0.04] dark:bg-white/[0.05] space-y-2">
              <textarea
                value={batchInput}
                onChange={(e) => setBatchInput(e.target.value)}
                rows={3}
                placeholder="0:00 Intro, 3:15 Part two, 8:40 Deep dive"
                className="w-full rounded-xl p-2.5 text-xs font-mono bg-white dark:bg-slate-900 text-slate-900 dark:text-white border border-slate-300/80 dark:border-white/15 focus:outline-none"
              />
              <button
                type="button"
                onClick={handleImportBatch}
                className="px-3.5 py-1.5 rounded-full text-xs font-medium bg-blue-600 text-white"
              >
                Import Timestamps
              </button>
            </div>
          ) : null}

          {/* Added Pieces Queue */}
          <div className="rounded-2xl p-3 bg-slate-900/[0.04] dark:bg-white/[0.04] space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="text-slate-500 dark:text-slate-400">
                {pieces.length === 0
                  ? "Pieces you add show up here (or leave empty to download the current From–To range)."
                  : `${pieces.length} ${pieces.length === 1 ? "piece" : "pieces"} queued`}
              </span>
              {pieces.length > 0 ? (
                <button
                  type="button"
                  onClick={() => onChangePieces([])}
                  className="inline-flex items-center gap-1 text-red-500 hover:underline"
                >
                  <Trash2 className="w-3 h-3" />
                  <span>Remove all</span>
                </button>
              ) : null}
            </div>

            {pieces.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {pieces.map((p, idx) => {
                  const dur =
                    p.end_time !== null
                      ? Math.max(0, p.end_time - p.start_time)
                      : 0;
                  return (
                    <span
                      key={p.id}
                      className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-500/20"
                    >
                      <span className="font-semibold">{idx + 1}</span>
                      <span className="font-mono">
                        {formatTime(p.start_time)} –{" "}
                        {p.end_time !== null ? formatTime(p.end_time) : "End"}
                      </span>
                      {dur > 0 ? (
                        <span className="opacity-70">{formatTime(dur)}</span>
                      ) : null}
                      <button
                        type="button"
                        onClick={() =>
                          onChangePieces(pieces.filter((x) => x.id !== p.id))
                        }
                        className="hover:text-red-500"
                        aria-label="Remove piece"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </span>
                  );
                })}
              </div>
            ) : null}
          </div>

          {/* Exact Cut + Tips */}
          <div className="space-y-1.5">
            <label className="inline-flex items-center gap-2 text-xs cursor-pointer text-slate-800 dark:text-slate-200">
              <input
                type="checkbox"
                checked={exactCut}
                onChange={(e) => onToggleExactCut(e.target.checked)}
                className="rounded border-slate-400 text-blue-600 focus:ring-blue-500"
              />
              <span className="font-medium">Exact cut (slower, re-encoded)</span>
            </label>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Each piece you add is saved as its own file. Leave &ldquo;To&rdquo;
              empty to go on to the end. Times can carry parts of a second, like{" "}
              <code>1:05.250</code> (<code>Alt + Arrow</code> moves a handle by a
              tenth).
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
};
