import type {
  AdminOverviewResponse,
  AppConfigState,
  DownloadRequest,
  HistoryEntry,
  IntegrationsConfigState,
  JobStatusResponse,
  ModeratorSummary,
  PlatformId,
  ReleaseInfo,
  SupportMessage,
  SupportTicket,
  TicketThreadResponse,
  UpdateCheckResponse,
  UserProfile,
  VideoInspectResponse,
} from "../types";

export class ApiError extends Error {
  requiresAuth: boolean;
  status: number;

  constructor(message: string, status: number, requiresAuth = false) {
    super(message);
    this.status = status;
    this.requiresAuth = requiresAuth;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const isFormData = init?.body instanceof FormData;
  const resp = await fetch(url, {
    credentials: "same-origin",
    headers: isFormData
      ? init?.headers
      : { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });

  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    let requiresAuth = resp.status === 401;
    try {
      const data = await resp.json();
      if (typeof data?.detail === "string") {
        msg = data.detail;
      } else if (data?.detail?.message) {
        msg = data.detail.message;
        requiresAuth = Boolean(data.detail.requires_auth);
      }
    } catch {
      // ignore non-json error bodies
    }
    throw new ApiError(msg, resp.status, requiresAuth);
  }
  return resp.json() as Promise<T>;
}

export const apiClient = {
  getAppState(): Promise<AppConfigState> {
    return requestJson<AppConfigState>("/api/app/state");
  },

  startGoogleAuth(): Promise<{ auth_url: string }> {
    return requestJson<{ auth_url: string }>("/api/auth/google/start");
  },

  localPreviewSignIn(email: string, name: string): Promise<UserProfile> {
    return requestJson<UserProfile>("/api/auth/local-signin", {
      method: "POST",
      body: JSON.stringify({ email, name }),
    });
  },

  logout(): Promise<{ signed_out: boolean }> {
    return requestJson<{ signed_out: boolean }>("/api/auth/logout", {
      method: "POST",
    });
  },

  updateDownloadDir(path: string): Promise<{ default_download_dir: string }> {
    return requestJson<{ default_download_dir: string }>("/api/settings/download-dir", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  },

  openLocalPath(path: string): Promise<{ opened: boolean }> {
    return requestJson<{ opened: boolean }>("/api/desktop/open-path", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  },

  getHistory(): Promise<HistoryEntry[]> {
    return requestJson<HistoryEntry[]>("/api/history");
  },

  deleteHistoryEntry(id: string): Promise<{ deleted: boolean }> {
    return requestJson<{ deleted: boolean }>(`/api/history/${id}`, {
      method: "DELETE",
    });
  },

  clearHistory(): Promise<{ cleared: boolean }> {
    return requestJson<{ cleared: boolean }>("/api/history/clear", {
      method: "POST",
    });
  },

  recordHistory(payload: {
    url: string;
    title: string;
    platform: string;
    quality_id: string;
    save_data: boolean;
    total_bytes: number;
  }): Promise<{ recorded: boolean; id: string }> {
    return requestJson<{ recorded: boolean; id: string }>("/api/history/record", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  checkUpdates(): Promise<UpdateCheckResponse> {
    return requestJson<UpdateCheckResponse>("/api/updates/check");
  },

  getAdminOverview(): Promise<AdminOverviewResponse> {
    return requestJson<AdminOverviewResponse>("/api/admin/overview");
  },

  getAdminConfig(): Promise<IntegrationsConfigState> {
    return requestJson<IntegrationsConfigState>("/api/admin/config");
  },

  saveAdminConfig(payload: {
    google_client_id?: string;
    google_client_secret?: string;
    admin_emails?: string;
    supabase_url?: string;
    supabase_key?: string;
    github_releases_repo?: string;
    github_token?: string;
  }): Promise<{ saved: boolean }> {
    return requestJson<{ saved: boolean }>("/api/admin/config", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  publishRelease(form: FormData): Promise<ReleaseInfo> {
    return requestJson<ReleaseInfo>("/api/admin/releases", {
      method: "POST",
      body: form,
    });
  },

  listUserTickets(): Promise<SupportTicket[]> {
    return requestJson<SupportTicket[]>("/api/chat/tickets");
  },

  createUserTicket(payload: {
    subject: string;
    category: "support" | "feedback" | "bug";
    initial_message?: string;
    initial_image_data?: string | null;
  }): Promise<TicketThreadResponse> {
    return requestJson<TicketThreadResponse>("/api/chat/tickets", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  getUserTicketThread(ticketId: string): Promise<TicketThreadResponse> {
    return requestJson<TicketThreadResponse>(`/api/chat/tickets/${ticketId}`);
  },

  sendUserChatMessage(
    ticket_id: string,
    body: string,
    image_data?: string | null
  ): Promise<SupportMessage> {
    return requestJson<SupportMessage>("/api/chat/messages", {
      method: "POST",
      body: JSON.stringify({ ticket_id, body, image_data: image_data || null }),
    });
  },

  listAdminTickets(): Promise<SupportTicket[]> {
    return requestJson<SupportTicket[]>("/api/admin/chat/tickets");
  },

  getAdminTicketThread(ticketId: string): Promise<TicketThreadResponse> {
    return requestJson<TicketThreadResponse>(
      `/api/admin/chat/tickets/${ticketId}`
    );
  },

  sendAdminChatMessage(
    ticket_id: string,
    body: string,
    image_data?: string | null,
    sender_alias?: string | null
  ): Promise<SupportMessage> {
    return requestJson<SupportMessage>("/api/admin/chat/messages", {
      method: "POST",
      body: JSON.stringify({
        ticket_id,
        body,
        image_data: image_data || null,
        sender_alias: sender_alias?.trim() || null,
      }),
    });
  },

  updateTicketAlias(ticketId: string, alias: string): Promise<{ alias: string }> {
    return requestJson<{ alias: string }>(
      `/api/admin/chat/tickets/${ticketId}/alias`,
      {
        method: "POST",
        body: JSON.stringify({ alias }),
      }
    );
  },

  banUser(email: string, reason = ""): Promise<{ banned: boolean; email: string }> {
    return requestJson<{ banned: boolean; email: string }>("/api/admin/users/ban", {
      method: "POST",
      body: JSON.stringify({ email, reason }),
    });
  },

  unbanUser(email: string): Promise<{ banned: boolean; email: string }> {
    return requestJson<{ banned: boolean; email: string }>("/api/admin/users/unban", {
      method: "POST",
      body: JSON.stringify({ email }),
    });
  },

  addModerator(email: string): Promise<ModeratorSummary> {
    return requestJson<ModeratorSummary>("/api/admin/moderators/add", {
      method: "POST",
      body: JSON.stringify({ email }),
    });
  },

  removeModerator(email: string): Promise<{ removed: boolean; email: string }> {
    return requestJson<{ removed: boolean; email: string }>(
      "/api/admin/moderators/remove",
      {
        method: "POST",
        body: JSON.stringify({ email }),
      }
    );
  },

  resolveAdminTicket(ticketId: string): Promise<{ resolved: boolean }> {
    return requestJson<{ resolved: boolean }>(
      `/api/admin/chat/tickets/${ticketId}/resolve`,
      { method: "POST" }
    );
  },

  archiveAdminTicket(ticketId: string): Promise<{ archived: boolean }> {
    return requestJson<{ archived: boolean }>(
      `/api/admin/chat/tickets/${ticketId}/archive`,
      { method: "POST" }
    );
  },

  reopenAdminTicket(ticketId: string): Promise<{ reopened: boolean }> {
    return requestJson<{ reopened: boolean }>(
      `/api/admin/chat/tickets/${ticketId}/reopen`,
      { method: "POST" }
    );
  },

  inspectVideo(payload: {
    url: string;
    platform?: PlatformId;
  }): Promise<VideoInspectResponse> {
    return requestJson<VideoInspectResponse>("/api/inspect", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  inspectInvidiousPayload(payload: {
    url: string;
    vid: string;
    host: string;
    payload: Record<string, unknown>;
  }): Promise<VideoInspectResponse> {
    return requestJson<VideoInspectResponse>("/api/inspect/invidious", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  startDownload(payload: DownloadRequest): Promise<JobStatusResponse> {
    return requestJson<JobStatusResponse>("/api/download", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listJobs(): Promise<JobStatusResponse[]> {
    return requestJson<JobStatusResponse[]>("/api/jobs");
  },

  deleteJob(jobId: string): Promise<{ deleted: boolean }> {
    return requestJson<{ deleted: boolean }>(`/api/jobs/${jobId}`, {
      method: "DELETE",
    });
  },

  clearFinished(): Promise<{ removed: number }> {
    return requestJson<{ removed: number }>("/api/jobs/clear-finished", {
      method: "POST",
    });
  },

  previewUrl(url: string, platform?: PlatformId): string {
    const params = new URLSearchParams({ url });
    if (platform) params.set("platform", platform);
    return `/api/preview?${params.toString()}`;
  },
};
