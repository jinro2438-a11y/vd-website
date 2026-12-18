from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Literal, Optional
from urllib.parse import urlencode

import httpx

from ..config import OWNER_EMAIL, load_runtime_config
from ..models import UserProfile
from .cloud_service import cloud_service


SESSION_MAX_AGE_SECONDS = 30 * 86400


class GoogleWebAuthService:
    """Handles Google OAuth 2.0 & signed multi-user cookie sessions for the public Website."""

    def __init__(self) -> None:
        self._pending_states: dict[str, tuple[str, float]] = {}  # state -> (redirect_uri, created_at)

    def is_google_configured(self) -> bool:
        cfg = load_runtime_config()
        return bool(cfg["google_client_id"] and cfg["google_client_secret"])

    def is_owner_email(self, email: str) -> bool:
        return email.strip().lower() == OWNER_EMAIL

    async def resolve_role(self, email: str) -> tuple[Literal["user", "moderator", "admin"], bool]:
        clean = email.strip().lower()
        if clean == OWNER_EMAIL:
            return "admin", True
        cfg = load_runtime_config()
        extra_admins = {e.strip().lower() for e in cfg["admin_emails"].split(",") if e.strip()}
        if clean in extra_admins and clean != OWNER_EMAIL:
            return "moderator", False
        if await cloud_service.is_moderator(clean):
            return "moderator", False
        return "user", False

    def _signing_key(self) -> bytes:
        secret = load_runtime_config()["session_secret"]
        return hashlib.sha256(secret.encode("utf-8")).digest()

    def create_session_token(self, user: UserProfile) -> str:
        payload = {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "avatar_url": user.avatar_url,
            "signed_in_at": user.signed_in_at,
            "exp": time.time() + SESSION_MAX_AGE_SECONDS,
        }
        raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(self._signing_key(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{b64}.{sig}"

    def parse_session_token(self, token: Optional[str]) -> Optional[dict]:
        if not token or "." not in token:
            return None
        try:
            b64, sig = token.rsplit(".", 1)
            expected = hmac.new(self._signing_key(), b64.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected):
                return None
            padded = b64 + "=" * (-len(b64) % 4)
            data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            if float(data.get("exp") or 0) < time.time():
                return None
            if not data.get("email"):
                return None
            return data
        except Exception:
            return None

    async def user_from_cookie(self, token: Optional[str]) -> tuple[Optional[UserProfile], Optional[str]]:
        data = self.parse_session_token(token)
        if not data:
            return None, None
        email = str(data["email"]).strip().lower()
        role, is_owner = await self.resolve_role(email)
        if role == "user":
            banned, reason = await cloud_service.is_email_banned(email)
            if banned:
                notice = (
                    f"Access suspended: your account has been banned by the administrator ({reason})."
                    if reason
                    else "Access suspended: your account has been banned by the administrator."
                )
                return None, notice
        user = UserProfile(
            id=str(data.get("id") or email),
            email=email,
            name=str(data.get("name") or email.split("@")[0]),
            avatar_url=data.get("avatar_url"),
            role=role,
            is_owner=is_owner,
            signed_in_at=float(data.get("signed_in_at") or time.time()),
        )
        return user, None

    def build_auth_url(self, callback_base_url: str) -> str:
        cfg = load_runtime_config()
        client_id = cfg["google_client_id"]
        if not client_id:
            raise ValueError("Google Client ID is not configured yet.")

        # Prune old states
        now = time.time()
        self._pending_states = {
            s: (u, ts) for s, (u, ts) in self._pending_states.items() if now - ts < 900
        }

        state = secrets.token_urlsafe(24)
        redirect_uri = f"{callback_base_url.rstrip('/')}/api/auth/google/callback"
        self._pending_states[state] = (redirect_uri, now)

        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "select_account",
            "state": state,
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

    async def handle_callback(self, code: str, state: str) -> UserProfile:
        entry = self._pending_states.pop(state, None)
        if not entry:
            raise ValueError("Invalid or expired OAuth state parameter.")
        redirect_uri, _ = entry

        cfg = load_runtime_config()
        async with httpx.AsyncClient(timeout=20) as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": cfg["google_client_id"],
                    "client_secret": cfg["google_client_secret"],
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if token_resp.status_code != 200:
                raise ValueError(f"Google token exchange failed: {token_resp.text}")
            tokens = token_resp.json()
            access_token = tokens.get("access_token")
            if not access_token:
                raise ValueError("Google response missing access_token")

            profile_resp = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            profile_resp.raise_for_status()
            info = profile_resp.json()

        email = str(info.get("email") or "").strip().lower()
        if not email:
            raise ValueError("Google account did not return an email address.")

        role, is_owner = await self.resolve_role(email)
        if role == "user":
            banned, reason = await cloud_service.is_email_banned(email)
            if banned:
                suffix = f" ({reason})" if reason else ""
                raise PermissionError(
                    f"Access suspended: {email} has been banned by the administrator{suffix}."
                )

        user = UserProfile(
            id=str(info.get("sub") or email),
            email=email,
            name=str(info.get("name") or email.split("@")[0]),
            avatar_url=info.get("picture"),
            role=role,
            is_owner=is_owner,
            signed_in_at=time.time(),
        )
        await cloud_service.sync_customer_login(user)
        return user

    async def dev_sign_in(self, email: str, name: str) -> UserProfile:
        clean_email = email.strip().lower()
        if not clean_email or "@" not in clean_email:
            raise ValueError("Valid email address is required.")
        role, is_owner = await self.resolve_role(clean_email)
        if role == "user":
            banned, reason = await cloud_service.is_email_banned(clean_email)
            if banned:
                suffix = f" ({reason})" if reason else ""
                raise PermissionError(
                    f"Access suspended: {clean_email} has been banned by the administrator{suffix}."
                )
        user = UserProfile(
            id=clean_email,
            email=clean_email,
            name=name.strip() or clean_email.split("@")[0],
            avatar_url=None,
            role=role,
            is_owner=is_owner,
            signed_in_at=time.time(),
        )
        await cloud_service.sync_customer_login(user)
        return user


auth_service = GoogleWebAuthService()
