import React from "react";
import { motion } from "framer-motion";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileDown,
  Loader2,
  Trash2,
} from "lucide-react";
import type { JobStatusResponse } from "../types";
import { formatBytes } from "../utils/formatters";

interface DownloadsQueueProps {
  jobs: JobStatusResponse[];
  onClearFinished: () => void;
  onDeleteJob: (id: string) => void;
  onGoToHistory: () => void;
}

export const DownloadsQueue: React.FC<DownloadsQueueProps> = ({
  jobs,
  onClearFinished,
  onDeleteJob,
  onGoToHistory,
}) => {
  const hasFinished = jobs.some(
    (j) => j.status === "failed" || j.status === "completed"
  );

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="max-w-5xl mx-auto px-4 sm:px-6 pt-8 pb-16 space-y-6"
    >
      <div className="rounded-[32px] p-6 apple-glass space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-11 h-11 rounded-2xl bg-blue-500/15 text-blue-500 flex items-center justify-center">
              <Download className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
                Downloads
              </h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Completed files download automatically or click below to save again
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {hasFinished ? (
              <button
                type="button"
                onClick={onClearFinished}
                className="text-xs font-medium text-red-500 hover:underline"
              >
                Clear finished
              </button>
            ) : null}
            <button
              type="button"
              onClick={onGoToHistory}
              className="px-4 py-1.5 rounded-full text-xs font-medium bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15"
            >
              View History
            </button>
          </div>
        </div>

        {jobs.length === 0 ? (
          <div className="py-14 text-center text-xs text-slate-500 dark:text-slate-400 space-y-2">
            <CheckCircle2 className="w-8 h-8 mx-auto text-emerald-500/80" />
            <p className="font-semibold text-sm text-slate-700 dark:text-slate-200">
              No active downloads right now
            </p>
            <p>
              Start a download from any platform in Studio — your files download straight to your browser.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {jobs.map((job) => (
              <motion.div
                key={job.job_id}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-2xl p-4 apple-card-elevated space-y-3"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-semibold truncate text-slate-900 dark:text-white">
                      {job.title}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-slate-400 flex flex-wrap items-center gap-2 mt-0.5">
                      <span className="capitalize">{job.platform}</span>
                      <span>·</span>
                      <span>
                        {job.status === "failed"
                          ? "Failed"
                          : job.status === "completed"
                          ? "Ready to download"
                          : `${Math.round(job.progress)}% · Processing...`}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {job.status === "failed" ? (
                      <AlertCircle className="w-4 h-4 text-red-500" />
                    ) : job.status === "completed" ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                    ) : (
                      <Loader2 className="w-4 h-4 text-blue-500 animate-spin" />
                    )}
                    <button
                      type="button"
                      onClick={() => onDeleteJob(job.job_id)}
                      className="p-1 rounded-full hover:bg-slate-900/5 dark:hover:bg-white/10 text-slate-400 hover:text-red-500 transition"
                      title="Remove"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {job.status !== "failed" && job.status !== "completed" ? (
                  <div className="w-full h-2 rounded-full bg-slate-200 dark:bg-white/10 overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-blue-600 to-cyan-400 transition-all duration-300"
                      style={{ width: `${Math.max(4, job.progress)}%` }}
                    />
                  </div>
                ) : null}

                {job.status === "completed" && job.artifacts.length > 0 ? (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {job.artifacts.map((art) => (
                      <a
                        key={art.filename}
                        href={art.download_url}
                        download={art.filename}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-blue-600 hover:bg-blue-500 text-white shadow transition"
                      >
                        <FileDown className="w-3.5 h-3.5" />
                        <span className="truncate max-w-[220px]">
                          {art.filename}
                        </span>
                        <span className="opacity-80 text-[10px]">
                          ({formatBytes(art.size_bytes)})
                        </span>
                      </a>
                    ))}
                  </div>
                ) : null}

                {job.error ? (
                  <p className="text-xs text-red-600 dark:text-red-400 bg-red-500/10 rounded-xl px-3 py-2">
                    {job.error}
                  </p>
                ) : null}
              </motion.div>
            ))}
          </div>
        )}
      </div>
    </motion.div>
  );
};
