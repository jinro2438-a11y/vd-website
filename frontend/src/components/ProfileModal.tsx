import React from "react";
import { DownloadCloud, LogOut, User, X } from "lucide-react";
import type { UserProfile } from "../types";

interface ProfileModalProps {
  open: boolean;
  onClose: () => void;
  user: UserProfile;
  appVersion: string;
  onSignOut: () => void;
}

export const ProfileModal: React.FC<ProfileModalProps> = ({
  open,
  onClose,
  user,
  appVersion,
  onSignOut,
}) => {
  if (!open) return null;

  const roleLabel = user.is_owner
    ? "Owner Admin"
    : user.role === "moderator"
    ? "Moderator"
    : "Member";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/55 backdrop-blur-md">
      <div className="w-full max-w-md rounded-[30px] apple-card-elevated p-6 shadow-2xl space-y-5">
        <div className="flex items-start justify-between">
          <div className="flex items-center gap-3">
            {user.avatar_url ? (
              <img
                src={user.avatar_url}
                alt={user.name}
                className="w-12 h-12 rounded-full object-cover border border-white/20"
              />
            ) : (
              <div className="w-12 h-12 rounded-full bg-blue-500/20 text-blue-500 flex items-center justify-center">
                <User className="w-6 h-6" />
              </div>
            )}
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                {user.name}
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {user.email}
              </p>
              <span className="inline-block mt-1 px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase bg-blue-500/15 text-blue-500">
                {roleLabel} · Web v{appVersion}
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-full bg-slate-900/5 dark:bg-white/10 flex items-center justify-center"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="rounded-2xl p-3.5 bg-slate-900/5 dark:bg-white/[0.05] text-xs text-slate-600 dark:text-slate-300 flex items-center gap-2.5">
          <DownloadCloud className="w-4 h-4 text-blue-500 shrink-0" />
          <span>
            Videos, clips, audio, and assets download straight to your browser&apos;s Downloads folder.
          </span>
        </div>

        <div className="pt-2 border-t border-slate-200/70 dark:border-white/10 flex justify-between items-center">
          <button
            type="button"
            onClick={onSignOut}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold text-red-500 hover:bg-red-500/10 transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign out</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-full text-xs font-medium bg-slate-900/5 dark:bg-white/10"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
};
