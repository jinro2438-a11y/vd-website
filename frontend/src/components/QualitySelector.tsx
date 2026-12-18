import React from "react";
import { motion } from "framer-motion";
import { Leaf, Music2 } from "lucide-react";
import type { AudioFormat, AudioOption, QualityTier } from "../types";
import { formatBytes } from "../utils/formatters";

interface QualitySelectorProps {
  qualities: QualityTier[];
  audioOptions: AudioOption[];
  selectedQuality: string;
  onSelectQuality: (id: string) => void;
  audioFormat: AudioFormat;
  onSelectAudioFormat: (fmt: AudioFormat) => void;
  saveData: boolean;
  onToggleSaveData: (val: boolean) => void;
}

export const QualitySelector: React.FC<QualitySelectorProps> = ({
  qualities,
  audioOptions,
  selectedQuality,
  onSelectQuality,
  audioFormat,
  onSelectAudioFormat,
  saveData,
  onToggleSaveData,
}) => {
  const activeTier = qualities.find((q) => q.id === selectedQuality);
  const selectedAudio =
    audioOptions.find((a) => a.format === audioFormat) || audioOptions[0];

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Choose quality
        </span>
        {activeTier && activeTier.width && activeTier.height ? (
          <span className="text-[11px] text-slate-500 dark:text-slate-400">
            {activeTier.width}×{activeTier.height}
            {activeTier.fps ? ` · ${Math.round(activeTier.fps)}fps` : ""}
          </span>
        ) : null}
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        {qualities.map((q) => {
          const isSelected = selectedQuality === q.id;
          const hasLite = Boolean(q.save_data_size_bytes && q.save_data_percent);
          const displaySize =
            saveData && hasLite ? q.save_data_size_bytes : q.standard_size_bytes;

          return (
            <motion.button
              key={q.id}
              type="button"
              disabled={!q.available}
              whileHover={q.available ? { y: -2 } : undefined}
              whileTap={q.available ? { scale: 0.98 } : undefined}
              onClick={() => onSelectQuality(q.id)}
              className={`rounded-2xl p-3.5 text-left transition border relative ${
                !q.available
                  ? "opacity-40 cursor-not-allowed bg-slate-200/50 dark:bg-white/[0.02] border-transparent text-slate-500"
                  : isSelected
                  ? "bg-blue-600 text-white border-blue-500 shadow-lg shadow-blue-500/25"
                  : "apple-card-elevated text-slate-900 dark:text-white hover:border-blue-500/40"
              }`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="text-sm font-semibold">{q.label}</span>
                {saveData && q.save_data_percent && q.available ? (
                  <span
                    className={`px-1.5 py-0.5 rounded-full text-[10px] font-semibold ${
                      isSelected
                        ? "bg-white/25 text-white"
                        : "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                    }`}
                  >
                    -{q.save_data_percent}%
                  </span>
                ) : null}
              </div>

              <div
                className={`text-[11px] ${
                  isSelected
                    ? "text-blue-100"
                    : "text-slate-500 dark:text-slate-400"
                }`}
              >
                {q.sublabel}
              </div>

              <div className="mt-2 flex flex-wrap items-baseline gap-1.5 text-xs font-semibold">
                <span>{q.available ? formatBytes(displaySize) : "N/A"}</span>
                {saveData && hasLite && q.available && q.standard_size_bytes ? (
                  <span
                    className={`text-[10px] line-through font-normal ${
                      isSelected
                        ? "text-blue-200"
                        : "text-slate-400 dark:text-slate-500"
                    }`}
                  >
                    {formatBytes(q.standard_size_bytes)}
                  </span>
                ) : null}
              </div>
            </motion.button>
          );
        })}

        {/* Audio Only Card */}
        <motion.button
          type="button"
          whileHover={{ y: -2 }}
          whileTap={{ scale: 0.98 }}
          onClick={() => onSelectQuality("audio")}
          className={`rounded-2xl p-3.5 text-left transition border ${
            selectedQuality === "audio"
              ? "bg-blue-600 text-white border-blue-500 shadow-lg shadow-blue-500/25"
              : "apple-card-elevated text-slate-900 dark:text-white hover:border-blue-500/40"
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold">{audioFormat.toUpperCase()}</span>
            <Music2 className="w-3.5 h-3.5 opacity-80" />
          </div>
          <div
            className={`text-[11px] ${
              selectedQuality === "audio"
                ? "text-blue-100"
                : "text-slate-500 dark:text-slate-400"
            }`}
          >
            Audio · {selectedAudio?.bitrate_label || "320kbps"}
          </div>
          <div className="mt-2 text-xs font-semibold">
            {formatBytes(selectedAudio?.size_bytes)}
          </div>
        </motion.button>
      </div>

      {/* Audio format pills when Audio is selected */}
      {selectedQuality === "audio" ? (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="text-xs text-slate-500 dark:text-slate-400">
            Audio format:
          </span>
          {audioOptions.map((opt) => (
            <button
              key={opt.format}
              type="button"
              onClick={() => onSelectAudioFormat(opt.format)}
              className={`px-3 py-1 rounded-full text-xs font-medium transition ${
                audioFormat === opt.format
                  ? "bg-blue-600 text-white"
                  : "bg-slate-900/5 dark:bg-white/10 text-slate-700 dark:text-slate-200 hover:bg-slate-900/10 dark:hover:bg-white/15"
              }`}
            >
              {opt.label} ({opt.bitrate_label})
            </button>
          ))}
        </div>
      ) : null}

      {/* Save Data Toggle */}
      {selectedQuality !== "audio" ? (
        <label className="flex items-start gap-2.5 p-3.5 rounded-2xl bg-slate-900/[0.04] dark:bg-white/[0.05] border border-slate-200/70 dark:border-white/5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={saveData}
            onChange={(e) => onToggleSaveData(e.target.checked)}
            className="mt-0.5 rounded border-slate-400 text-blue-600 focus:ring-blue-500"
          />
          <div className="text-xs leading-relaxed">
            <span className="font-semibold inline-flex items-center gap-1 text-slate-900 dark:text-white">
              <Leaf className="w-3.5 h-3.5 text-emerald-500" />
              Save data
            </span>{" "}
            <span className="text-slate-600 dark:text-slate-300">
              {saveData &&
              activeTier?.save_data_size_bytes &&
              activeTier?.standard_size_bytes ? (
                <>
                  <strong className="text-emerald-600 dark:text-emerald-400">
                    {activeTier.label}: {formatBytes(activeTier.save_data_size_bytes)}
                  </strong>{" "}
                  instead of {formatBytes(activeTier.standard_size_bytes)} ·{" "}
                  <strong>{activeTier.save_data_percent}% smaller</strong> (
                  {activeTier.save_data_codec || "AV1/VP9"}). Same resolution and
                  frame rate.
                </>
              ) : (
                "Same resolution and frame rate in a lighter file (AV1 / VP9 / Compact MP4 instead of standard H.264)."
              )}
            </span>
          </div>
        </label>
      ) : null}
    </div>
  );
};
