import { FFmpeg } from "@ffmpeg/ffmpeg";
import { toBlobURL } from "@ffmpeg/util";
import { apiClient } from "../api/client";
import type {
  AudioFormat,
  DownloadRequest,
  OutputArtifact,
  VideoInspectResponse,
} from "../types";

export interface InvidiousStreamItem {
  itag?: string | number;
  url?: string;
  type?: string;
  qualityLabel?: string;
  size?: string;
  bitrate?: string | number;
  clen?: string | number;
  fps?: number;
  container?: string;
}

export interface InvidiousPayload {
  title?: string;
  author?: string;
  lengthSeconds?: number;
  formatStreams?: InvidiousStreamItem[];
  adaptiveFormats?: InvidiousStreamItem[];
  videoThumbnails?: Array<{ quality?: string; url?: string }>;
  captions?: Array<{ label?: string; language_code?: string; url?: string }>;
}

interface CachedRelay {
  host: string;
  vid: string;
  payload: InvidiousPayload;
  fetchedAt: number;
}

const RELAY_HOSTS = [
  "https://yt.chocolatemoo53.com",
  "https://inv.nadeko.net",
  "https://invidious.nerdvpn.de",
];

const relayCache = new Map<string, CachedRelay>();
let ffmpegInstance: FFmpeg | null = null;
let ffmpegLoading: Promise<FFmpeg> | null = null;

export function extractYouTubeId(url: string): string | null {
  const m = url.match(
    /(?:v=|youtu\.be\/|shorts\/|embed\/)([A-Za-z0-9_-]{11})/
  );
  return m ? m[1] : null;
}

