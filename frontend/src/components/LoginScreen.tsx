import React, { useMemo, useState } from "react";
import { motion } from "framer-motion";
import { AlertCircle, ArrowRight, Loader2 } from "lucide-react";
import { apiClient } from "../api/client";
import type { AppConfigState, UserProfile } from "../types";
import { VDLogo } from "./VDLogo";

interface LoginScreenProps {
  appState: AppConfigState;
  onAuthenticated: (user: UserProfile) => void;
}

export const LoginScreen: React.FC<LoginScreenProps> = ({
  appState,
  onAuthenticated,
}) => {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");

  const isAdminEdition = appState.edition === "admin";

  const stars = useMemo(
    () =>
      Array.from({ length: 34 }, (_, i) => ({
        id: i,
        left: `${(i * 41 + 9) % 98}%`,
        top: `${(i * 59 + 13) % 96}%`,
        size: (i % 2) + 1.5,
      })),
    []
  );

  const handleGoogleSignIn = async () => {
    setLoading(true);
    setError(null);
    try {
      const { auth_url } = await apiClient.startGoogleAuth();
      window.location.href = auth_url;
    } catch (err) {
      setLoading(false);
      setError(
        err instanceof Error ? err.message : "Could not start Google sign-in"
      );
    }
  };

  const handleLocalSignIn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const user = await apiClient.localPreviewSignIn(email.trim(), name.trim());
      onAuthenticated(user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 relative overflow-hidden">
      {/* Galaxy Background */}
      <div className="pointer-events-none fixed inset-0 -z-10">
        <div className="absolute -top-32 left-1/4 w-[520px] h-[520px] rounded-full bg-indigo-500/20 blur-[130px]" />
        <div className="absolute bottom-0 right-1/4 w-[480px] h-[480px] rounded-full bg-cyan-500/15 blur-[130px]" />
        {stars.map((s) => (
          <span
            key={s.id}
            className="absolute rounded-full bg-slate-400/40 dark:bg-white/70 star-twinkle"
            style={{
              left: s.left,
              top: s.top,
              width: `${s.size}px`,
              height: `${s.size}px`,
            }}
          />
        ))}
      </div>

      <motion.div
        initial={{ opacity: 0, y: 20, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
        className="w-full max-w-md rounded-[34px] p-7 sm:p-9 apple-glass shadow-2xl space-y-6 text-center"
      >
        <div className="flex flex-col items-center space-y-3">
          <VDLogo className="w-20 h-14" />

            <span className="inline-flex items-center px-3 py-1 rounded-full text-[11px] font-semibold bg-blue-500/15 text-blue-500">
              Web Media Studio · v{appState.app_version}
            </span>

          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
            Video Downloader Pro Max
          </h1>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
            Sign in with your Google account to unlock the 3D Media Studio, sync your profile, and download videos straight to your device.
          </p>
        </div>

        {error || appState.banned_notice ? (
          <div className="rounded-2xl p-3 bg-red-500/10 border border-red-500/25 text-xs text-red-600 dark:text-red-300 flex items-start gap-2 text-left">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{error || appState.banned_notice}</span>
          </div>
        ) : null}

        {appState.google_configured ? (
          <button
            type="button"
            onClick={handleGoogleSignIn}
            disabled={loading}
            className="w-full py-3.5 px-5 rounded-2xl bg-white text-slate-900 hover:bg-slate-100 border border-slate-200 font-semibold text-sm shadow-lg flex items-center justify-center gap-3 transition disabled:opacity-60"
          >
            {loading ? (
              <Loader2 className="w-5 h-5 animate-spin text-blue-600" />
            ) : (
              <svg className="w-5 h-5" viewBox="0 0 24 24">
                <path
                  fill="#4285F4"
                  d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
                />
                <path
                  fill="#34A853"
                  d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
                />
                <path
                  fill="#EA4335"
                  d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
                />
              </svg>
            )}
            <span>
              {loading ? "Waiting for Google sign-in..." : "Continue with Google"}
            </span>
          </button>
        ) : (
          <form onSubmit={handleLocalSignIn} className="space-y-3 text-left">
            <div className="rounded-2xl p-3 bg-blue-500/10 border border-blue-500/20 text-[11px] text-blue-600 dark:text-blue-300">
              Google OAuth Client ID is not configured yet. Sign in below to enter{" "}
              {isAdminEdition ? "Admin Studio and configure Google OAuth" : "local session mode"}.
            </div>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@gmail.com"
              className="w-full px-4 py-3 rounded-2xl text-sm bg-white/80 dark:bg-white/[0.07] text-slate-900 dark:text-white border border-slate-300/70 dark:border-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Display Name"
              className="w-full px-4 py-3 rounded-2xl text-sm bg-white/80 dark:bg-white/[0.07] text-slate-900 dark:text-white border border-slate-300/70 dark:border-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <button
              type="submit"
              disabled={loading}
              className="w-full py-3.5 px-5 rounded-2xl bg-gradient-to-r from-blue-600 to-cyan-500 text-white font-semibold text-sm shadow-lg shadow-blue-500/25 flex items-center justify-center gap-2 hover:opacity-95 transition"
            >
              {loading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <>
                  <span>Enter Studio</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>
        )}
      </motion.div>
    </div>
  );
};
