# Video Downloader Pro Max — Standalone Website Edition

Isolated 100% free-hostable web application (`website/`) separated from the Electron desktop app.

## Features
- Multi-user Google OAuth 2.0 authentication with signed HTTP-only session cookies (`vdpm_web_session`).
- Strict role separation:
  - Owner Admin (`jinro404x404@gmail.com`): full dashboard, API/OAuth config, and Moderator management (add/remove supervisor emails).
  - Moderators (`المشرفين`): customer monitoring, ban/unban, and Support Chats (alias + image download + 30-day archive).
  - Standard Users: Studio, 3D Universe, auto platform switching, fast section clipping, browser downloads, synced History, and Live Support Chat.

## Free 100% Hosting (Render.com Docker — $0 / No Credit Card)
1. Push this `website/` directory to its own GitHub repository.
2. Create a **New Web Service** (or Blueprint via `render.yaml`) on [Render](https://render.com) choosing the **Free** plan.
3. Set environment variables in Render (`VDPM_GOOGLE_CLIENT_ID`, `VDPM_GOOGLE_CLIENT_SECRET`, `VDPM_SUPABASE_URL`, `VDPM_SUPABASE_KEY`, `VDPM_OWNER_EMAIL`).
4. Add `https://<your-service>.onrender.com/api/auth/google/callback` to Google Cloud Console -> Authorized redirect URIs.