function safeFilename(name: string, maxLen = 72): string {
  const cleaned = name
    .replace(/[\\/:*?"<>|#%&+[\]{}\r\n\t]+/g, "_")
    .replace(/^[ ._]+|[ ._]+$/g, "");
  return (cleaned || "video").slice(0, maxLen);
}

async function getFFmpeg(): Promise<FFmpeg> {
  if (ffmpegInstance && ffmpegInstance.loaded) return ffmpegInstance;
  if (ffmpegLoading) return ffmpegLoading;

  ffmpegLoading = (async () => {
    const ff = new FFmpeg();
    const base =
      "https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.6/dist/esm";
    const coreURL = await toBlobURL(
      `${base}/ffmpeg-core.js`,
      "text/javascript"
    );
    const wasmURL = await toBlobURL(
      `${base}/ffmpeg-core.wasm`,
      "application/wasm"
    );
    await ff.load({ coreURL, wasmURL });
    ffmpegInstance = ff;
    return ff;
  })();

  try {
    return await ffmpegLoading;
  } catch (err) {
    ffmpegLoading = null;
    throw err;
  }
}

export async function fetchInvidiousInfo(
  url: string
): Promise<CachedRelay | null> {
  const vid = extractYouTubeId(url);
  if (!vid) return null;

  const cached = relayCache.get(vid);
  if (cached && Date.now() - cached.fetchedAt < 5 * 60_000) {
    return cached;
  }

  for (const host of RELAY_HOSTS) {
    try {
      const resp = await fetch(`${host}/api/v1/videos/${vid}`, {
        signal: AbortSignal.timeout(5500),
      });
      if (!resp.ok) continue;
      const payload = (await resp.json()) as InvidiousPayload;
      const hasFormats =
        (Array.isArray(payload.adaptiveFormats) &&
          payload.adaptiveFormats.length > 0) ||
        (Array.isArray(payload.formatStreams) &&
          payload.formatStreams.length > 0);
      if (!hasFormats) continue;

      const entry: CachedRelay = {
        host,
        vid,
        payload,
        fetchedAt: Date.now(),
      };
      relayCache.set(vid, entry);
      return entry;
    } catch {
      // try next relay
    }
  }
  return null;
}

export async function browserInvidiousInspect(
  url: string
): Promise<VideoInspectResponse | null> {
  const relay = await fetchInvidiousInfo(url);
  if (!relay) return null;
  try {
    return await apiClient.inspectInvidiousPayload({
      url,
      vid: relay.vid,
      host: relay.host,
      payload: relay.payload as unknown as Record<string, unknown>,
    });
  } catch {
    return null;
  }
}

function parseHeight(item: InvidiousStreamItem): number {
  if (item.size && item.size.includes("x")) {
    const h = Number(item.size.split("x")[1]);
    if (Number.isFinite(h) && h > 0) return h;
  }
  const m = String(item.qualityLabel || "").match(/(\d{3,4})p/i);
  return m ? Number(m[1]) : 0;
}

function pickRelayStreams(
  payload: InvidiousPayload,
  qualityId: string,
  saveData: boolean
): {
  video: InvidiousStreamItem | null;
  audio: InvidiousStreamItem | null;
  isMuxed: boolean;
} {
  const af = payload.adaptiveFormats || [];
  const fs = payload.formatStreams || [];

  const audios = af
    .filter((f) => String(f.type || "").startsWith("audio/"))
    .sort((a, b) => {
      const aM4a = String(a.type || "").includes("mp4") ? 1 : 0;
      const bM4a = String(b.type || "").includes("mp4") ? 1 : 0;
      if (bM4a !== aM4a) return bM4a - aM4a;
      return Number(b.bitrate || 0) - Number(a.bitrate || 0);
    });
  const bestAudio = audios[0] || null;

  if (qualityId === "audio") {
    return { video: null, audio: bestAudio || fs[0] || null, isMuxed: false };
  }

  const heightMap: Record<string, number> = {
    "480p": 480,
    "720p": 720,
    "1080p": 1080,
    "1440p": 1440,
    "2160p": 2160,
  };
  const targetH = heightMap[qualityId] || 1080;

  const videos = af.filter((f) => String(f.type || "").startsWith("video/"));
  const under = videos.filter((v) => {
    const h = parseHeight(v);
    return h > 0 && h <= targetH;
  });
  const pool = under.length > 0 ? under : videos;

  if (pool.length > 0) {
    const maxH = Math.max(...pool.map(parseHeight));
    const tier = pool.filter((v) => parseHeight(v) === maxH);
    tier.sort((a, b) => {
      const ta = String(a.type || "").toLowerCase();
      const tb = String(b.type || "").toLowerCase();
      const score = (t: string) => {
        if (saveData) return t.includes("av01") || t.includes("vp9") ? 2 : 1;
        return t.includes("avc1") || t.includes("video/mp4") ? 2 : 1;
      };
      if (score(tb) !== score(ta)) return score(tb) - score(ta);
      return Number(b.bitrate || 0) - Number(a.bitrate || 0);
    });
    return { video: tier[0], audio: bestAudio, isMuxed: false };
  }

  if (fs.length > 0) {
    return { video: fs[fs.length - 1], audio: null, isMuxed: true };
  }
  return { video: null, audio: null, isMuxed: false };
}

function buildStreamCandidates(
  relay: CachedRelay,
  item: InvidiousStreamItem
): string[] {
  const itag = encodeURIComponent(String(item.itag || ""));
  const candidates: string[] = [];
  if (relay.host.includes("chocolatemoo53.com")) {
    for (const n of [4, 5, 3, 2, 1, 6]) {
      candidates.push(
        `https://yt-comp${n}.chocolatemoo53.com/companion/latest_version?id=${relay.vid}&itag=${itag}&local=true`
      );
    }
  }
  candidates.push(
    `${relay.host}/latest_version?id=${relay.vid}&itag=${itag}&local=true`
  );
  return candidates;
}

async function fetchStreamBytes(
  urls: string | string[],
  onProgress?: (loaded: number, total: number) => void
): Promise<Uint8Array> {
  const list = Array.isArray(urls) ? urls : [urls];
  let lastErr: Error = new Error("All stream mirrors failed");

  for (const url of list) {
    try {
      const resp = await fetch(url);
      if (!resp.ok) {
        lastErr = new Error(`Stream fetch failed (${resp.status})`);
        continue;
      }
      const ctype = (resp.headers.get("content-type") || "").toLowerCase();
      if (ctype.startsWith("text/") || ctype.includes("json")) {
        lastErr = new Error(`Unexpected content-type: ${ctype}`);
        continue;
      }
      const total = Number(resp.headers.get("content-length") || 0);
      if (!resp.body) {
        const buf = new Uint8Array(await resp.arrayBuffer());
        onProgress?.(buf.byteLength, buf.byteLength);
        return buf;
      }

      const reader = resp.body.getReader();
      const chunks: Uint8Array[] = [];
      let loaded = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        if (value) {
          chunks.push(value);
          loaded += value.byteLength;
          onProgress?.(loaded, total);
        }
      }
      const out = new Uint8Array(loaded);
      let offset = 0;
      for (const c of chunks) {
        out.set(c, offset);
        offset += c.byteLength;
      }
      return out;
    } catch (err) {
      lastErr = err instanceof Error ? err : new Error("Stream fetch failed");
    }
  }
  throw lastErr;
}

function triggerSaveBlob(blob: Blob, filename: string): string {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  return url;
}

export async function downloadViaBrowserRelay(
  req: DownloadRequest,
  onProgress: (pct: number, stage: string) => void
): Promise<{ title: string; artifacts: OutputArtifact[] }> {
  onProgress(6, "Resolving fast relay stream...");
  const relay = await fetchInvidiousInfo(req.url);
  if (!relay) {
    throw new Error(
      "Could not resolve YouTube relay stream from your connection."
    );
  }

  const title = relay.payload.title || "YouTube Video";
  const baseName = safeFilename(title);
  const artifacts: OutputArtifact[] = [];

  if (req.thumbnail_only) {
    onProgress(15, "Downloading thumbnail...");
    const thumbUrl = `https://i.ytimg.com/vi/${relay.vid}/hqdefault.jpg`;
    try {
      const r = await fetch(thumbUrl);
      if (r.ok) {
        const blob = await r.blob();
        const fname = `${baseName}_thumbnail.jpg`;
        const bUrl = triggerSaveBlob(blob, fname);
        artifacts.push({
          filename: fname,
          size_bytes: blob.size,
          kind: "thumbnail",
          download_url: bUrl,
        });
      }
    } catch {
      // thumbnail optional
    }
  }

  if (req.quality_id === "none") {
    onProgress(100, "Completed");
    return { title, artifacts };
  }

  const { video, audio, isMuxed } = pickRelayStreams(
    relay.payload,
    req.quality_id,
    req.save_data
  );

  const isAudioOnly = req.quality_id === "audio";
  if (isAudioOnly && !audio) {
    throw new Error("Audio stream unavailable from relay.");
  }
  if (!isAudioOnly && !video) {
    throw new Error("Selected video quality unavailable from relay.");
  }

  const streamCandidatesFor = (item: InvidiousStreamItem) =>
    buildStreamCandidates(relay, item);

  const hasPieces = Array.isArray(req.pieces) && req.pieces.length > 0;

  // Fast-path direct M4A download without needing ffmpeg.wasm
  if (isAudioOnly && audio && req.audio_format === "m4a" && !hasPieces) {
    onProgress(22, "Downloading M4A audio stream...");
    const bytes = await fetchStreamBytes(streamCandidatesFor(audio), (got, tot) => {
      if (tot > 0) onProgress(22 + (got / tot) * 72, "Downloading M4A...");
    });
    const fname = `${baseName}.m4a`;
    const blob = new Blob([bytes.buffer as ArrayBuffer], { type: "audio/mp4" });
    const bUrl = triggerSaveBlob(blob, fname);
    artifacts.push({
      filename: fname,
      size_bytes: blob.size,
      kind: "audio",
      download_url: bUrl,
    });
  } else if (isMuxed && video && !hasPieces) {
    onProgress(22, "Downloading MP4 video...");
    const bytes = await fetchStreamBytes(streamCandidatesFor(video), (got, tot) => {
      if (tot > 0) onProgress(22 + (got / tot) * 74, "Downloading video...");
    });
    const fname = `${baseName}_${req.quality_id}.mp4`;
    const blob = new Blob([bytes.buffer as ArrayBuffer], { type: "video/mp4" });
    const bUrl = triggerSaveBlob(blob, fname);
    artifacts.push({
      filename: fname,
      size_bytes: blob.size,
      kind: "video",
      download_url: bUrl,
    });
  } else {
    // Download video + audio streams concurrently, then mux/convert/clip via ffmpeg.wasm
    let vProgress = 0;
    let aProgress = 0;
    const emitCombined = () => {
      const pct = isAudioOnly
        ? 15 + aProgress * 55
        : 15 + (vProgress * 0.75 + aProgress * 0.25) * 55;
      onProgress(pct, "Downloading high-speed media streams...");
    };

    const [vBytes, aBytes] = await Promise.all([
      !isAudioOnly && video
        ? fetchStreamBytes(streamCandidatesFor(video), (g, t) => {
            if (t > 0) vProgress = Math.min(1, g / t);
            emitCombined();
          })
        : Promise.resolve(null),
      audio
        ? fetchStreamBytes(streamCandidatesFor(audio), (g, t) => {
            if (t > 0) aProgress = Math.min(1, g / t);
            emitCombined();
          })
        : Promise.resolve(null),
    ]);

    onProgress(74, "Preparing browser media muxer...");
    const ff = await getFFmpeg();

    const vInput = vBytes
      ? `in_v.${String(video?.type || "").includes("webm") ? "webm" : "mp4"}`
      : null;
    const aInput = aBytes
      ? `in_a.${String(audio?.type || "").includes("webm") ? "webm" : "m4a"}`
      : null;

    if (vInput && vBytes) await ff.writeFile(vInput, vBytes);
    if (aInput && aBytes) await ff.writeFile(aInput, aBytes);

    const runAudioEncodeArgs = (
      fmt: AudioFormat,
      outName: string,
      ss?: number,
      dur?: number
    ): string[] => {
      const args: string[] = [];
      if (ss !== undefined) args.push("-ss", ss.toFixed(3));
      args.push("-i", aInput!);
      if (dur !== undefined) args.push("-t", dur.toFixed(3));
      if (fmt === "mp3") {
        args.push("-vn", "-c:a", "libmp3lame", "-b:a", "320k", outName);
      } else if (fmt === "wav") {
        args.push("-vn", "-c:a", "pcm_s16le", "-ar", "44100", outName);
      } else {
        args.push("-vn", "-c:a", "copy", outName);
      }
      return args;
    };

    try {
      if (hasPieces) {
        const totalPieces = req.pieces.length;
        for (let idx = 0; idx < totalPieces; idx++) {
          const piece = req.pieces[idx];
          onProgress(
            78 + (idx / totalPieces) * 18,
            `Cutting piece ${idx + 1} of ${totalPieces}...`
          );
          const pLabel = safeFilename(piece.label || `part_${idx + 1}`, 24);
          const st = Math.max(0, piece.start_time || 0);
          const dur =
            piece.end_time && piece.end_time > st
              ? piece.end_time - st
              : undefined;

          if (isAudioOnly && aInput) {
            const outName = `${baseName}_${String(idx + 1).padStart(2, "0")}_${pLabel}.${req.audio_format}`;
            await ff.exec(
              runAudioEncodeArgs(req.audio_format, outName, st, dur)
            );
            const data = (await ff.readFile(outName)) as Uint8Array;
            await ff.deleteFile(outName);
            const blob = new Blob([data.buffer as ArrayBuffer], {
              type: "audio/mpeg",
            });
            const bUrl = triggerSaveBlob(blob, outName);
            artifacts.push({
              filename: outName,
              size_bytes: blob.size,
              kind: "audio",
              download_url: bUrl,
            });
          } else if (vInput) {
            const outName = `${baseName}_${String(idx + 1).padStart(2, "0")}_${pLabel}.mp4`;
            const args: string[] = ["-ss", st.toFixed(3), "-i", vInput];
            if (aInput) args.push("-ss", st.toFixed(3), "-i", aInput);
            if (dur !== undefined) args.push("-t", dur.toFixed(3));
            const code = await ff.exec([
              ...args,
              "-c",
              "copy",
              "-movflags",
              "+faststart",
              outName,
            ]);
            if (code !== 0) {
              await ff.exec([
                ...args,
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-c:a",
                "aac",
                outName,
              ]);
            }
            const data = (await ff.readFile(outName)) as Uint8Array;
            await ff.deleteFile(outName);
            const blob = new Blob([data.buffer as ArrayBuffer], {
              type: "video/mp4",
            });
            const bUrl = triggerSaveBlob(blob, outName);
            artifacts.push({
              filename: outName,
              size_bytes: blob.size,
              kind: "video",
              download_url: bUrl,
            });
          }
        }
      } else if (isAudioOnly && aInput) {
        onProgress(82, `Converting to ${req.audio_format.toUpperCase()}...`);
        const outName = `${baseName}.${req.audio_format}`;
        await ff.exec(runAudioEncodeArgs(req.audio_format, outName));
        const data = (await ff.readFile(outName)) as Uint8Array;
        await ff.deleteFile(outName);
        const blob = new Blob([data.buffer as ArrayBuffer], {
          type: req.audio_format === "mp3" ? "audio/mpeg" : "audio/wav",
        });
        const bUrl = triggerSaveBlob(blob, outName);
        artifacts.push({
          filename: outName,
          size_bytes: blob.size,
          kind: "audio",
          download_url: bUrl,
        });
      } else if (vInput) {
        onProgress(84, "Muxing high-quality MP4...");
        const outName = `${baseName}_${req.quality_id}.mp4`;
        const muxArgs = aInput
          ? [
              "-i",
              vInput,
              "-i",
              aInput,
              "-c",
              "copy",
              "-movflags",
              "+faststart",
              outName,
            ]
          : ["-i", vInput, "-c", "copy", "-movflags", "+faststart", outName];
        const code = await ff.exec(muxArgs);
        if (code !== 0 && aInput) {
          await ff.exec([
            "-i",
            vInput,
            "-i",
            aInput,
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            outName,
          ]);
        }
        const data = (await ff.readFile(outName)) as Uint8Array;
        await ff.deleteFile(outName);
        const blob = new Blob([data.buffer as ArrayBuffer], {
          type: "video/mp4",
        });
        const bUrl = triggerSaveBlob(blob, outName);
        artifacts.push({
          filename: outName,
          size_bytes: blob.size,
          kind: "video",
          download_url: bUrl,
        });
      }
    } finally {
      if (vInput) await ff.deleteFile(vInput).catch(() => {});
      if (aInput) await ff.deleteFile(aInput).catch(() => {});
    }
  }

  onProgress(97, "Syncing history...");
  const totalBytes = artifacts.reduce((sum, a) => sum + a.size_bytes, 0);
  await apiClient
    .recordHistory({
      url: req.url,
      title,
      platform: "youtube",
      quality_id: req.quality_id,
      save_data: req.save_data,
      total_bytes: totalBytes,
    })
    .catch(() => {});

  onProgress(100, "Saved to Downloads");
  return { title, artifacts };
}
