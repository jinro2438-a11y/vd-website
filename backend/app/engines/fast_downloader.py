from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any, Callable, Optional

import httpx


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


async def _probe_range_support(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
) -> tuple[int, bool]:
    """Return (content_length, supports_byte_ranges)."""
    try:
        head = await client.head(url, headers=headers)
        if head.status_code < 400:
            ctype = (head.headers.get("content-type") or "").lower()
            if ctype.startswith(("text/", "application/json", "application/xml")):
                raise ValueError(f"Expected media stream, got {ctype}")
            total = int(head.headers.get("content-length") or 0)
            accept_ranges = (head.headers.get("accept-ranges") or "").lower()
            if total > 0 and "bytes" in accept_ranges:
                return total, True
            if total > 0:
                return total, False
    except ValueError:
        raise
    except Exception:
        pass

    # Fallback probe using a 1-byte Range request (many CDNs skip HEAD Content-Length)
    try:
        probe_headers = {**headers, "Range": "bytes=0-0"}
        async with client.stream("GET", url, headers=probe_headers) as resp:
            ctype = (resp.headers.get("content-type") or "").lower()
            if ctype.startswith(("text/", "application/json", "application/xml")):
                raise ValueError(f"Expected media stream, got {ctype}")
            if resp.status_code == 206:
                cr = resp.headers.get("content-range") or ""
                if "/" in cr:
                    total_str = cr.rsplit("/", 1)[-1].strip()
                    if total_str.isdigit():
                        return int(total_str), True
            total = int(resp.headers.get("content-length") or 0)
            return total, False
    except ValueError:
        raise
    except Exception:
        return 0, False


async def fast_download_url(
    url: str,
    headers: dict[str, str],
    out_path: Path,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    label: str = "Downloading media stream",
    connections: int = 8,
) -> str:
    """
    High-speed multi-connection HTTP byte-range downloader (writes cleanly into a single output path).
    Falls back transparently to high-buffer single-stream transfer if Range is unsupported.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    merged_headers = {**DEFAULT_HEADERS, **headers}
    timeout = httpx.Timeout(connect=20.0, read=60.0, write=30.0, pool=20.0)
    limits = httpx.Limits(max_connections=max(12, connections + 4), max_keepalive_connections=connections + 2)

    async with httpx.AsyncClient(timeout=timeout, limits=limits, follow_redirects=True) as client:
        total_size, supports_ranges = await _probe_range_support(client, url, merged_headers)

        # Multi-connection parallel range mode for files >= 2 MB
        if supports_ranges and total_size >= 2 * 1024 * 1024:
            chunk_span = max(1024 * 1024, min(4 * 1024 * 1024, total_size // (connections * 2) or total_size))
            ranges: list[tuple[int, int]] = []
            offset = 0
            while offset < total_size:
                end = min(total_size - 1, offset + chunk_span - 1)
                ranges.append((offset, end))
                offset = end + 1

            # Pre-allocate single output file in internal temp job_dir (zero extra .part files visible to user)
            with open(out_path, "wb") as fp:
                fp.truncate(total_size)

            fd = os.open(str(out_path), os.O_RDWR | getattr(os, "O_BINARY", 0))
            queue: asyncio.Queue[tuple[int, int]] = asyncio.Queue()
            for r in ranges:
                queue.put_nowait(r)

            write_lock = asyncio.Lock()
            downloaded_bytes = 0
            last_reported_pct = -1.0

            async def _worker() -> None:
                nonlocal downloaded_bytes, last_reported_pct
                while True:
                    try:
                        start, end = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    try:
                        for attempt in range(3):
                            try:
                                pos = start
                                req_hdrs = {**merged_headers, "Range": f"bytes={start}-{end}"}
                                async with client.stream("GET", url, headers=req_hdrs) as resp:
                                    if resp.status_code not in (200, 206):
                                        resp.raise_for_status()
                                    async for chunk in resp.aiter_bytes(chunk_size=131072):
                                        if not chunk:
                                            continue
                                        if resp.status_code == 200 and pos == start and len(chunk) > (end - start + 1):
                                            chunk = chunk[: (end - start + 1)]
                                        async with write_lock:
                                            os.lseek(fd, pos, os.SEEK_SET)
                                            os.write(fd, chunk)
                                            pos += len(chunk)
                                            downloaded_bytes += len(chunk)
                                            if progress_cb and total_size > 0:
                                                pct = min(98.0, (downloaded_bytes / total_size) * 100.0)
                                                if pct - last_reported_pct >= 0.5:
                                                    last_reported_pct = pct
                                                    progress_cb(pct, label)
                                break
                            except Exception:
                                if attempt == 2:
                                    raise
                                await asyncio.sleep(0.5 * (attempt + 1))
                    finally:
                        queue.task_done()

            try:
                workers = [asyncio.create_task(_worker()) for _ in range(min(connections, len(ranges)))]
                await asyncio.gather(*workers)
                if out_path.exists() and out_path.stat().st_size >= total_size:
                    return str(out_path)
            except Exception:
                # Fall through cleanly to single-stream fallback below
                pass
            finally:
                try:
                    os.close(fd)
                except OSError:
                    pass

        # High-buffer single-stream fallback
        async with client.stream("GET", url, headers=merged_headers) as resp:
            resp.raise_for_status()
            ctype = (resp.headers.get("content-type") or "").lower()
            if ctype.startswith(("text/", "application/json", "application/xml")):
                raise ValueError(f"Expected media stream, got {ctype}")
            total = int(resp.headers.get("content-length") or 0)
            done = 0
            last_pct = -1.0
            with open(out_path, "wb") as fp:
                async for chunk in resp.aiter_bytes(chunk_size=262144):
                    fp.write(chunk)
                    done += len(chunk)
                    if progress_cb and total > 0:
                        pct = min(98.0, (done / total) * 100.0)
                        if pct - last_pct >= 0.5:
                            last_pct = pct
                            progress_cb(pct, label)
    return str(out_path)
