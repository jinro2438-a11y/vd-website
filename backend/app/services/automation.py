from __future__ import annotations

import asyncio
import time
from typing import Optional

from ..config import CLEANUP_INTERVAL_SECONDS, SESSIONS_DIR
from .cloud_service import cloud_service
from .job_manager import job_manager


class BackgroundAutomation:
    def __init__(self) -> None:
        self._task: Optional[asyncio.Task[None]] = None
        self.last_cleanup_at: Optional[float] = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            try:
                job_manager.cleanup_expired()
                self._cleanup_stale_session_files()
                await cloud_service.purge_expired_closed_tickets(days=30)
                self.last_cleanup_at = time.time()
            except Exception:
                pass
            await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)

    def _cleanup_stale_session_files(self) -> None:
        now = time.time()
        if not SESSIONS_DIR.exists():
            return
        for f in SESSIONS_DIR.iterdir():
            if f.is_file() and (now - f.stat().st_mtime) > 600:
                f.unlink(missing_ok=True)


automation = BackgroundAutomation()
