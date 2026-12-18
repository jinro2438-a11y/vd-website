import React from "react";
import { FileText, Image as ImageIcon, Subtitles } from "lucide-react";
import type { SubtitleTrack } from "../types";

interface SubtitlesPanelProps {
  subtitles: SubtitleTrack[];
  selectedLang: string;
  onSelectLang: (lang: string) => void;
  embedSubtitles: boolean;
  onToggleEmbed: (v: boolean) => void;
  subtitlesOnly: boolean;
  onToggleSubtitlesOnly: (v: boolean) => void;
  transcriptOnly: boolean;
  onToggleTranscriptOnly: (v: boolean) => void;
  thumbnailOnly: boolean;
  onToggleThumbnailOnly: (v: boolean) => void;
}

export const SubtitlesPanel: React.FC<SubtitlesPanelProps> = ({
  subtitles,
  selectedLang,
  onSelectLang,
  embedSubtitles,
  onToggleEmbed,
  subtitlesOnly,
  onToggleSubtitlesOnly,
  transcriptOnly,
  onToggleTranscriptOnly,
  thumbnailOnly,
  onToggleThumbnailOnly,
}) => {
  const manual = subtitles.filter((s) => !s.is_auto);
  const auto = subtitles.filter((s) => s.is_auto);

  return (
    <div className="rounded-3xl p-4 apple-card-elevated space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 inline-flex items-center gap-1.5">
          <Subtitles className="w-3.5 h-3.5" />
          Subtitles &amp; Assets
        </span>

        <select
          value={selectedLang}
          onChange={(e) => onSelectLang(e.target.value)}
          disabled={subtitles.length === 0}
          className="rounded-xl px-3 py-1.5 text-xs bg-white dark:bg-slate-900 text-slate-900 dark:text-white border border-slate-300/80 dark:border-white/15 focus:outline-none focus:ring-2 focus:ring-blue-500 max-w-xs"
        >
          {subtitles.length === 0 ? (
            <option value="">No subtitles available</option>
          ) : (
            <>
              <option value="">Select subtitle language...</option>
              {manual.length > 0 ? (
                <optgroup label="Official Subtitles">
                  {manual.map((s) => (
                    <option key={`m-${s.lang}`} value={s.lang}>
                      {s.name}
                    </option>
                  ))}
                </optgroup>
              ) : null}
              {auto.length > 0 ? (
                <optgroup label="Automatic, translated">
                  {auto.map((s) => (
                    <option key={`a-${s.lang}`} value={s.lang}>
                      {s.name}
                    </option>
                  ))}
                </optgroup>
              ) : null}
            </>
          )}
        </select>
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-slate-700 dark:text-slate-200">
        <label className="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={embedSubtitles}
            disabled={!selectedLang}
            onChange={(e) => onToggleEmbed(e.target.checked)}
            className="rounded border-slate-400 text-blue-600 focus:ring-blue-500"
          />
          <span className={!selectedLang ? "opacity-50" : ""}>
            Embed in the video
          </span>
        </label>

        <label className="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={subtitlesOnly}
            disabled={!selectedLang}
            onChange={(e) => onToggleSubtitlesOnly(e.target.checked)}
            className="rounded border-slate-400 text-blue-600 focus:ring-blue-500"
          />
          <span className={!selectedLang ? "opacity-50" : ""}>
            Subtitles only (.srt)
          </span>
        </label>

        <label className="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={transcriptOnly}
            disabled={!selectedLang}
            onChange={(e) => onToggleTranscriptOnly(e.target.checked)}
            className="rounded border-slate-400 text-blue-600 focus:ring-blue-500"
          />
          <span className={`inline-flex items-center gap-1 ${!selectedLang ? "opacity-50" : ""}`}>
            <FileText className="w-3.5 h-3.5 opacity-75" />
            Transcript (.txt)
          </span>
        </label>

        <label className="inline-flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={thumbnailOnly}
            onChange={(e) => onToggleThumbnailOnly(e.target.checked)}
            className="rounded border-slate-400 text-blue-600 focus:ring-blue-500"
          />
          <span className="inline-flex items-center gap-1">
            <ImageIcon className="w-3.5 h-3.5 opacity-75" />
            Thumbnail (.JPG)
          </span>
        </label>
      </div>
    </div>
  );
};
