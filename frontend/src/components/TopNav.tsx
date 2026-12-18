import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  Compass,
  Download,
  History,
  Maximize2,
  Minimize2,
  Moon,
  Shield,
  Sun,
  User,
} from "lucide-react";
import { PLATFORM_MAP } from "../data/platforms";
import type { PlatformId, UserProfile } from "../types";
import { VDLogo } from "./VDLogo";

export type AppView = "studio" | "downloads" | "history" | "admin";

interface TopNavProps {
  activeView: AppView;
  onChangeView: (v: AppView) => void;
  activePlatform: PlatformId | null;
  onBackToPortal: () => void;
  activeDownloadCount: number;
  darkMode: boolean;
  onToggleTheme: () => void;
  user: UserProfile;
  edition: "user" | "admin" | "web";
  onOpenProfile: () => void;
}

export const TopNav: React.FC<TopNavProps> = ({
  activeView,
  onChangeView,
  activePlatform,
  onBackToPortal,
  activeDownloadCount,
  darkMode,
  onToggleTheme,
  user,
  onOpenProfile,
}) => {
  const [isFullscreen, setIsFullscreen] = useState(false);
  const platformMeta =
    activeView === "studio" && activePlatform ? PLATFORM_MAP[activePlatform] : null;

  useEffect(() => {
    const bridge = (window as unknown as {
      vdpmDesktop?: {
        isFullscreen?: () => Promise<boolean>;
        onFullscreenChange?: (cb: (val: boolean) => void) => void;
      };
    }).vdpmDesktop;
    bridge?.isFullscreen?.().then(setIsFullscreen).catch(() => {});
    bridge?.onFullscreenChange?.(setIsFullscreen);
  }, []);

  const handleToggleFullscreen = async () => {
    const bridge = (window as unknown as {
      vdpmDesktop?: { toggleFullscreen?: () => Promise<boolean> };
    }).vdpmDesktop;
    if (bridge?.toggleFullscreen) {
      setIsFullscreen(await bridge.toggleFullscreen());
      return;
    }
    if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen().catch(() => {});
      setIsFullscreen(true);
    } else {
      await document.exitFullscreen().catch(() => {});
      setIsFullscreen(false);
    }
  };

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/70 dark:border-white/10 apple-glass select-none h-16">
      <div className="max-w-6xl mx-auto px-3 sm:px-5 h-full flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          {activeView === "studio" && activePlatform ? (
            <button
              onClick={onBackToPortal}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-xs font-medium bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-800 dark:text-white transition shrink-0"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Universe</span>
            </button>
          ) : null}

          <button
            onClick={() => {
              onChangeView("studio");
              onBackToPortal();
            }}
            className="flex items-center gap-2 text-left group min-w-0"
          >
            <VDLogo className="w-12 h-8 sm:w-14 sm:h-9 group-hover:scale-105 transition duration-300 shrink-0" />
            <div className="truncate hidden sm:block">
              <div className="text-sm font-semibold tracking-tight flex items-center gap-1.5 text-slate-900 dark:text-white">
                <span>Video Downloader</span>
                <span className="px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider rounded-full bg-slate-900/10 dark:bg-white/15 text-slate-700 dark:text-slate-200">
                  {user.is_owner
                    ? "Owner"
                    : user.role === "moderator"
                    ? "Moderator"
                    : "Pro Max"}
                </span>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                {platformMeta
                  ? `${platformMeta.name} Studio`
                  : "Universal Web Studio"}
              </p>
            </div>
          </button>
        </div>

        {/* Center Navigation Pills */}
        <nav className="flex items-center gap-1 p-1 rounded-full bg-slate-900/5 dark:bg-white/[0.06]">
          <button
            type="button"
            onClick={() => onChangeView("studio")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium transition ${
              activeView === "studio"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow"
                : "text-slate-600 dark:text-slate-300"
            }`}
          >
            <Compass className="w-3.5 h-3.5" />
            <span className="hidden xs:inline sm:inline">Studio</span>
          </button>

          <button
            type="button"
            onClick={() => onChangeView("downloads")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium transition ${
              activeView === "downloads"
                ? "bg-blue-600 text-white shadow"
                : "text-slate-600 dark:text-slate-300"
            }`}
          >
            <Download className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Downloads</span>
            {activeDownloadCount > 0 ? (
              <span className="px-1.5 py-0.2 rounded-full text-[10px] font-bold bg-cyan-400 text-slate-950">
                {activeDownloadCount}
              </span>
            ) : null}
          </button>

          <button
            type="button"
            onClick={() => onChangeView("history")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium transition ${
              activeView === "history"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow"
                : "text-slate-600 dark:text-slate-300"
            }`}
          >
            <History className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">History</span>
          </button>

          {user.role === "admin" || user.role === "moderator" ? (
            <button
              type="button"
              onClick={() => onChangeView("admin")}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium transition ${
                activeView === "admin"
                  ? "bg-amber-500 text-white shadow"
                  : "text-amber-600 dark:text-amber-400"
              }`}
            >
              <Shield className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">
                {user.is_owner ? "Admin" : "Moderator"}
              </span>
            </button>
          ) : null}
        </nav>

        {/* Right Controls: Profile + Fullscreen + Theme */}
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={onOpenProfile}
            className="inline-flex items-center gap-2 pl-1.5 pr-2.5 py-1 rounded-full text-xs font-medium bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-800 dark:text-white transition"
          >
            {user.avatar_url ? (
              <img
                src={user.avatar_url}
                alt={user.name}
                className="w-6 h-6 rounded-full object-cover"
              />
            ) : (
              <div className="w-6 h-6 rounded-full bg-blue-600 text-white flex items-center justify-center">
                <User className="w-3.5 h-3.5" />
              </div>
            )}
            <span className="hidden lg:inline max-w-[100px] truncate">
              {user.name}
            </span>
          </button>

          <button
            type="button"
            onClick={handleToggleFullscreen}
            className="w-8 h-8 rounded-full flex items-center justify-center bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-700 dark:text-slate-200 transition"
            aria-label="Toggle Fullscreen"
            title={isFullscreen ? "Exit Fullscreen" : "Fullscreen Mode"}
          >
            {isFullscreen ? (
              <Minimize2 className="w-4 h-4" />
            ) : (
              <Maximize2 className="w-4 h-4" />
            )}
          </button>

          <button
            onClick={onToggleTheme}
            className="w-8 h-8 rounded-full flex items-center justify-center bg-slate-900/5 dark:bg-white/10 hover:bg-slate-900/10 dark:hover:bg-white/15 text-slate-700 dark:text-slate-200 transition"
            aria-label="Toggle theme"
          >
            {darkMode ? (
              <Sun className="w-4 h-4 text-amber-400" />
            ) : (
              <Moon className="w-4 h-4 text-slate-700" />
            )}
          </button>
        </div>
      </div>
    </header>
  );
};
