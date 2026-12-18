import React, { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  Download,
  History as HistoryIcon,
  Search,
  Trash2,
} from "lucide-react";
import { apiClient } from "../api/client";
import type { HistoryEntry } from "../types";
import { formatBytes } from "../utils/formatters";
import { PlatformIcon } from "./PlatformIcon";

export const HistoryView: React.FC = () => {
  const [entries, setEntries] = useState<HistoryEntry[]>([]);
  const [query, setQuery] = useState("");
  const [platformFilter, setPlatformFilter] = useState("all");

  const load = async () => {
    try {
      setEntries(await apiClient.getHistory());
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    load();
  }, []);

  const filtered = entries.filter((e) => {
    const matchesPlatform =
      platformFilter === "all" || e.platform === platformFilter;
    const matchesQuery =
      !query.trim() ||
      e.title.toLowerCase().includes(query.toLowerCase()) ||
      e.url.toLowerCase().includes(query.toLowerCase());
    return matchesPlatform && matchesQuery;
  });

  const handleDelete = async (id: string) => {
    await apiClient.deleteHistoryEntry(id);
    setEntries((prev) => prev.filter((x) => x.id !== id));
  };

  const handleClearAll = async () => {
    await apiClient.clearHistory();
    setEntries([]);
  };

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
              <HistoryIcon className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
                Download History
              </h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {entries.length} saved items in your local library
              </p>
            </div>
          </div>

          {entries.length > 0 ? (
            <button
              type="button"
              onClick={handleClearAll}
              className="px-3.5 py-1.5 rounded-full text-xs font-medium text-red-500 hover:bg-red-500/10 transition"
            >
              Clear all history
            </button>
          ) : null}
        </div>

        <div className="flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1 flex items-center">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search titles or URLs..."
              className="w-full pl-10 pr-4 py-2.5 rounded-2xl text-xs bg-white/80 dark:bg-white/[0.07] text-slate-900 dark:text-white border border-slate-300/70 dark:border-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <select
            value={platformFilter}
            onChange={(e) => setPlatformFilter(e.target.value)}
            className="rounded-2xl px-3.5 py-2.5 text-xs bg-white dark:bg-slate-900 text-slate-900 dark:text-white border border-slate-300/70 dark:border-white/10"
          >
            <option value="all">All Platforms</option>
            <option value="youtube">YouTube</option>
            <option value="tiktok">TikTok</option>
            <option value="instagram">Instagram</option>
            <option value="facebook">Facebook</option>
            <option value="x">X (Twitter)</option>
            <option value="universal">Any Website</option>
          </select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-3xl p-12 apple-glass text-center text-xs text-slate-500 dark:text-slate-400">
          No matching downloads found in your history yet.
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((item) => (
            <div
              key={item.id}
              className="rounded-2xl p-4 apple-card-elevated flex flex-col sm:flex-row sm:items-center justify-between gap-3"
            >
              <div className="flex items-start gap-3 min-w-0">
                <div className="w-10 h-10 rounded-xl bg-slate-900/5 dark:bg-white/10 flex items-center justify-center shrink-0 text-slate-700 dark:text-slate-200">
                  <PlatformIcon
                    id={item.platform as "youtube"}
                    className="w-5 h-5"
                  />
                </div>
                <div className="min-w-0">
                  <div className="text-sm font-semibold truncate text-slate-900 dark:text-white">
                    {item.title}
                  </div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400 flex flex-wrap items-center gap-2 mt-0.5">
                    <span className="capitalize">{item.platform}</span>
                    <span>·</span>
                    <span>{item.quality_id}</span>
                    {item.save_data ? (
                      <>
                        <span>·</span>
                        <span className="text-emerald-500 font-medium">
                          Save Data
                        </span>
                      </>
                    ) : null}
                    <span>·</span>
                    <span>{formatBytes(item.total_bytes)}</span>
                    <span>·</span>
                    <span>
                      {new Date(item.created_at * 1000).toLocaleString()}
                    </span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {item.file_paths[0] && item.file_paths[0].startsWith("/api/") ? (
                  <a
                    href={item.file_paths[0]}
                    download
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-blue-600 hover:bg-blue-500 text-white transition"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>Download</span>
                  </a>
                ) : null}
                <button
                  type="button"
                  onClick={() => handleDelete(item.id)}
                  className="p-2 rounded-full hover:bg-red-500/10 text-slate-400 hover:text-red-500 transition"
                  title="Delete from history"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </motion.div>
  );
};
