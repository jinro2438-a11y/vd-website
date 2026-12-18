export function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "—";
  const units = ["B", "KB", "MB", "GB"];
  let idx = 0;
  let value = bytes;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `~${value >= 100 || idx === 0 ? Math.round(value) : value.toFixed(1)} ${units[idx]}`;
}

export function formatTime(seconds: number, includeMillis = false): string {
  const safe = Math.max(0, seconds);
  const hrs = Math.floor(safe / 3600);
  const mins = Math.floor((safe % 3600) / 60);
  const secs = Math.floor(safe % 60);
  const ms = Math.round((safe - Math.floor(safe)) * 1000);

  const base =
    hrs > 0
      ? `${hrs}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`
      : `${mins}:${String(secs).padStart(2, "0")}`;

  if (includeMillis && ms > 0) {
    return `${base}.${String(ms).padStart(3, "0")}`;
  }
  return base;
}

export function parseTimeString(input: string): number | null {
  const clean = input.trim();
  if (!clean) return null;
  if (/^\d+(\.\d+)?$/.test(clean)) {
    return parseFloat(clean);
  }
  const parts = clean.split(":");
  if (parts.length < 2 || parts.length > 3) return null;
  const nums = parts.map((p) => Number(p));
  if (nums.some((n) => Number.isNaN(n) || n < 0)) return null;
  if (parts.length === 2) {
    return nums[0] * 60 + nums[1];
  }
  return nums[0] * 3600 + nums[1] * 60 + nums[2];
}

/**
 * Parses pasted timestamp blocks such as:
 * "0:00 Intro, 3:15 Part two" or newline-separated "0:00 Intro\n3:15 Part two"
 */
export function parseBatchTimestampList(
  raw: string,
  videoDuration: number
): Array<{ start_time: number; end_time: number | null; label: string }> {
  const entries: Array<{ start: number; label: string }> = [];
  const tokens = raw.split(/[\n,]+/).map((t) => t.trim()).filter(Boolean);

  for (const token of tokens) {
    const match = token.match(/^(\d{1,2}:\d{2}(?::\d{2})?(?:\.\d{1,3})?)\s*(.*)$/);
    if (!match) continue;
    const sec = parseTimeString(match[1]);
    if (sec === null) continue;
    entries.push({
      start: sec,
      label: match[2].trim() || `Part ${entries.length + 1}`,
    });
  }

  entries.sort((a, b) => a.start - b.start);

  return entries.map((entry, idx) => {
    const nextStart =
      idx + 1 < entries.length
        ? entries[idx + 1].start
        : videoDuration > entry.start
        ? videoDuration
        : null;
    return {
      start_time: entry.start,
      end_time: nextStart,
      label: entry.label,
    };
  });
}
