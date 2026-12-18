from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Optional

from ..config import DB_PATH, DEFAULT_USER_SAVE_DIR
from ..models import (
    HistoryEntry,
    ReleaseInfo,
    SupportMessage,
    SupportTicket,
    UserProfile,
)


class LocalDatabase:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_session (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    name TEXT NOT NULL,
                    avatar_url TEXT,
                    role TEXT NOT NULL,
                    signed_in_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS download_history (
                    id TEXT PRIMARY KEY,
                    user_email TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    quality_id TEXT NOT NULL,
                    save_data INTEGER NOT NULL DEFAULT 0,
                    total_bytes INTEGER NOT NULL DEFAULT 0,
                    file_paths_json TEXT NOT NULL,
                    thumbnail TEXT,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS local_releases (
                    version TEXT PRIMARY KEY,
                    notes TEXT NOT NULL,
                    download_url TEXT,
                    filename TEXT,
                    published_at REAL NOT NULL,
                    mandatory INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS support_tickets (
                    id TEXT PRIMARY KEY,
                    user_email TEXT NOT NULL,
                    user_name TEXT NOT NULL,
                    user_avatar TEXT,
                    subject TEXT NOT NULL DEFAULT 'Live Support',
                    category TEXT NOT NULL DEFAULT 'support',
                    status TEXT NOT NULL DEFAULT 'waiting',
                    admin_joined INTEGER NOT NULL DEFAULT 0,
                    admin_name TEXT,
                    admin_last_seen_at REAL,
                    user_last_seen_at REAL,
                    last_message_preview TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS support_messages (
                    id TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL,
                    sender_role TEXT NOT NULL,
                    sender_name TEXT NOT NULL,
                    sender_email TEXT NOT NULL,
                    body TEXT NOT NULL,
                    seen_by_admin INTEGER NOT NULL DEFAULT 0,
                    seen_by_user INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS banned_users (
                    email TEXT PRIMARY KEY,
                    reason TEXT NOT NULL DEFAULT '',
                    banned_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS moderators (
                    email TEXT PRIMARY KEY,
                    added_by TEXT NOT NULL DEFAULT '',
                    added_at REAL NOT NULL
                );
                """
            )

    def get_setting(self, key: str, default: str = "") -> str:
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_default_download_dir(self) -> str:
        saved = self.get_setting("default_download_dir")
        if saved and Path(saved).exists():
            return saved
        DEFAULT_USER_SAVE_DIR.mkdir(parents=True, exist_ok=True)
        return str(DEFAULT_USER_SAVE_DIR)

    def set_default_download_dir(self, path_str: str) -> str:
        target = Path(path_str)
        target.mkdir(parents=True, exist_ok=True)
        self.set_setting("default_download_dir", str(target))
        return str(target)

    def get_current_user(self) -> Optional[UserProfile]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, email, name, avatar_url, role, signed_in_at FROM auth_session LIMIT 1"
            ).fetchone()
            if not row:
                return None
            return UserProfile(
                id=row["id"],
                email=row["email"],
                name=row["name"],
                avatar_url=row["avatar_url"],
                role=row["role"],
                signed_in_at=float(row["signed_in_at"]),
            )

    def save_current_user(self, user: UserProfile) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM auth_session")
            conn.execute(
                "INSERT INTO auth_session (id, email, name, avatar_url, role, signed_in_at) VALUES (?, ?, ?, ?, ?, ?)",
                (user.id, user.email, user.name, user.avatar_url, user.role, user.signed_in_at),
            )

    def clear_current_user(self) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM auth_session")

    def add_history(self, entry: HistoryEntry) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO download_history
                (id, user_email, url, title, platform, quality_id, save_data, total_bytes, file_paths_json, thumbnail, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.id,
                    entry.user_email,
                    entry.url,
                    entry.title,
                    entry.platform,
                    entry.quality_id,
                    1 if entry.save_data else 0,
                    entry.total_bytes,
                    json.dumps(entry.file_paths),
                    entry.thumbnail,
                    entry.created_at,
                ),
            )

    def list_history(self, user_email: Optional[str] = None, limit: int = 200) -> list[HistoryEntry]:
        with self._conn() as conn:
            if user_email:
                rows = conn.execute(
                    "SELECT * FROM download_history WHERE user_email = ? ORDER BY created_at DESC LIMIT ?",
                    (user_email, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM download_history ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            HistoryEntry(
                id=r["id"],
                user_email=r["user_email"],
                url=r["url"],
                title=r["title"],
                platform=r["platform"],
                quality_id=r["quality_id"],
                save_data=bool(r["save_data"]),
                total_bytes=int(r["total_bytes"]),
                file_paths=json.loads(r["file_paths_json"] or "[]"),
                thumbnail=r["thumbnail"],
                created_at=float(r["created_at"]),
            )
            for r in rows
        ]

    def delete_history(self, entry_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM download_history WHERE id = ?", (entry_id,))

    def clear_history(self, user_email: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM download_history WHERE user_email = ?", (user_email,))

    def save_local_release(self, rel: ReleaseInfo) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO local_releases (version, notes, download_url, filename, published_at, mandatory)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    rel.version,
                    rel.notes,
                    rel.download_url,
                    rel.filename,
                    rel.published_at,
                    1 if rel.mandatory else 0,
                ),
            )

    def list_local_releases(self) -> list[ReleaseInfo]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM local_releases ORDER BY published_at DESC"
            ).fetchall()
        return [
            ReleaseInfo(
                version=r["version"],
                notes=r["notes"],
                download_url=r["download_url"],
                filename=r["filename"],
                published_at=float(r["published_at"]),
                mandatory=bool(r["mandatory"]),
            )
            for r in rows
        ]

    # --- Local Support Chat Fallback ---

    def upsert_ticket(self, ticket: SupportTicket) -> SupportTicket:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO support_tickets
                (id, user_email, user_name, user_avatar, subject, category, status,
                 admin_joined, admin_name, admin_last_seen_at, user_last_seen_at,
                 last_message_preview, updated_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket.id,
                    ticket.user_email,
                    ticket.user_name,
                    ticket.user_avatar,
                    ticket.subject,
                    ticket.category,
                    ticket.status,
                    1 if ticket.admin_joined else 0,
                    ticket.admin_name,
                    ticket.admin_last_seen_at,
                    ticket.user_last_seen_at,
                    ticket.last_message_preview,
                    ticket.updated_at,
                    ticket.created_at,
                ),
            )
        return ticket

    def get_ticket(self, ticket_id: str) -> Optional[SupportTicket]:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)).fetchone()
            if not r:
                return None
            return SupportTicket(
                id=r["id"],
                user_email=r["user_email"],
                user_name=r["user_name"],
                user_avatar=r["user_avatar"],
                subject=r["subject"],
                category=r["category"],
                status=r["status"],
                admin_joined=bool(r["admin_joined"]),
                admin_name=r["admin_name"],
                admin_last_seen_at=r["admin_last_seen_at"],
                user_last_seen_at=r["user_last_seen_at"],
                last_message_preview=r["last_message_preview"] or "",
                updated_at=float(r["updated_at"]),
                created_at=float(r["created_at"]),
            )

    def list_tickets(self, user_email: Optional[str] = None, for_role: str = "user") -> list[SupportTicket]:
        with self._conn() as conn:
            if user_email:
                rows = conn.execute(
                    "SELECT * FROM support_tickets WHERE user_email = ? AND category NOT IN ('ban', 'moderator') AND status NOT IN ('banned', 'moderator') ORDER BY updated_at DESC",
                    (user_email,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM support_tickets WHERE category NOT IN ('ban', 'moderator') AND status NOT IN ('banned', 'moderator') ORDER BY updated_at DESC"
                ).fetchall()

            result: list[SupportTicket] = []
            for r in rows:
                unread_sql = (
                    "SELECT COUNT(*) FROM support_messages WHERE ticket_id = ? AND sender_role = 'admin' AND seen_by_user = 0"
                    if for_role == "user"
                    else "SELECT COUNT(*) FROM support_messages WHERE ticket_id = ? AND sender_role = 'user' AND seen_by_admin = 0"
                )
                unread = conn.execute(unread_sql, (r["id"],)).fetchone()[0]
                result.append(
                    SupportTicket(
                        id=r["id"],
                        user_email=r["user_email"],
                        user_name=r["user_name"],
                        user_avatar=r["user_avatar"],
                        subject=r["subject"],
                        category=r["category"],
                        status=r["status"],
                        admin_joined=bool(r["admin_joined"]),
                        admin_name=r["admin_name"],
                        admin_last_seen_at=r["admin_last_seen_at"],
                        user_last_seen_at=r["user_last_seen_at"],
                        last_message_preview=r["last_message_preview"] or "",
                        unread_count=int(unread),
                        updated_at=float(r["updated_at"]),
                        created_at=float(r["created_at"]),
                    )
                )
            return result

    def add_message(self, msg: SupportMessage) -> SupportMessage:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO support_messages
                (id, ticket_id, sender_role, sender_name, sender_email, body, seen_by_admin, seen_by_user, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg.id,
                    msg.ticket_id,
                    msg.sender_role,
                    msg.sender_name,
                    msg.sender_email,
                    msg.body,
                    1 if msg.seen_by_admin else 0,
                    1 if msg.seen_by_user else 0,
                    msg.created_at,
                ),
            )
            conn.execute(
                "UPDATE support_tickets SET last_message_preview = ?, updated_at = ? WHERE id = ?",
                (msg.body[:120], msg.created_at, msg.ticket_id),
            )
        return msg

    def list_messages(self, ticket_id: str) -> list[SupportMessage]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM support_messages WHERE ticket_id = ? ORDER BY created_at ASC",
                (ticket_id,),
            ).fetchall()
        return [
            SupportMessage(
                id=r["id"],
                ticket_id=r["ticket_id"],
                sender_role=r["sender_role"],
                sender_name=r["sender_name"],
                sender_email=r["sender_email"],
                body=r["body"],
                seen_by_admin=bool(r["seen_by_admin"]),
                seen_by_user=bool(r["seen_by_user"]),
                created_at=float(r["created_at"]),
            )
            for r in rows
        ]

    def purge_old_closed_tickets(self, max_age_seconds: float = 30 * 86400) -> int:
        cutoff = time.time() - max_age_seconds
        with self._conn() as conn:
            old_ids = [
                r["id"]
                for r in conn.execute(
                    "SELECT id FROM support_tickets WHERE status IN ('resolved', 'archived') AND updated_at < ?",
                    (cutoff,),
                ).fetchall()
            ]
            for tid in old_ids:
                conn.execute("DELETE FROM support_messages WHERE ticket_id = ?", (tid,))
                conn.execute("DELETE FROM support_tickets WHERE id = ?", (tid,))
        return len(old_ids)

    def mark_ticket_seen(self, ticket_id: str, viewer_role: str, viewer_name: str) -> None:
        now = time.time()
        with self._conn() as conn:
            if viewer_role == "admin":
                conn.execute(
                    "UPDATE support_messages SET seen_by_admin = 1 WHERE ticket_id = ? AND sender_role = 'user'",
                    (ticket_id,),
                )
                conn.execute(
                    "UPDATE support_tickets SET admin_joined = 1, admin_name = COALESCE(NULLIF(TRIM(admin_name), ''), ?), admin_last_seen_at = ?, status = CASE WHEN status = 'waiting' THEN 'active' ELSE status END WHERE id = ?",
                    ("Support Team", now, ticket_id),
                )
            else:
                conn.execute(
                    "UPDATE support_messages SET seen_by_user = 1 WHERE ticket_id = ? AND sender_role = 'admin'",
                    (ticket_id,),
                )
                conn.execute(
                    "UPDATE support_tickets SET user_last_seen_at = ? WHERE id = ?",
                    (now, ticket_id),
                )

    def ban_user(self, email: str, reason: str = "") -> None:
        clean = email.strip().lower()
        if not clean:
            return
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO banned_users (email, reason, banned_at) VALUES (?, ?, ?) "
                "ON CONFLICT(email) DO UPDATE SET reason = excluded.reason, banned_at = excluded.banned_at",
                (clean, reason.strip(), time.time()),
            )

    def unban_user(self, email: str) -> None:
        clean = email.strip().lower()
        with self._conn() as conn:
            conn.execute("DELETE FROM banned_users WHERE email = ?", (clean,))

    def list_banned(self) -> dict[str, str]:
        with self._conn() as conn:
            rows = conn.execute("SELECT email, reason FROM banned_users").fetchall()
        return {str(r["email"]).lower(): str(r["reason"] or "") for r in rows}

    def is_banned(self, email: str) -> tuple[bool, str]:
        clean = email.strip().lower()
        if not clean:
            return False, ""
        with self._conn() as conn:
            r = conn.execute("SELECT reason FROM banned_users WHERE email = ?", (clean,)).fetchone()
        if not r:
            return False, ""
        return True, str(r["reason"] or "")

    def add_moderator(self, email: str, added_by: str) -> None:
        clean = email.strip().lower()
        if not clean:
            return
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO moderators (email, added_by, added_at) VALUES (?, ?, ?) "
                "ON CONFLICT(email) DO UPDATE SET added_by = excluded.added_by, added_at = excluded.added_at",
                (clean, added_by.strip().lower(), time.time()),
            )

    def remove_moderator(self, email: str) -> None:
        clean = email.strip().lower()
        with self._conn() as conn:
            conn.execute("DELETE FROM moderators WHERE email = ?", (clean,))

    def list_moderators(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT email, added_by, added_at FROM moderators ORDER BY added_at DESC").fetchall()
        return [{"email": str(r["email"]).lower(), "added_by": str(r["added_by"] or ""), "added_at": float(r["added_at"] or 0)} for r in rows]

    def is_moderator(self, email: str) -> bool:
        clean = email.strip().lower()
        if not clean:
            return False
        with self._conn() as conn:
            r = conn.execute("SELECT 1 FROM moderators WHERE email = ?", (clean,)).fetchone()
        return r is not None


local_db = LocalDatabase()
