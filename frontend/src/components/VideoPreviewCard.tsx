import React from "react";
import { CheckCircle2, Clock, User } from "lucide-react";
import type { VideoInspectResponse } from "../types";
import { formatTime } from "../utils/formatters";

export const VideoPreviewCard: React.FC<{ video: VideoInspectResponse }> = ({
  video,
}) => {
  return (
    <div className="rounded-3xl p-4 apple-card-elevated flex flex-col sm:flex-row gap-4 items-start sm:items-center">
      <div className="relative w-full sm:w-44 aspect-video rounded-2xl overflow-hidden bg-slate-900/10 dark:bg-black/30 shrink-0">
        {video.thumbnail ? (
          <img
            src={video.thumbnail}
            alt={video.title}
            className="w-full h-full object-cover"
          />
        ) : (
          <div className="w-full h-full flex items-center justify-center text-xs text-slate-500">
            No thumbnail
          </div>
        )}
        {video.duration > 0 ? (
          <span className="absolute bottom-2 right-2 px-2 py-0.5 rounded-md bg-black/75 text-white text-[11px] font-medium inline-flex items-center gap-1">
            <Clock className="w-3 h-3" />
            {formatTime(video.duration)}
          </span>
        ) : null}
      </div>

      <div className="min-w-0 flex-1 space-y-2">
        <h2 className="text-base sm:text-lg font-semibold leading-snug line-clamp-2 text-slate-900 dark:text-white">
          {video.title}
        </h2>

        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <span className="inline-flex items-center gap-1 font-medium text-slate-700 dark:text-slate-200">
            <User className="w-3.5 h-3.5" />
            {video.channel}
          </span>
          <span>·</span>
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 text-[11px] font-medium">
            <CheckCircle2 className="w-3 h-3" />
            Ready
          </span>
        </div>
      </div>
    </div>
  );
};
