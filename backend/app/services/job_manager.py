from __future__ import annotations

import asyncio
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..config import DOWNLOADS_DIR, JOB_TTL_SECONDS, MAX_CONCURRENT_JOBS
from ..engines.base import detect_platform
from ..models import DownloadRequest, HistoryEntry, JobStatusResponse, OutputArtifact
from .cloud_service import cloud_service
from .media_processor import process_download_job
from .storage_db import local_db


@dataclass
class JobRecord:
    job_id: str
    request: DownloadRequest
    owner_email: str = "guest@local"
    status: str = "queued"
    progress: float = 0.0
    stage_label: str = "Queued"
    engine_used: Optional[str] = None
    title: str = "Preparing download..."
    platform: str = "universal"
    artifacts: list[OutputArtifact] = field(default_factory=list)
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None
    job_dir: Path = field(default_factory=Path)

    def to_response(self) -> JobStatusResponse:
        return JobStatusResponse(
            job_id=self.job_id,
            status=self.status,  # type: ignore[arg-type]
            progress=round(self.progress, 1),
            stage_label=self.stage_label,
            engine_used=self.engine_used,
            title=self.title,
            platform=self.platform,
            artifacts=self.artifacts,
            error=self.error,
            created_at=self.created_at,
        )


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT_JOBS)

    def create_job(self, req: DownloadRequest, owner_email: str = "guest@local") -> JobRecord:
        job_id = uuid.uuid4().hex[:12]
        job_dir = DOWNLOADS_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        # On the website, files are served from job_dir to browser HTTP downloads
        req.save_dir = None
        record = JobRecord(
            job_id=job_id,
            request=req,
            owner_email=owner_email.strip().lower() or "guest@local",
            platform=detect_platform(req.url, req.platform),
            job_dir=job_dir,
        )
        self._jobs[job_id] = record
        asyncio.create_task(self._execute(record))
        return record

    async def _execute(self, record: JobRecord) -> None:
        async with self._semaphore:
            record.status = "downloading"
            record.stage_label = "Starting extraction pipeline"

            def _update(pct: float, label: str, engine: Optional[str]) -> None:
                record.progress = pct
                record.stage_label = label
                if engine:
                    record.engine_used = engine
                if pct >= 75.0 and record.status == "downloading":
                    record.status = "processing"

            try:
                title, engine_used, artifacts = await process_download_job(
                    job_id=record.job_id,
                    req=record.request,
                    job_dir=record.job_dir,
                    update_cb=_update,
                )
                record.title = title
                record.engine_used = engine_used
                record.artifacts = artifacts
                record.progress = 100.0
                record.status = "completed"
                record.stage_label = "Saved to Downloads"
                record.completed_at = time.time()

                # Persist in user's history + sync telemetry to cloud
                user_email = record.owner_email or "guest@local"
                total_bytes = sum(a.size_bytes for a in artifacts if a.kind != "archive") or (
                    artifacts[0].size_bytes if artifacts else 0
                )
                entry = HistoryEntry(
                    id=record.job_id,
                    user_email=user_email,
                    url=record.request.url,
                    title=title,
                    platform=record.platform,
                    quality_id=record.request.quality_id,
                    save_data=record.request.save_data,
                    total_bytes=total_bytes,
                    file_paths=[a.download_url for a in artifacts],
                    created_at=record.completed_at,
                )
                local_db.add_history(entry)
                await cloud_service.sync_download_event(entry)
            except Exception as exc:
                record.status = "failed"
                record.error = str(exc)
                record.stage_label = "Failed"
                record.completed_at = time.time()

    def get_job(self, job_id: str, owner_email: Optional[str] = None) -> Optional[JobRecord]:
        rec = self._jobs.get(job_id)
        if not rec:
            return None
        if owner_email and rec.owner_email.lower() != owner_email.strip().lower():
            return None
        return rec

    def list_jobs(self, owner_email: Optional[str] = None) -> list[JobStatusResponse]:
        ordered = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
        if owner_email:
            clean = owner_email.strip().lower()
            ordered = [j for j in ordered if j.owner_email.lower() == clean]
        return [j.to_response() for j in ordered]

    def active_count(self) -> int:
        return sum(1 for j in self._jobs.values() if j.status in ("queued", "extracting", "downloading", "processing"))

    def total_count(self) -> int:
        return len(self._jobs)

    def delete_job(self, job_id: str, owner_email: Optional[str] = None) -> bool:
        if owner_email:
            rec = self._jobs.get(job_id)
            if not rec or rec.owner_email.lower() != owner_email.strip().lower():
                return False
        rec = self._jobs.pop(job_id, None)
        if not rec:
            return False
        shutil.rmtree(rec.job_dir, ignore_errors=True)
        return True

    def clear_finished(self, owner_email: Optional[str] = None) -> int:
        to_remove = [
            jid
            for jid, j in self._jobs.items()
            if j.status in ("completed", "failed")
            and (not owner_email or j.owner_email.lower() == owner_email.strip().lower())
        ]
        for jid in to_remove:
            self.delete_job(jid)
        return len(to_remove)

    def cleanup_expired(self) -> int:
        now = time.time()
        expired = [
            jid
            for jid, j in self._jobs.items()
            if j.status in ("completed", "failed") and (now - (j.completed_at or j.created_at)) > JOB_TTL_SECONDS
        ]
        for jid in expired:
            self.delete_job(jid)
        return len(expired)


job_manager = JobManager()
