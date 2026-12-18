import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Check,
  CheckCheck,
  Headphones,
  ImagePlus,
  MessageCircle,
  Plus,
  Send,
  X,
} from "lucide-react";
import { apiClient } from "../api/client";
import type { SupportMessage, SupportTicket } from "../types";
import { prepareChatImage } from "../utils/imageAttachment";

export const SupportChatWidget: React.FC = () => {
  const [open, setOpen] = useState(false);
  const [tickets, setTickets] = useState<SupportTicket[]>([]);
  const [activeTicketId, setActiveTicketId] = useState<string | null>(null);
  const [activeTicket, setActiveTicket] = useState<SupportTicket | null>(null);
  const [messages, setMessages] = useState<SupportMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [pendingImage, setPendingImage] = useState<string | null>(null);
  const [attachError, setAttachError] = useState<string | null>(null);
  const [zoomImage, setZoomImage] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newCategory, setNewCategory] = useState<"support" | "feedback" | "bug">(
    "support"
  );
  const [newSubject, setNewSubject] = useState("");

  const endRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const totalUnread = tickets.reduce((acc, t) => acc + (t.unread_count || 0), 0);

  const loadTickets = async () => {
    try {
      const list = await apiClient.listUserTickets();
      setTickets(list);
      if (!activeTicketId && list.length > 0) {
        setActiveTicketId(list[0].id);
      }
    } catch {
      // ignore transient error
    }
  };

  const loadThread = async (ticketId: string) => {
    try {
      const res = await apiClient.getUserTicketThread(ticketId);
      setActiveTicket(res.ticket);
      setMessages(res.messages);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadTickets();
    const t = setInterval(loadTickets, 4000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    if (!open || !activeTicketId) return;
    loadThread(activeTicketId);
    const t = setInterval(() => loadThread(activeTicketId), 2500);
    return () => clearInterval(t);
  }, [open, activeTicketId]);

  useEffect(() => {
    if (open) {
      endRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages.length, open]);

  const handleImageFile = async (file: File) => {
    setAttachError(null);
    try {
      const dataUrl = await prepareChatImage(file);
      setPendingImage(dataUrl);
    } catch (err) {
      setAttachError(
        err instanceof Error ? err.message : "Only image files are allowed."
      );
    }
  };

  const handlePaste = async (e: React.ClipboardEvent<HTMLInputElement>) => {
    const items = Array.from(e.clipboardData?.items || []);
    const imgItem = items.find((it) => it.type.startsWith("image/"));
    if (imgItem) {
      const file = imgItem.getAsFile();
      if (file) {
        e.preventDefault();
        await handleImageFile(file);
      }
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if ((!draft.trim() && !pendingImage) || sending) return;
    const text = draft.trim();
    const img = pendingImage;
    setDraft("");
    setPendingImage(null);
    setAttachError(null);
    setSending(true);
    try {
      if (!activeTicketId) {
        const created = await apiClient.createUserTicket({
          subject: newSubject.trim() || "Live Support",
          category: newCategory,
          initial_message: text,
          initial_image_data: img,
        });
        setActiveTicketId(created.ticket.id);
        setActiveTicket(created.ticket);
        setMessages(created.messages);
        setCreating(false);
        await loadTickets();
      } else {
        const msg = await apiClient.sendUserChatMessage(
          activeTicketId,
          text,
          img
        );
        setMessages((prev) => [...prev, msg]);
        await loadTickets();
      }
    } catch (err) {
      setAttachError(
        err instanceof Error ? err.message : "Failed to send message."
      );
    } finally {
      setSending(false);
    }
  };

  const handleStartNewTicket = () => {
    setActiveTicketId(null);
    setActiveTicket(null);
    setMessages([]);
    setNewSubject("");
    setPendingImage(null);
    setAttachError(null);
    setCreating(true);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="fixed bottom-5 right-5 z-40 w-13 h-13 w-12 h-12 sm:w-14 sm:h-14 rounded-full bg-gradient-to-br from-blue-600 to-cyan-500 text-white shadow-2xl shadow-blue-500/40 flex items-center justify-center hover:scale-105 active:scale-95 transition"
        aria-label="Live Support & Feedback"
      >
        {open ? (
          <X className="w-6 h-6" />
        ) : (
          <>
            <MessageCircle className="w-6 h-6" />
            {totalUnread > 0 ? (
              <span className="absolute -top-1 -right-1 min-w-[20px] h-5 px-1 rounded-full bg-red-500 text-white text-[11px] font-bold flex items-center justify-center shadow">
                {totalUnread}
              </span>
            ) : null}
          </>
        )}
      </button>

      <AnimatePresence>
        {open ? (
          <motion.div
            initial={{ opacity: 0, y: 16, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 14, scale: 0.96 }}
            transition={{ duration: 0.2 }}
            className="fixed bottom-20 right-5 z-50 w-[370px] max-w-[calc(100vw-2.5rem)] h-[500px] max-h-[calc(100vh-7rem)] rounded-[28px] apple-card-elevated shadow-2xl flex flex-col overflow-hidden border border-slate-300/60 dark:border-white/15"
          >
            {/* Chat Header */}
            <div className="p-4 border-b border-slate-200/70 dark:border-white/10 flex items-center justify-between gap-2 bg-gradient-to-r from-blue-600/10 to-cyan-500/10">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-9 h-9 rounded-full bg-blue-600 text-white flex items-center justify-center shrink-0">
                  <Headphones className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-sm font-semibold text-slate-900 dark:text-white truncate">
                    {activeTicket?.admin_joined
                      ? activeTicket.admin_name || "Support Team"
                      : "Live Support & Feedback"}
                  </div>
                  <div className="text-[11px] flex items-center gap-1.5 text-slate-500 dark:text-slate-400">
                    <span
                      className={`w-2 h-2 rounded-full ${
                        activeTicket?.status === "resolved"
                          ? "bg-emerald-500"
                          : activeTicket?.status === "archived"
                          ? "bg-slate-400"
                          : activeTicket?.admin_joined
                          ? "bg-emerald-500"
                          : "bg-amber-400 animate-pulse"
                      }`}
                    />
                    {activeTicket?.status === "resolved" ? (
                      <span>Ticket resolved</span>
                    ) : activeTicket?.status === "archived" ? (
                      <span>Ticket closed</span>
                    ) : activeTicket?.admin_joined ? (
                      <span>
                        Support joined
                        {activeTicket.admin_last_seen_at
                          ? ` · Seen ${new Date(
                              activeTicket.admin_last_seen_at * 1000
                            ).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}`
                          : ""}
                      </span>
                    ) : activeTicket ? (
                      <span>Waiting for support agent...</span>
                    ) : (
                      <span>Send message or error screenshot</span>
                    )}
                  </div>
                </div>
              </div>

              <button
                type="button"
                onClick={handleStartNewTicket}
                className="p-1.5 rounded-full hover:bg-black/5 dark:hover:bg-white/10 text-slate-600 dark:text-slate-300"
                title="New Ticket"
              >
                <Plus className="w-4 h-4" />
              </button>
            </div>

            {tickets.length > 1 && !creating ? (
              <div className="px-3 py-2 border-b border-slate-200/60 dark:border-white/10 flex gap-1.5 overflow-x-auto">
                {tickets.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setActiveTicketId(t.id)}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-medium shrink-0 transition ${
                      t.id === activeTicketId
                        ? "bg-blue-600 text-white"
                        : "bg-slate-900/5 dark:bg-white/10 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {t.subject}
                    {t.unread_count > 0 ? ` (${t.unread_count})` : ""}
                  </button>
                ))}
              </div>
            ) : null}

            {/* Messages Area */}
            <div className="flex-1 overflow-y-auto apple-scroll p-4 space-y-2.5">
              {!activeTicketId || creating ? (
                <div className="space-y-3 p-3 rounded-2xl bg-slate-900/5 dark:bg-white/5 text-xs">
                  <div className="font-semibold text-slate-900 dark:text-white">
                    Start a Support Ticket or Send Feedback
                  </div>
                  <div className="flex gap-1.5">
                    {(["support", "feedback", "bug"] as const).map((cat) => (
                      <button
                        key={cat}
                        type="button"
                        onClick={() => setNewCategory(cat)}
                        className={`px-2.5 py-1 rounded-full capitalize text-[11px] font-medium ${
                          newCategory === cat
                            ? "bg-blue-600 text-white"
                            : "bg-slate-900/10 dark:bg-white/10 text-slate-600 dark:text-slate-300"
                        }`}
                      >
                        {cat}
                      </button>
                    ))}
                  </div>
                  <input
                    type="text"
                    value={newSubject}
                    onChange={(e) => setNewSubject(e.target.value)}
                    placeholder="Topic (e.g. Video link help or Error screenshot)"
                    className="w-full px-3 py-2 rounded-xl text-xs bg-white dark:bg-slate-900 border border-slate-300/70 dark:border-white/10"
                  />
                  <p className="text-[11px] text-slate-500">
                    You can type a message and attach or paste an error screenshot image.
                  </p>
                </div>
              ) : messages.length === 0 ? (
                <div className="text-center text-xs text-slate-500 py-8">
                  Send a message or screenshot below to start chatting with support.
                </div>
              ) : (
                messages.map((m) => {
                  const mine = m.sender_role === "user";
                  return (
                    <div
                      key={m.id}
                      className={`flex ${mine ? "justify-end" : "justify-start"}`}
                    >
                      <div
                        className={`max-w-[82%] rounded-2xl px-3.5 py-2 text-xs shadow-sm space-y-1.5 ${
                          mine
                            ? "bg-blue-600 text-white rounded-br-sm"
                            : "bg-slate-200/80 dark:bg-white/10 text-slate-900 dark:text-white rounded-bl-sm"
                        }`}
                      >
                        {!mine ? (
                          <div className="text-[10px] font-semibold text-blue-500 dark:text-cyan-300">
                            {m.sender_name}
                          </div>
                        ) : null}
                        {m.image_data ? (
                          <button
                            type="button"
                            onClick={() => setZoomImage(m.image_data!)}
                            onContextMenu={(e) => e.preventDefault()}
                            className="block rounded-xl overflow-hidden border border-white/15 hover:opacity-95 transition select-none"
                          >
                            <img
                              src={m.image_data}
                              alt="Attachment"
                              draggable={false}
                              onContextMenu={(e) => e.preventDefault()}
                              className="max-h-44 w-auto object-contain rounded-xl pointer-events-none select-none"
                            />
                          </button>
                        ) : null}
                        {m.body ? (
                          <p className="whitespace-pre-wrap break-words leading-relaxed">
                            {m.body}
                          </p>
                        ) : null}
                        <div
                          className={`flex items-center justify-end gap-1 text-[10px] ${
                            mine ? "text-blue-100" : "text-slate-500 dark:text-slate-400"
                          }`}
                        >
                          <span>
                            {new Date(m.created_at * 1000).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                          {mine ? (
                            m.seen_by_admin ? (
                              <CheckCheck className="w-3.5 h-3.5 text-cyan-200" />
                            ) : (
                              <Check className="w-3.5 h-3.5 opacity-80" />
                            )
                          ) : null}
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
              <div ref={endRef} />
            </div>

            {/* Pending Image Preview or Validation Error */}
            {pendingImage || attachError ? (
              <div className="px-3 pt-2 border-t border-slate-200/60 dark:border-white/10 space-y-1.5">
                {attachError ? (
                  <p className="text-[11px] text-red-500">{attachError}</p>
                ) : null}
                {pendingImage ? (
                  <div className="relative inline-block">
                    <img
                      src={pendingImage}
                      alt="Pending screenshot"
                      className="h-14 rounded-xl border border-blue-500/40 object-cover"
                    />
                    <button
                      type="button"
                      onClick={() => setPendingImage(null)}
                      className="absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-red-500 text-white flex items-center justify-center shadow"
                      aria-label="Remove image"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                ) : null}
              </div>
            ) : null}

            {/* Composer */}
            <form
              onSubmit={handleSend}
              className="p-3 border-t border-slate-200/70 dark:border-white/10 flex items-center gap-2"
            >
              <input
                ref={fileInputRef}
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                className="hidden"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) await handleImageFile(file);
                }}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="w-9 h-9 rounded-full bg-slate-100 dark:bg-white/[0.08] hover:bg-slate-200 dark:hover:bg-white/[0.14] text-slate-600 dark:text-slate-300 flex items-center justify-center shrink-0 transition"
                title="Attach screenshot image (images only)"
              >
                <ImagePlus className="w-4 h-4" />
              </button>

              <input
                type="text"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onPaste={handlePaste}
                placeholder="Type or paste screenshot..."
                className="flex-1 px-3.5 py-2.5 rounded-full text-xs bg-slate-100 dark:bg-white/[0.08] text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <button
                type="submit"
                disabled={(!draft.trim() && !pendingImage) || sending}
                className="w-9 h-9 rounded-full bg-blue-600 hover:bg-blue-500 text-white flex items-center justify-center disabled:opacity-50 transition shrink-0"
                aria-label="Send message"
              >
                <Send className="w-4 h-4" />
              </button>
            </form>
          </motion.div>
        ) : null}
      </AnimatePresence>

      {/* Lightbox Image Zoom (view-only, download disabled for users) */}
      {zoomImage ? (
        <div
          onClick={() => setZoomImage(null)}
          onContextMenu={(e) => e.preventDefault()}
          className="fixed inset-0 z-[60] bg-black/80 backdrop-blur-sm flex items-center justify-center p-6 cursor-zoom-out select-none"
        >
          <img
            src={zoomImage}
            alt="Full screenshot"
            draggable={false}
            onContextMenu={(e) => e.preventDefault()}
            className="max-w-full max-h-full rounded-2xl shadow-2xl pointer-events-none select-none"
          />
        </div>
      ) : null}
    </>
  );
};
