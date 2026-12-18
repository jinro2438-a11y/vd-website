import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2 } from "lucide-react";
import { apiClient } from "./api/client";
import { PLATFORM_MAP } from "./data/platforms";
import { AdminDashboard } from "./components/AdminDashboard";
import { DownloadsQueue } from "./components/DownloadsQueue";
import { HistoryView } from "./components/HistoryView";
import { LoginScreen } from "./components/LoginScreen";
import { PlatformWorkspace } from "./components/PlatformWorkspace";
import { Portal3D } from "./components/Portal3D";
import { ProfileModal } from "./components/ProfileModal";
import { SupportChatWidget } from "./components/SupportChatWidget";
import { TopNav, type AppView } from "./components/TopNav";
import type {
  AppConfigState,
  JobStatusResponse,
  PlatformId,
  UserProfile,
} from "./types";

function triggerBrowserDownloads(job: JobStatusResponse) {
  job.artifacts.forEach((art, idx) => {
    setTimeout(() => {
      const a = document.createElement("a");
      a.href = art.download_url;
      a.download = art.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }, idx * 400);
  });
}

export function App() {
  const [darkMode, setDarkMode] = useState(true);
  const [appState, setAppState] = useState<AppConfigState | null>(null);
  const [activeView, setActiveView] = useState<AppView>("studio");
  const [activePlatform, setActivePlatform] = useState<PlatformId | null>(null);
  const [pendingSwitch, setPendingSwitch] = useState<{
    platform: PlatformId;
    url: string;
    autoInspect: boolean;
    nonce: number;
  } | null>(null);
  const [jobs, setJobs] = useState<JobStatusResponse[]>([]);
  const [profileOpen, setProfileOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const prevActiveIdsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) root.classList.add("dark");
    else root.classList.remove("dark");
  }, [darkMode]);

  useEffect(() => {
    const boot = async () => {
      try {
        const state = await apiClient.getAppState();
        setAppState(state);
      } catch {
        setTimeout(boot, 800);
      }
    };
    boot();
  }, []);

  useEffect(() => {
    if (!appState?.user) return;
    let mounted = true;
    const poll = async () => {
      try {
        const list = await apiClient.listJobs();
        if (!mounted) return;

        const newlyFinished = list.filter(
          (j) =>
            j.status === "completed" && prevActiveIdsRef.current.has(j.job_id)
        );
        if (newlyFinished.length > 0) {
          newlyFinished.forEach(triggerBrowserDownloads);
          setToast(`Ready! Downloading "${newlyFinished[0].title}"`);
          setTimeout(() => setToast(null), 4500);
        }

        prevActiveIdsRef.current = new Set(
          list
            .filter((j) => j.status !== "completed" && j.status !== "failed")
            .map((j) => j.job_id)
        );
        setJobs(list);
      } catch {
        // ignore transient polling error
      }
    };
    poll();
    const timer = setInterval(poll, 1600);
    const banTimer = setInterval(async () => {
      try {
        const latestState = await apiClient.getAppState();
        if (!latestState.user) {
          setAppState(latestState);
          setActiveView("studio");
          setActivePlatform(null);
        }
      } catch {
        // ignore transient error
      }
    }, 12000);
    return () => {
      mounted = false;
      clearInterval(timer);
      clearInterval(banTimer);
    };
  }, [appState?.user]);

  const handleAuthenticated = async (user: UserProfile) => {
    setAppState((prev) => (prev ? { ...prev, user } : prev));
  };

  const handleSignOut = async () => {
    await apiClient.logout();
    setProfileOpen(false);
    setActiveView("studio");
    setActivePlatform(null);
    setAppState((prev) => (prev ? { ...prev, user: null } : prev));
  };

  const handleSwitchPlatformWithUrl = (
    targetPlatform: PlatformId,
    url: string,
    autoInspect = true
  ) => {
    const label =
      targetPlatform === "universal"
        ? "Any Website"
        : PLATFORM_MAP[targetPlatform].name;
    setActivePlatform(targetPlatform);
    setPendingSwitch({
      platform: targetPlatform,
      url,
      autoInspect,
      nonce: Date.now(),
    });
    setToast(`Switched to ${label} workspace for this link`);
    setTimeout(() => setToast(null), 3500);
  };

  const handleJobCreated = (job: JobStatusResponse) => {
    prevActiveIdsRef.current.add(job.job_id);
    setJobs((prev) => [job, ...prev.filter((j) => j.job_id !== job.job_id)]);
    setToast("Download started — track it in Downloads");
    setTimeout(() => setToast(null), 3000);
  };

  const handleClearFinished = async () => {
    await apiClient.clearFinished();
    setJobs((prev) =>
      prev.filter((j) => j.status !== "failed" && j.status !== "completed")
    );
  };

  const handleDeleteJob = async (id: string) => {
    await apiClient.deleteJob(id);
    setJobs((prev) => prev.filter((j) => j.job_id !== id));
  };

  if (!appState) {
    return (
      <div className="min-h-screen flex items-center justify-center text-xs text-slate-400">
        Launching Video Downloader Pro Max...
      </div>
    );
  }

  if (!appState.user) {
    return (
      <LoginScreen appState={appState} onAuthenticated={handleAuthenticated} />
    );
  }

  const activeDownloadCount = jobs.filter(
    (j) => j.status !== "completed" && j.status !== "failed"
  ).length;

  const isStaff =
    appState.user.role === "admin" || appState.user.role === "moderator";

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col relative">
      <TopNav
        activeView={activeView}
        onChangeView={setActiveView}
        activePlatform={activePlatform}
        onBackToPortal={() => setActivePlatform(null)}
        activeDownloadCount={activeDownloadCount}
        darkMode={darkMode}
        onToggleTheme={() => setDarkMode((d) => !d)}
        user={appState.user}
        edition={appState.edition}
        onOpenProfile={() => setProfileOpen(true)}
      />

      <main className="flex-1 min-h-0 overflow-hidden relative">
        <AnimatePresence mode="wait">
          {activeView === "downloads" ? (
            <motion.div
              key="downloads-view"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18 }}
              className="h-full overflow-y-auto overflow-x-hidden apple-scroll"
            >
              <DownloadsQueue
                jobs={jobs}
                onClearFinished={handleClearFinished}
                onDeleteJob={handleDeleteJob}
                onGoToHistory={() => setActiveView("history")}
              />
            </motion.div>
          ) : activeView === "history" ? (
            <motion.div
              key="history-view"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18 }}
              className="h-full overflow-y-auto overflow-x-hidden apple-scroll"
            >
              <HistoryView />
            </motion.div>
          ) : activeView === "admin" && isStaff ? (
            <motion.div
              key="admin-view"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.18 }}
              className="h-full overflow-y-auto overflow-x-hidden apple-scroll"
            >
              <AdminDashboard isOwner={Boolean(appState.user.is_owner)} />
            </motion.div>
          ) : activePlatform === null ? (
            <motion.div
              key="portal-3d"
              initial={{ opacity: 0, scale: 0.985 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.985 }}
              transition={{ duration: 0.2 }}
              className="h-full overflow-hidden"
            >
              <Portal3D onSelectPlatform={(id) => setActivePlatform(id)} />
            </motion.div>
          ) : (
            <motion.div
              key={`workspace-${activePlatform}`}
              initial={{ opacity: 0, scale: 0.99 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.99 }}
              transition={{ duration: 0.2 }}
              className="h-full overflow-y-auto overflow-x-hidden apple-scroll"
            >
              <div className="max-w-5xl mx-auto px-4 sm:px-6 pt-6 pb-10">
                <PlatformWorkspace
                  platform={activePlatform}
                  onChangePlatform={(id) => {
                    setPendingSwitch(null);
                    setActivePlatform(id);
                  }}
                  onSwitchWithUrl={handleSwitchPlatformWithUrl}
                  initialPending={
                    pendingSwitch && pendingSwitch.platform === activePlatform
                      ? pendingSwitch
                      : null
                  }
                  onJobCreated={handleJobCreated}
                />
              </div>
              <footer className="border-t border-slate-200/70 dark:border-white/10 py-4 text-center text-xs text-slate-500 dark:text-slate-400">
                <p>
                  Video Downloader Pro Max · Web Studio v{appState.app_version}
                </p>
              </footer>
            </motion.div>
          )}
        </AnimatePresence>
      </main>

      {/* Floating Toast Notification */}
      <AnimatePresence>
        {toast ? (
          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 12 }}
            className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-full apple-card-elevated shadow-xl flex items-center gap-2 text-xs font-medium text-slate-900 dark:text-white border border-emerald-500/30"
          >
            <CheckCircle2 className="w-4 h-4 text-emerald-500" />
            <span>{toast}</span>
          </motion.div>
        ) : null}
      </AnimatePresence>

      <ProfileModal
        open={profileOpen}
        onClose={() => setProfileOpen(false)}
        user={appState.user}
        appVersion={appState.app_version}
        onSignOut={handleSignOut}
      />

      {!isStaff ? <SupportChatWidget /> : null}
    </div>
  );
}

export default App;
