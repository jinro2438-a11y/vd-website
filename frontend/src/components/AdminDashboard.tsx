import React, { useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import {
  Archive,
  Ban,
  Check,
  CheckCheck,
  CheckCircle2,
  Cloud,
  Download,
  ImagePlus,
  KeyRound,
  Loader2,
  MessageSquare,
  Rocket,
  RotateCcw,
  Send,
  ShieldCheck,
  User,
  UserCheck,
  Users,
  X,
} from "lucide-react";
import { apiClient } from "../api/client";
import type {
  AdminOverviewResponse,
  IntegrationsConfigState,
  SupportMessage,
  SupportTicket,
} from "../types";
import { formatBytes } from "../utils/formatters";
import { prepareChatImage } from "../utils/imageAttachment";

interface AdminDashboardProps {
  isOwner?: boolean;
}

export const AdminDashboard: React.FC<AdminDashboardProps> = ({
  isOwner = false,
}) => {
  const [tab, setTab] = useState<"overview" | "support" | "settings">("overview");
  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [cfg, setCfg] = useState<IntegrationsConfigState | null>(null);

  // Moderator management (Owner only)
  const [modEmailInput, setModEmailInput] = useState("");
  const [modBusy, setModBusy] = useState(false);
  const [modMsg, setModMsg] = useState<string | null>(null);

  // Release form
  const [version, setVersion] = useState("1.0.1");
  const [notes, setNotes] = useState("");
  const [directUrl, setDirectUrl] = useState("");
  const [mandatory] = useState(false);
  const [installerFile, setInstallerFile] = useState<File | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [pubMsg, setPubMsg] = useState<string | null>(null);

  // Integration settings form
  const [googleClientId, setGoogleClientId] = useState("");
  const [googleClientSecret, setGoogleClientSecret] = useState("");
  const [adminEmails, setAdminEmails] = useState("");
  const [supabaseUrl, setSupabaseUrl] = useState("");
  const [supabaseKey, setSupabaseKey] = useState("");
  const [githubRepo, setGithubRepo] = useState("");
  const [githubToken, setGithubToken] = useState("");
  const [savingCfg, setSavingCfg] = useState(false);
  const [cfgMsg, setCfgMsg] = useState<string | null>(null);

  // Support Chat Inbox
  const [chatFilter, setChatFilter] = useState<"open" | "resolved" | "archived">(
    "open"
  );
  const [tickets, setTickets] = useState<SupportTicket[]>([]);
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);
  const [activeTicket, setActiveTicket] = useState<SupportTicket | null>(null);
  const [chatMessages, setChatMessages] = useState<SupportMessage[]>([]);
  const [replyText, setReplyText] = useState("");
  const [chatAlias, setChatAlias] = useState("Support Team");
  const [banEmailInput, setBanEmailInput] = useState("");
  const [banReasonInput, setBanReasonInput] = useState("");
  const [banBusy, setBanBusy] = useState(false);
  const [banMsg, setBanMsg] = useState<string | null>(null);
  const [adminPendingImage, setAdminPendingImage] = useState<string | null>(null);
  const [adminAttachErr, setAdminAttachErr] = useState<string | null>(null);
  const [adminZoomImage, setAdminZoomImage] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const adminFileRef = useRef<HTMLInputElement | null>(null);
  const chatFilterRef = useRef(chatFilter);
  chatFilterRef.current = chatFilter;
  const selectedTicketIdRef = useRef(selectedTicketId);
  selectedTicketIdRef.current = selectedTicketId;

  const openTickets = tickets.filter(
    (t) => t.status === "waiting" || t.status === "active"
  );
  const resolvedTickets = tickets.filter((t) => t.status === "resolved");
  const archivedTickets = tickets.filter((t) => t.status === "archived");

  const visibleTickets =
    chatFilter === "open"
      ? openTickets
      : chatFilter === "resolved"
      ? resolvedTickets
      : archivedTickets;

  const totalUnreadChats = openTickets.reduce(
    (sum, t) => sum + (t.unread_count || 0),
    0
  );

  const loadAll = async () => {
    try {
      const [ov, tk] = await Promise.all([
        apiClient.getAdminOverview(),
        apiClient.listAdminTickets(),
      ]);
      setOverview(ov);
      setTickets(tk);
      if (isOwner) {
        try {
          const c = await apiClient.getAdminConfig();
          setCfg(c);
          setGoogleClientId((prev) => prev || c.google_client_id);
          setAdminEmails((prev) => prev || c.admin_emails);
          setSupabaseUrl((prev) => prev || c.supabase_url);
          setGithubRepo((prev) => prev || c.github_releases_repo || "");
        } catch {
          // ignore if not owner
        }
      }

      // Preserve whichever chat the Admin selected inside the current filter tab
      const f = chatFilterRef.current;
      const pool = tk.filter((t) =>
        f === "open"
          ? t.status === "waiting" || t.status === "active"
          : t.status === f
      );
      setSelectedTicketId((prev) => {
        if (prev && pool.some((t) => t.id === prev)) return prev;
        return pool[0]?.id ?? null;
      });
    } catch {
      // ignore
    }
  };

  const loadActiveChat = async (id: string) => {
    try {
      const res = await apiClient.getAdminTicketThread(id);
      if (selectedTicketIdRef.current !== id) return;
      setActiveTicket(res.ticket);
      setChatMessages(res.messages);
    } catch {
      // ignore
    }
  };

  // Sync per-chat anonymous alias when switching selected chat
  useEffect(() => {
    if (!selectedTicketId) return;
    const saved = localStorage.getItem(`vdpm_chat_alias_${selectedTicketId}`);
    if (saved) {
      setChatAlias(saved);
    } else if (activeTicket?.id === selectedTicketId && activeTicket.admin_name) {
      setChatAlias(activeTicket.admin_name);
    } else {
      setChatAlias("Support Team");
    }
  }, [selectedTicketId, activeTicket?.id, activeTicket?.admin_name]);

  useEffect(() => {
    loadAll();
    const timer = setInterval(loadAll, 5000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (tab !== "support" || !selectedTicketId) return;
    loadActiveChat(selectedTicketId);
    const timer = setInterval(() => loadActiveChat(selectedTicketId), 2500);
    return () => clearInterval(timer);
  }, [tab, selectedTicketId]);

  useEffect(() => {
    if (tab === "support") {
      chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [chatMessages.length, tab]);

  const handlePublish = async (e: React.FormEvent) => {
    e.preventDefault();
    setPublishing(true);
    setPubMsg(null);
    try {
      const form = new FormData();
      form.append("version", version);
      form.append("notes", notes);
      form.append("mandatory", String(mandatory));
      if (directUrl.trim()) form.append("direct_url", directUrl.trim());
      if (installerFile) form.append("installer", installerFile);
      const rel = await apiClient.publishRelease(form);
      setPubMsg(`Published release v${rel.version} successfully!`);
      setNotes("");
      setDirectUrl("");
      setInstallerFile(null);
      await loadAll();
    } catch (err) {
      setPubMsg(err instanceof Error ? err.message : "Failed to publish release");
    } finally {
      setPublishing(false);
    }
  };

  const handleSaveIntegrations = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingCfg(true);
    setCfgMsg(null);
    try {
      await apiClient.saveAdminConfig({
        google_client_id: googleClientId,
        google_client_secret: googleClientSecret || undefined,
        admin_emails: adminEmails,
        supabase_url: supabaseUrl,
        supabase_key: supabaseKey || undefined,
        github_releases_repo: githubRepo,
        github_token: githubToken || undefined,
      });
      setCfgMsg("Credentials saved! OAuth, Cloud Sync & GitHub Releases updated.");
      setGoogleClientSecret("");
      setSupabaseKey("");
      setGithubToken("");
      await loadAll();
    } catch (err) {
      setCfgMsg(err instanceof Error ? err.message : "Failed to save config");
    } finally {
      setSavingCfg(false);
    }
  };

  const handleAdminImageFile = async (file: File) => {
    setAdminAttachErr(null);
    try {
      setAdminPendingImage(await prepareChatImage(file));
    } catch (err) {
      setAdminAttachErr(
        err instanceof Error ? err.message : "Only image files are allowed."
      );
    }
  };

  const downloadChatImage = (dataUrl: string, prefix = "support-attachment") => {
    const extMatch = dataUrl.match(/^data:image\/(png|jpeg|jpg|webp|gif);/i);
    const ext = extMatch ? extMatch[1].replace("jpeg", "jpg") : "png";
    const link = document.createElement("a");
    link.href = dataUrl;
    link.download = `${prefix}-${Date.now()}.${ext}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  const handleAliasBlur = async () => {
    if (!selectedTicketId) return;
    const clean = chatAlias.trim() || "Support Team";
    setChatAlias(clean);
    localStorage.setItem(`vdpm_chat_alias_${selectedTicketId}`, clean);
    try {
      await apiClient.updateTicketAlias(selectedTicketId, clean);
    } catch {
      // ignore transient error
    }
  };

  const handleBanToggle = async (email: string, currentlyBanned: boolean, reason = "") => {
    setBanBusy(true);
    setBanMsg(null);
    try {
      if (currentlyBanned) {
        await apiClient.unbanUser(email);
        setBanMsg(`Unbanned ${email}`);
      } else {
        await apiClient.banUser(email, reason);
        setBanMsg(`Banned ${email}`);
      }
      await loadAll();
    } catch (err) {
      setBanMsg(err instanceof Error ? err.message : "Could not update ban status");
    } finally {
      setBanBusy(false);
    }
  };

  const handleAddModerator = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!modEmailInput.trim()) return;
    setModBusy(true);
    setModMsg(null);
    try {
      await apiClient.addModerator(modEmailInput.trim());
      setModMsg(`Added ${modEmailInput.trim().toLowerCase()} as Moderator`);
      setModEmailInput("");
      await loadAll();
    } catch (err) {
      setModMsg(err instanceof Error ? err.message : "Could not add moderator");
    } finally {
      setModBusy(false);
    }
  };

  const handleRemoveModerator = async (email: string) => {
    setModBusy(true);
    setModMsg(null);
    try {
      await apiClient.removeModerator(email);
      setModMsg(`Removed ${email} from Moderators`);
      await loadAll();
    } catch (err) {
      setModMsg(
        err instanceof Error ? err.message : "Could not remove moderator"
      );
    } finally {
      setModBusy(false);
    }
  };

  const isEmailBanned = (email: string) =>
    Boolean(
      overview?.customers.some(
        (c) => c.email.toLowerCase() === email.toLowerCase() && c.is_banned
      )
    );

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTicketId || (!replyText.trim() && !adminPendingImage)) return;
    const text = replyText.trim();
    const img = adminPendingImage;
    const alias = chatAlias.trim() || "Support Team";
    localStorage.setItem(`vdpm_chat_alias_${selectedTicketId}`, alias);
    setReplyText("");
    setAdminPendingImage(null);
    setAdminAttachErr(null);
    const msg = await apiClient.sendAdminChatMessage(
      selectedTicketId,
      text,
      img,
      alias
    );
    setChatMessages((prev) => [...prev, msg]);
    await loadAll();
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      className="max-w-6xl mx-auto px-4 sm:px-6 pt-8 pb-16 space-y-6"
    >
      {/* Admin Sub-Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex items-center gap-1 p-1 rounded-full apple-glass">
          <button
            type="button"
            onClick={() => setTab("overview")}
            className={`px-4 py-1.5 rounded-full text-xs font-medium transition ${
              tab === "overview"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow"
                : "text-slate-600 dark:text-slate-300"
            }`}
          >
            Customers &amp; Releases
          </button>

          <button
            type="button"
            onClick={() => setTab("support")}
            className={`inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-medium transition ${
              tab === "support"
                ? "bg-blue-600 text-white shadow"
                : "text-slate-600 dark:text-slate-300"
            }`}
          >
            <MessageSquare className="w-3.5 h-3.5" />
            <span>Support Chats</span>
            {totalUnreadChats > 0 ? (
              <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-red-500 text-white font-bold">
                {totalUnreadChats}
              </span>
            ) : null}
          </button>

          {isOwner ? (
            <button
              type="button"
              onClick={() => setTab("settings")}
              className={`px-4 py-1.5 rounded-full text-xs font-medium transition ${
                tab === "settings"
                  ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow"
                  : "text-slate-600 dark:text-slate-300"
              }`}
            >
              API &amp; OAuth Keys
            </button>
          ) : null}
        </div>
      </div>

      {tab === "support" ? (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 h-[600px]">
          {/* Left: Conversations List (Open / Resolved / Archived) */}
          <div className="rounded-3xl apple-glass p-3 flex flex-col overflow-hidden">
            <div className="flex items-center justify-between px-2 pt-1 pb-2">
              <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                Customer Chats
              </span>
              {chatFilter !== "open" ? (
                <span className="text-[10px] text-slate-400">
                  30-day retention
                </span>
              ) : null}
            </div>

            {/* Open / Resolved / Archived Filter Pills with live counts */}
            <div className="grid grid-cols-3 gap-1 p-1 rounded-2xl bg-slate-900/5 dark:bg-white/[0.05] mb-2.5 text-[11px] font-medium">
              <button
                type="button"
                onClick={() => {
                  setChatFilter("open");
                  setSelectedTicketId(openTickets[0]?.id ?? null);
                  if (!openTickets.length) setActiveTicket(null);
                }}
                className={`py-1.5 px-2 rounded-xl transition truncate ${
                  chatFilter === "open"
                    ? "bg-blue-600 text-white shadow"
                    : "text-slate-600 dark:text-slate-300"
                }`}
              >
                Open ({openTickets.length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setChatFilter("resolved");
                  setSelectedTicketId(resolvedTickets[0]?.id ?? null);
                  if (!resolvedTickets.length) setActiveTicket(null);
                }}
                className={`py-1.5 px-2 rounded-xl transition truncate ${
                  chatFilter === "resolved"
                    ? "bg-emerald-600 text-white shadow"
                    : "text-slate-600 dark:text-slate-300"
                }`}
              >
                Resolved ({resolvedTickets.length})
              </button>
              <button
                type="button"
                onClick={() => {
                  setChatFilter("archived");
                  setSelectedTicketId(archivedTickets[0]?.id ?? null);
                  if (!archivedTickets.length) setActiveTicket(null);
                }}
                className={`py-1.5 px-2 rounded-xl transition truncate ${
                  chatFilter === "archived"
                    ? "bg-slate-700 text-white shadow"
                    : "text-slate-600 dark:text-slate-300"
                }`}
              >
                Archived ({archivedTickets.length})
              </button>
            </div>

            <div className="flex-1 overflow-y-auto apple-scroll space-y-1.5 pr-1">
              {visibleTickets.length === 0 ? (
                <div className="text-center text-xs text-slate-500 py-12">
                  No {chatFilter} chats.
                </div>
              ) : (
                visibleTickets.map((t) => {
                  const selected = t.id === selectedTicketId;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setSelectedTicketId(t.id)}
                      className={`w-full text-left p-3 rounded-2xl transition flex items-start gap-2.5 ${
                        selected
                          ? "bg-blue-600 text-white shadow-lg shadow-blue-500/20"
                          : "hover:bg-slate-900/5 dark:hover:bg-white/5"
                      }`}
                    >
                      {t.user_avatar ? (
                        <img
                          src={t.user_avatar}
                          alt={t.user_name}
                          className="w-9 h-9 rounded-full object-cover shrink-0"
                        />
                      ) : (
                        <div className="w-9 h-9 rounded-full bg-blue-500/20 text-blue-400 flex items-center justify-center shrink-0">
                          <User className="w-4 h-4" />
                        </div>
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-1">
                          <span className="text-xs font-semibold truncate">
                            {t.user_name}
                          </span>
                          {t.unread_count > 0 ? (
                            <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-red-500 text-white">
                              {t.unread_count}
                            </span>
                          ) : null}
                        </div>
                        <div
                          className={`text-[11px] truncate ${
                            selected ? "text-blue-100" : "text-slate-500"
                          }`}
                        >
                          {t.subject} · {t.category}
                        </div>
                        <div
                          className={`text-[11px] truncate mt-0.5 ${
                            selected ? "text-white/90" : "text-slate-400"
                          }`}
                        >
                          {t.last_message_preview || "No messages yet"}
                        </div>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          {/* Right: Active Chat Thread */}
          <div className="md:col-span-2 rounded-3xl apple-glass flex flex-col overflow-hidden">
            {activeTicket && selectedTicketId ? (
              <>
                <div className="p-4 border-b border-slate-200/70 dark:border-white/10 flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-slate-900 dark:text-white truncate">
                        {activeTicket.user_name} ({activeTicket.user_email})
                      </span>
                      {isEmailBanned(activeTicket.user_email) ? (
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-red-500/20 text-red-500">
                          Banned
                        </span>
                      ) : null}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Topic: {activeTicket.subject} · Status:{" "}
                      <span
                        className={`capitalize font-medium ${
                          activeTicket.status === "resolved"
                            ? "text-emerald-500"
                            : activeTicket.status === "archived"
                            ? "text-slate-400"
                            : "text-blue-500"
                        }`}
                      >
                        {activeTicket.status}
                      </span>
                      {activeTicket.user_last_seen_at
                        ? ` · User last seen ${new Date(
                            activeTicket.user_last_seen_at * 1000
                          ).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}`
                        : ""}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <button
                      type="button"
                      disabled={banBusy}
                      onClick={() =>
                        handleBanToggle(
                          activeTicket.user_email,
                          isEmailBanned(activeTicket.user_email),
                          "Abuse / policy violation in support chat"
                        )
                      }
                      className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-xs font-medium transition ${
                        isEmailBanned(activeTicket.user_email)
                          ? "bg-emerald-500/15 text-emerald-500 hover:bg-emerald-500/25"
                          : "bg-red-500/15 text-red-500 hover:bg-red-500/25"
                      }`}
                      title="Ban or unban this customer email from using the app"
                    >
                      {isEmailBanned(activeTicket.user_email) ? (
                        <>
                          <ShieldCheck className="w-3.5 h-3.5" />
                          <span>Unban User</span>
                        </>
                      ) : (
                        <>
                          <Ban className="w-3.5 h-3.5" />
                          <span>Ban User</span>
                        </>
                      )}
                    </button>
                    {activeTicket.status !== "resolved" ? (
                      <button
                        type="button"
                        onClick={async () => {
                          await apiClient.resolveAdminTicket(activeTicket.id);
                          await loadActiveChat(activeTicket.id);
                          await loadAll();
                        }}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-xs font-medium bg-emerald-500/15 text-emerald-500 hover:bg-emerald-500/25 transition"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Mark Resolved</span>
                      </button>
                    ) : null}

                    {activeTicket.status !== "archived" ? (
                      <button
                        type="button"
                        onClick={async () => {
                          await apiClient.archiveAdminTicket(activeTicket.id);
                          const remaining = visibleTickets.filter(
                            (t) => t.id !== activeTicket.id
                          );
                          setSelectedTicketId(remaining[0]?.id ?? null);
                          if (!remaining.length) setActiveTicket(null);
                          await loadAll();
                        }}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-xs font-medium bg-slate-500/15 text-slate-500 dark:text-slate-300 hover:bg-slate-500/25 transition"
                        title="Archive chat (auto-deletes after 30 days)"
                      >
                        <Archive className="w-3.5 h-3.5" />
                        <span>Archive</span>
                      </button>
                    ) : null}

                    {activeTicket.status === "resolved" ||
                    activeTicket.status === "archived" ? (
                      <button
                        type="button"
                        onClick={async () => {
                          await apiClient.reopenAdminTicket(activeTicket.id);
                          await loadActiveChat(activeTicket.id);
                          await loadAll();
                        }}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-xs font-medium bg-blue-500/15 text-blue-500 hover:bg-blue-500/25 transition"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                        <span>Reopen</span>
                      </button>
                    ) : null}
                  </div>
                </div>

                <div className="flex-1 overflow-y-auto apple-scroll p-4 space-y-2.5">
                  {chatMessages.map((m) => {
                    const isAdmin = m.sender_role === "admin";
                    return (
                      <div
                        key={m.id}
                        className={`flex ${isAdmin ? "justify-end" : "justify-start"}`}
                      >
                        <div
                          className={`max-w-[75%] rounded-2xl px-3.5 py-2 text-xs space-y-1.5 ${
                            isAdmin
                              ? "bg-blue-600 text-white rounded-br-sm"
                              : "bg-slate-200/80 dark:bg-white/10 text-slate-900 dark:text-white rounded-bl-sm"
                          }`}
                        >
                          {m.image_data ? (
                            <div className="relative group inline-block">
                              <button
                                type="button"
                                onClick={() => setAdminZoomImage(m.image_data!)}
                                className="block rounded-xl overflow-hidden border border-white/15 hover:opacity-95 transition"
                              >
                                <img
                                  src={m.image_data}
                                  alt="User attachment"
                                  className="max-h-56 w-auto object-contain rounded-xl"
                                />
                              </button>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  downloadChatImage(
                                    m.image_data!,
                                    activeTicket.user_name || "chat-image"
                                  );
                                }}
                                className="absolute top-2 right-2 p-1.5 rounded-full bg-black/70 hover:bg-blue-600 text-white shadow opacity-90 group-hover:opacity-100 transition"
                                title="Download full-quality image"
                              >
                                <Download className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          ) : null}
                          {m.body ? (
                            <p className="whitespace-pre-wrap break-words leading-relaxed">
                              {m.body}
                            </p>
                          ) : null}
                          <div
                            className={`flex items-center justify-end gap-1 text-[10px] ${
                              isAdmin ? "text-blue-100" : "text-slate-500"
                            }`}
                          >
                            <span>
                              {new Date(m.created_at * 1000).toLocaleTimeString([], {
                                hour: "2-digit",
                                minute: "2-digit",
                              })}
                            </span>
                            {isAdmin ? (
                              m.seen_by_user ? (
                                <CheckCheck className="w-3.5 h-3.5 text-cyan-200" />
                              ) : (
                                <Check className="w-3.5 h-3.5 opacity-80" />
                              )
                            ) : null}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                  <div ref={chatEndRef} />
                </div>

                {adminPendingImage || adminAttachErr ? (
                  <div className="px-4 pt-2 border-t border-slate-200/60 dark:border-white/10 space-y-1">
                    {adminAttachErr ? (
                      <p className="text-[11px] text-red-500">{adminAttachErr}</p>
                    ) : null}
                    {adminPendingImage ? (
                      <div className="relative inline-block">
                        <img
                          src={adminPendingImage}
                          alt="Pending attachment"
                          className="h-14 rounded-xl border border-blue-500/40 object-cover"
                        />
                        <button
                          type="button"
                          onClick={() => setAdminPendingImage(null)}
                          className="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-red-500 text-white flex items-center justify-center shadow"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                <div className="px-4 py-2 border-t border-slate-200/60 dark:border-white/10 flex flex-wrap items-center justify-between gap-2 bg-slate-900/[0.03] dark:bg-white/[0.03]">
                  <label className="flex items-center gap-2 text-[11px] text-slate-600 dark:text-slate-300 flex-1 min-w-[200px]">
                    <UserCheck className="w-3.5 h-3.5 text-blue-500 shrink-0" />
                    <span className="shrink-0 font-medium">Reply as (Alias):</span>
                    <input
                      type="text"
                      value={chatAlias}
                      onChange={(e) => setChatAlias(e.target.value)}
                      onBlur={handleAliasBlur}
                      placeholder="Support Team"
                      className="flex-1 max-w-[220px] px-2.5 py-1 rounded-lg text-xs bg-white/80 dark:bg-white/[0.08] text-slate-900 dark:text-white border border-slate-300/60 dark:border-white/10 focus:outline-none focus:ring-1 focus:ring-blue-500"
                    />
                  </label>
                  <span className="text-[10px] text-slate-400">
                    Your real email is always hidden from users
                  </span>
                </div>

                <form
                  onSubmit={handleSendReply}
                  className="p-3 border-t border-slate-200/70 dark:border-white/10 flex items-center gap-2"
                >
                  <input
                    ref={adminFileRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/gif"
                    className="hidden"
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (file) await handleAdminImageFile(file);
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => adminFileRef.current?.click()}
                    className="w-10 h-10 rounded-full bg-slate-100 dark:bg-white/[0.08] hover:bg-slate-200 dark:hover:bg-white/[0.14] text-slate-600 dark:text-slate-300 flex items-center justify-center shrink-0"
                    title="Attach image"
                  >
                    <ImagePlus className="w-4 h-4" />
                  </button>
                  <input
                    type="text"
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    onPaste={async (e) => {
                      const items = Array.from(e.clipboardData?.items || []);
                      const imgItem = items.find((it) =>
                        it.type.startsWith("image/")
                      );
                      if (imgItem) {
                        const f = imgItem.getAsFile();
                        if (f) {
                          e.preventDefault();
                          await handleAdminImageFile(f);
                        }
                      }
                    }}
                    placeholder={`Reply to ${activeTicket.user_name} (or paste image)...`}
                    className="flex-1 px-4 py-2.5 rounded-full text-xs bg-slate-100 dark:bg-white/[0.08] text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button
                    type="submit"
                    disabled={!replyText.trim() && !adminPendingImage}
                    className="w-10 h-10 rounded-full bg-blue-600 hover:bg-blue-500 text-white flex items-center justify-center disabled:opacity-50"
                  >
                    <Send className="w-4 h-4" />
                  </button>
                </form>

                {adminZoomImage ? (
                  <div
                    onClick={() => setAdminZoomImage(null)}
                    className="fixed inset-0 z-[60] bg-black/80 backdrop-blur-sm flex items-center justify-center p-6 cursor-zoom-out"
                  >
                    <div
                      onClick={(e) => e.stopPropagation()}
                      className="relative max-w-full max-h-full flex flex-col items-center gap-3 cursor-default"
                    >
                      <div className="flex items-center gap-2 self-end">
                        <button
                          type="button"
                          onClick={() =>
                            downloadChatImage(
                              adminZoomImage,
                              activeTicket?.user_name || "chat-image"
                            )
                          }
                          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white shadow-lg transition"
                        >
                          <Download className="w-4 h-4" />
                          <span>Download Image</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setAdminZoomImage(null)}
                          className="p-2 rounded-full bg-white/15 hover:bg-white/25 text-white transition"
                          aria-label="Close preview"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>
                      <img
                        src={adminZoomImage}
                        alt="Full attachment"
                        className="max-w-[90vw] max-h-[82vh] rounded-2xl shadow-2xl object-contain"
                      />
                    </div>
                  </div>
                ) : null}
              </>
            ) : (
              <div className="flex-1 flex items-center justify-center text-xs text-slate-500">
                Select a customer chat on the left to view &amp; reply.
              </div>
            )}
          </div>
        </div>
      ) : tab === "settings" && isOwner ? (
        <form
          onSubmit={handleSaveIntegrations}
          className="max-w-xl rounded-3xl p-6 apple-glass space-y-3.5"
        >
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-2xl bg-amber-500/15 text-amber-500 flex items-center justify-center">
              <KeyRound className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                Google OAuth &amp; Cloud Backend
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Admin-only configuration (never visible in User Edition)
              </p>
            </div>
          </div>

          <input
            type="text"
            value={googleClientId}
            onChange={(e) => setGoogleClientId(e.target.value)}
            placeholder="Google OAuth Client ID"
            className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
          />

          <input
            type="password"
            value={googleClientSecret}
            onChange={(e) => setGoogleClientSecret(e.target.value)}
            placeholder={
              cfg?.google_client_secret_set
                ? "Google Client Secret (already configured)"
                : "Google Client Secret"
            }
            className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
          />

          <input
            type="text"
            value={adminEmails}
            onChange={(e) => setAdminEmails(e.target.value)}
            placeholder="Authorized Admin Emails"
            className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
          />

          <input
            type="url"
            value={supabaseUrl}
            onChange={(e) => setSupabaseUrl(e.target.value)}
            placeholder="Supabase Project URL (https://xxx.supabase.co)"
            className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
          />

          <input
            type="password"
            value={supabaseKey}
            onChange={(e) => setSupabaseKey(e.target.value)}
            placeholder={
              cfg?.supabase_key_set
                ? "Supabase Key (already configured)"
                : "Supabase API Key"
            }
            className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
          />

          <div className="pt-2 border-t border-slate-200/70 dark:border-white/10 space-y-2.5">
            <div className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
              Unlimited Update Hosting (GitHub Releases — No 50MB Limit)
            </div>
            <input
              type="text"
              value={githubRepo}
              onChange={(e) => setGithubRepo(e.target.value)}
              placeholder="GitHub Repo (e.g. gio755321-creator/vd-pro-max-releases)"
              className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
            />
            <input
              type="password"
              value={githubToken}
              onChange={(e) => setGithubToken(e.target.value)}
              placeholder={
                cfg?.github_token_set
                  ? "GitHub Token (already configured)"
                  : "GitHub Personal Access Token (repo scope)"
              }
              className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
            />
          </div>

          {cfgMsg ? <div className="text-xs text-emerald-500">{cfgMsg}</div> : null}

          <button
            type="submit"
            disabled={savingCfg}
            className="w-full py-3 rounded-2xl bg-slate-900 text-white dark:bg-white dark:text-slate-900 text-xs font-semibold flex items-center justify-center gap-2"
          >
            {savingCfg ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
            <span>Save Credentials</span>
          </button>
        </form>
      ) : (
        <>
          {/* KPI Metrics Row */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="rounded-3xl p-5 apple-glass">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
                <span>Registered Customers</span>
                <Users className="w-4 h-4 text-blue-500" />
              </div>
              <div className="text-3xl font-semibold mt-2 text-slate-900 dark:text-white">
                {overview?.total_customers ?? 0}
              </div>
              <div className="text-[11px] text-emerald-500 mt-1">
                Signed in via Google
              </div>
            </div>

            <div className="rounded-3xl p-5 apple-glass">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
                <span>Total Downloads Tracked</span>
                <Download className="w-4 h-4 text-cyan-500" />
              </div>
              <div className="text-3xl font-semibold mt-2 text-slate-900 dark:text-white">
                {overview?.total_downloads ?? 0}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                Across all installs
              </div>
            </div>

            <div className="rounded-3xl p-5 apple-glass">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
                <span>Cloud Sync &amp; Releases</span>
                <Cloud className="w-4 h-4 text-indigo-500" />
              </div>
              <div className="text-lg font-semibold mt-2 text-slate-900 dark:text-white flex items-center gap-2">
                <span
                  className={`w-2.5 h-2.5 rounded-full ${
                    overview?.cloud_connected ? "bg-emerald-500" : "bg-amber-500"
                  }`}
                />
                {overview?.cloud_connected ? "Supabase Connected" : "Local Mode"}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                {overview?.releases.length ?? 0} published updates
              </div>
            </div>
          </div>

          {/* Moderators + Customers + Downloads */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="space-y-4">
              {isOwner ? (
                <div className="rounded-3xl p-6 apple-glass space-y-4">
                  <div className="flex items-center gap-2.5">
                    <div className="w-10 h-10 rounded-2xl bg-amber-500/15 text-amber-500 flex items-center justify-center">
                      <ShieldCheck className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                        Moderators &amp; Staff Access
                      </h2>
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        Only you (Owner) can grant or revoke Admin panel access
                      </p>
                    </div>
                  </div>

                  <form
                    onSubmit={handleAddModerator}
                    className="flex items-center gap-2"
                  >
                    <input
                      type="email"
                      required
                      value={modEmailInput}
                      onChange={(e) => setModEmailInput(e.target.value)}
                      placeholder="supervisor@gmail.com"
                      className="flex-1 px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
                    />
                    <button
                      type="submit"
                      disabled={modBusy || !modEmailInput.trim()}
                      className="px-4 py-2.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-white text-xs font-semibold disabled:opacity-50 transition"
                    >
                      Add Moderator
                    </button>
                  </form>

                  {modMsg ? (
                    <div className="text-xs text-emerald-500">{modMsg}</div>
                  ) : null}

                  <div className="space-y-2 max-h-48 overflow-y-auto apple-scroll">
                    {!overview?.moderators?.length ? (
                      <p className="text-xs text-slate-500">
                        No moderators added yet. Only your Owner account has Admin access.
                      </p>
                    ) : (
                      overview.moderators.map((m) => (
                        <div
                          key={m.email}
                          className="rounded-2xl p-3 apple-card-elevated flex items-center justify-between gap-2 text-xs"
                        >
                          <div className="min-w-0">
                            <div className="font-semibold truncate text-slate-900 dark:text-white">
                              {m.email}
                            </div>
                            <div className="text-[11px] text-slate-500">
                              Added {new Date(m.added_at * 1000).toLocaleDateString()}
                            </div>
                          </div>
                          <button
                            type="button"
                            disabled={modBusy}
                            onClick={() => handleRemoveModerator(m.email)}
                            className="px-2.5 py-1 rounded-full text-[11px] font-medium bg-red-500/15 text-red-500 hover:bg-red-500/25 transition shrink-0"
                          >
                            Remove
                          </button>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              ) : (
                <div className="rounded-3xl p-6 apple-glass space-y-2">
                  <div className="flex items-center gap-2.5">
                    <div className="w-10 h-10 rounded-2xl bg-blue-500/15 text-blue-500 flex items-center justify-center">
                      <ShieldCheck className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                        Moderator Workspace
                      </h2>
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        You can review customer activity, manage bans, and answer Support Chats.
                      </p>
                    </div>
                  </div>
                </div>
              )}

              {isOwner ? (
                <form
                  onSubmit={handlePublish}
                  className="rounded-3xl p-6 apple-glass space-y-4"
                >
                  <div className="flex items-center gap-2.5">
                    <div className="w-10 h-10 rounded-2xl bg-blue-500/15 text-blue-500 flex items-center justify-center">
                      <Rocket className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                        Push Desktop Update
                      </h2>
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        Optional: manage linked desktop app releases
                      </p>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium mb-1">Version</label>
                      <input
                        type="text"
                        required
                        value={version}
                        onChange={(e) => setVersion(e.target.value)}
                        placeholder="1.0.2"
                        className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium mb-1">
                        Direct Download URL
                      </label>
                      <input
                        type="url"
                        value={directUrl}
                        onChange={(e) => setDirectUrl(e.target.value)}
                        placeholder="https://github.com/..."
                        className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
                      />
                    </div>
                  </div>

                  <textarea
                    rows={2}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Release notes..."
                    className="w-full px-3.5 py-2.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
                  />

                  {pubMsg ? (
                    <div className="text-xs text-emerald-500 flex items-center gap-1.5">
                      <CheckCircle2 className="w-4 h-4" />
                      <span>{pubMsg}</span>
                    </div>
                  ) : null}

                  <button
                    type="submit"
                    disabled={publishing}
                    className="w-full py-2.5 rounded-2xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-lg shadow-blue-500/25 flex items-center justify-center gap-2"
                  >
                    {publishing ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
                    <span>Publish Release v{version}</span>
                  </button>
                </form>
              ) : null}
            </div>

            <div className="space-y-4">
              <div className="rounded-3xl p-5 apple-glass space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                    Registered Customers ({overview?.customers.length ?? 0})
                  </h3>
                  {banMsg ? (
                    <span className="text-[11px] text-amber-500 font-medium">
                      {banMsg}
                    </span>
                  ) : null}
                </div>

                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (!banEmailInput.trim()) return;
                    await handleBanToggle(
                      banEmailInput.trim(),
                      false,
                      banReasonInput.trim()
                    );
                    setBanEmailInput("");
                    setBanReasonInput("");
                  }}
                  className="flex flex-wrap items-center gap-2"
                >
                  <input
                    type="email"
                    value={banEmailInput}
                    onChange={(e) => setBanEmailInput(e.target.value)}
                    placeholder="Ban email address..."
                    className="flex-1 min-w-[160px] px-3 py-1.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
                  />
                  <input
                    type="text"
                    value={banReasonInput}
                    onChange={(e) => setBanReasonInput(e.target.value)}
                    placeholder="Reason (optional)"
                    className="w-36 px-3 py-1.5 rounded-xl text-xs bg-white/80 dark:bg-white/[0.07] border border-slate-300/70 dark:border-white/10"
                  />
                  <button
                    type="submit"
                    disabled={banBusy || !banEmailInput.trim()}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl text-xs font-semibold bg-red-600 hover:bg-red-500 text-white disabled:opacity-50 transition"
                  >
                    <Ban className="w-3.5 h-3.5" />
                    <span>Ban Email</span>
                  </button>
                </form>

                {!overview?.customers.length ? (
                  <p className="text-xs text-slate-500">
                    No customer sign-ins recorded yet.
                  </p>
                ) : (
                  <div className="space-y-2 max-h-56 overflow-y-auto apple-scroll">
                    {overview.customers.map((c) => (
                      <div
                        key={c.email}
                        className="rounded-2xl p-3 apple-card-elevated flex items-center justify-between gap-2 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="font-semibold truncate">{c.name}</span>
                            {c.is_banned ? (
                              <span className="px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-red-500/20 text-red-500">
                                Banned
                              </span>
                            ) : null}
                          </div>
                          <div className="text-slate-500 truncate">{c.email}</div>
                        </div>
                        <div className="flex items-center gap-2.5 shrink-0">
                          <div className="text-right">
                            <div className="font-semibold text-blue-500">
                              {c.total_downloads} downloads
                            </div>
                            <div className="text-[11px] text-slate-500">
                              v{c.app_version}
                            </div>
                          </div>
                          <button
                            type="button"
                            disabled={banBusy}
                            onClick={() =>
                              handleBanToggle(
                                c.email,
                                Boolean(c.is_banned),
                                "Banned by administrator"
                              )
                            }
                            className={`px-2.5 py-1 rounded-full text-[11px] font-medium transition ${
                              c.is_banned
                                ? "bg-emerald-500/15 text-emerald-500 hover:bg-emerald-500/25"
                                : "bg-red-500/15 text-red-500 hover:bg-red-500/25"
                            }`}
                          >
                            {c.is_banned ? "Unban" : "Ban"}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="rounded-3xl p-5 apple-glass space-y-3">
                <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                  Live User Downloads ({overview?.recent_downloads.length ?? 0})
                </h3>
                {!overview?.recent_downloads.length ? (
                  <p className="text-xs text-slate-500">
                    No downloads tracked yet.
                  </p>
                ) : (
                  <div className="space-y-2 max-h-48 overflow-y-auto">
                    {overview.recent_downloads.map((d) => (
                      <div
                        key={d.id}
                        className="rounded-2xl p-3 apple-card-elevated flex items-center justify-between gap-2 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="font-semibold truncate">{d.title}</div>
                          <div className="text-[11px] text-slate-500 truncate">
                            {d.user_email} · {d.platform} · {d.quality_id}
                          </div>
                        </div>
                        <span className="shrink-0 text-[11px] text-slate-500">
                          {formatBytes(d.total_bytes)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </motion.div>
  );
};
