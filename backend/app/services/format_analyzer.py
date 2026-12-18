from __future__ import annotations

from typing import Any, Optional

from ..models import AudioOption, ChapterItem, QualityTier, SubtitleTrack

TARGET_TIERS = (
    ("480p", "480p", "SD", 480),
    ("720p", "720p", "HD", 720),
    ("1080p", "1080p", "Full HD", 1080),
    ("1440p", "2K", "1440p", 1440),
    ("2160p", "4K", "2160p", 2160),
)

LANGUAGE_NAMES = {
    "en": "English",
    "ar": "Arabic",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "pt": "Portuguese",
    "ru": "Russian",
    "it": "Italian",
    "tr": "Turkish",
    "hi": "Hindi",
}


def _estimate_size_bytes(fmt: dict[str, Any], duration: float) -> Optional[int]:
    if fmt.get("filesize"):
        return int(fmt["filesize"])
    if fmt.get("filesize_approx"):
        return int(fmt["filesize_approx"])
    tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
    if tbr and duration and duration > 0:
        return int((float(tbr) * 1000.0 / 8.0) * float(duration))
    return None


def _codec_family(vcodec: Optional[str]) -> str:
    low = (vcodec or "").lower()
    if "av01" in low or "av1" in low:
        return "AV1"
    if "vp9" in low or "vp09" in low:
        return "VP9"
    if "hev" in low or "h265" in low:
        return "HEVC"
    if "avc" in low or "h264" in low:
        return "H.264"
    return (vcodec or "MP4").split(".")[0].upper()


def _best_audio_stream(formats: list[dict[str, Any]], duration: float) -> tuple[Optional[dict[str, Any]], Optional[int]]:
    audios = [
        f
        for f in formats
        if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")
    ]
    if not audios:
        return None, None
    audios.sort(key=lambda f: float(f.get("abr") or f.get("tbr") or 0), reverse=True)
    best = audios[0]
    return best, _estimate_size_bytes(best, duration)


def analyze_qualities(raw_info: dict[str, Any]) -> tuple[list[QualityTier], list[AudioOption]]:
    formats = raw_info.get("formats") or []
    duration = float(raw_info.get("duration") or 0.0)

    video_formats = [
        f for f in formats if f.get("vcodec") not in (None, "none") and (f.get("height") or 0) > 0
    ]
    max_height = max((int(f.get("height") or 0) for f in video_formats), default=0)
    _, audio_size = _best_audio_stream(formats, duration)

    tiers: list[QualityTier] = []
    for tid, label, sublabel, target_h in TARGET_TIERS:
        candidates = [
            f for f in video_formats if abs(int(f.get("height") or 0) - target_h) <= max(40, int(target_h * 0.12))
        ]
        if not candidates and max_height > 0 and target_h <= max_height:
            lower = [f for f in video_formats if int(f.get("height") or 0) <= target_h]
            if lower:
                highest_avail = max(int(f.get("height") or 0) for f in lower)
                if highest_avail >= target_h * 0.75:
                    candidates = [f for f in lower if int(f.get("height") or 0) == highest_avail]

        if not candidates:
            tiers.append(
                QualityTier(
                    id=tid,
                    label=label,
                    sublabel=sublabel,
                    height=target_h,
                    available=False,
                )
            )
            continue

        std_candidates = [f for f in candidates if _codec_family(f.get("vcodec")) in ("H.264", "HEVC", "MP4")]
        lite_candidates = [f for f in candidates if _codec_family(f.get("vcodec")) in ("AV1", "VP9")]

        def _pick_best(pool: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
            if not pool:
                return None
            return max(
                pool,
                key=lambda f: (
                    1 if f.get("acodec") not in (None, "none") else 0,
                    float(f.get("fps") or 30),
                    float(f.get("tbr") or 0),
                ),
            )

        def _pick_lightest(pool: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
            if not pool:
                return None
            return min(
                pool,
                key=lambda f: (
                    _estimate_size_bytes(f, duration) or float("inf"),
                    float(f.get("tbr") or float("inf")),
                ),
            )

        best_std = _pick_best(std_candidates) or _pick_best(candidates)
        best_lite = _pick_lightest(lite_candidates)

        def _total_size(vfmt: Optional[dict[str, Any]]) -> Optional[int]:
            if not vfmt:
                return None
            vsize = _estimate_size_bytes(vfmt, duration)
            if vsize is None:
                return None
            needs_audio = vfmt.get("acodec") in (None, "none")
            return vsize + (audio_size or 0 if needs_audio else 0)

        std_size = _total_size(best_std)
        lite_size = _total_size(best_lite)

        # Fallback estimate if standard exists without size (or vice versa)
        if std_size is None and duration > 0:
            # Reasonable bitrate approximation per tier when upstream omits filesize/tbr
            approx_kbps = {480: 900, 720: 1800, 1080: 3600, 1440: 7200, 2160: 14000}.get(target_h, 2000)
            std_size = int((approx_kbps * 1000 / 8) * duration)

        save_codec: Optional[str] = _codec_family(best_lite.get("vcodec")) if best_lite else None
        save_pct: Optional[int] = None

        if std_size and lite_size and lite_size < std_size:
            save_pct = max(5, round((1.0 - (lite_size / std_size)) * 100))
        elif std_size:
            # Compact Save-Data mode (uses lighter stream or efficient CRF compression)
            save_pct = 38
            lite_size = int(std_size * 0.62)
            save_codec = "Compact MP4"

        ref = best_std or best_lite
        tiers.append(
            QualityTier(
                id=tid,
                label=label,
                sublabel=sublabel,
                height=int(ref.get("height") or target_h) if ref else target_h,
                width=int(ref["width"]) if ref and ref.get("width") else None,
                fps=float(ref["fps"]) if ref and ref.get("fps") else None,
                available=True,
                standard_size_bytes=std_size,
                save_data_size_bytes=lite_size,
                save_data_percent=save_pct,
                standard_codec=_codec_family(best_std.get("vcodec")) if best_std else "H.264",
                save_data_codec=save_codec,
            )
        )

    if not any(t.available for t in tiers) and formats:
        fallback_fmt = video_formats[0] if video_formats else formats[0]
        est = _estimate_size_bytes(fallback_fmt, duration)
        for t in tiers:
            if t.id == "720p":
                t.available = True
                t.standard_size_bytes = est
                t.save_data_size_bytes = int(est * 0.62) if est else None
                t.save_data_percent = 38 if est else None
                t.standard_codec = _codec_family(fallback_fmt.get("vcodec"))
                t.save_data_codec = "Compact MP4"
                break

    mp3_est = int((320 * 1000 / 8) * duration) if duration > 0 else audio_size
    m4a_est = int((256 * 1000 / 8) * duration) if duration > 0 else audio_size
    wav_est = int(176400 * duration) if duration > 0 else None

    audio_options = [
        AudioOption(format="mp3", label="MP3", bitrate_label="320kbps", size_bytes=mp3_est),
        AudioOption(format="m4a", label="M4A", bitrate_label="256kbps AAC", size_bytes=m4a_est),
        AudioOption(format="wav", label="WAV", bitrate_label="Lossless PCM", size_bytes=wav_est),
    ]
    return tiers, audio_options


def extract_subtitles_list(raw_info: dict[str, Any]) -> list[SubtitleTrack]:
    tracks: list[SubtitleTrack] = []
    seen: set[tuple[str, bool]] = set()

    for lang in (raw_info.get("subtitles") or {}).keys():
        if lang == "live_chat":
            continue
        key = (lang, False)
        if key not in seen:
            seen.add(key)
            base = lang.split("-")[0].lower()
            name = LANGUAGE_NAMES.get(base, lang.upper())
            tracks.append(SubtitleTrack(lang=lang, name=name, is_auto=False))

    for lang in (raw_info.get("automatic_captions") or {}).keys():
        if lang == "live_chat":
            continue
        key = (lang, True)
        if key not in seen:
            seen.add(key)
            base = lang.split("-")[0].lower()
            name = LANGUAGE_NAMES.get(base, lang.upper())
            tracks.append(SubtitleTrack(lang=lang, name=f"{name} (Auto)", is_auto=True))

    tracks.sort(key=lambda t: (1 if t.is_auto else 0, t.name.lower()))
    return tracks[:120]


def extract_chapters_list(raw_info: dict[str, Any]) -> list[ChapterItem]:
    chapters = raw_info.get("chapters") or []
    duration = float(raw_info.get("duration") or 0.0)
    result: list[ChapterItem] = []
    for idx, ch in enumerate(chapters):
        start = float(ch.get("start_time") or 0.0)
        end = float(ch.get("end_time") or (duration if idx == len(chapters) - 1 else start))
        if end > start:
            result.append(
                ChapterItem(
                    title=(ch.get("title") or f"Chapter {idx + 1}").strip(),
                    start_time=round(start, 3),
                    end_time=round(end, 3),
                )
            )
    return result


def build_ytdlp_format_selector(quality_id: str, save_data: bool) -> str:
    if quality_id == "audio":
        return "bestaudio/best"
    height_map = {
        "480p": 480,
        "720p": 720,
        "1080p": 1080,
        "1440p": 1440,
        "2160p": 2160,
    }
    h = height_map.get(quality_id, 1080)
    if save_data:
        return (
            f"bestvideo[height<={h}][vcodec~='^(av01|vp0?9)']+bestaudio/"
            f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
        )
    return (
        f"bestvideo[height<={h}][vcodec~='^(avc|h264)']+bestaudio[ext=m4a]/"
        f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
    )
