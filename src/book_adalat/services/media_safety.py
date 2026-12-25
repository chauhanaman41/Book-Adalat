from __future__ import annotations

import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import wave
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from PIL import Image, ImageOps, UnidentifiedImageError

from book_adalat.domain.errors import DomainError

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_AUDIO_BYTES = 6 * 1024 * 1024
MAX_AUDIO_DURATION_SECONDS = 30.0
MAX_ZIP_BYTES = 10 * 1024 * 1024
MAX_ZIP_ENTRIES = 20
MAX_ZIP_EXPANDED_BYTES = 20 * 1024 * 1024

ALLOWED_IMAGE_FORMATS = frozenset({"JPEG", "PNG"})
ALLOWED_DOWNLOAD_HOSTS_SUFFIXES = (
    ".sarvam.ai",
    ".amazonaws.com",
    ".windows.net",
    ".googleapis.com",
)

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


@dataclass(frozen=True, slots=True)
class CleanedImage:
    data: bytes
    mime: Literal["image/jpeg", "image/png"]
    extension: Literal["jpg", "png"]
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class NormalizedAudio:
    wav_bytes: bytes
    duration_seconds: float


def validate_and_clean_image(raw_bytes: bytes) -> CleanedImage:
    """Verify JPEG/PNG <= 8 MiB and <= 16 MP, auto-orient, and re-encode stripping EXIF/metadata."""
    if not raw_bytes:
        raise DomainError("invalid_image", "Image file is empty.", status_code=422)
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise DomainError("payload_too_large", "Image exceeds 8 MiB limit.", status_code=413)

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_IMAGE_FORMATS:
                raise DomainError(
                    "unsupported_media",
                    "Only JPEG and PNG images are supported.",
                    status_code=415,
                )
            width, height = img.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise DomainError(
                    "payload_too_large",
                    "Image exceeds 16 megapixel limit.",
                    status_code=413,
                )
            img.load()
            oriented = ImageOps.exif_transpose(img)
            rgb = (
                oriented.convert("RGB")
                if fmt == "JPEG"
                else oriented.convert("RGBA" if "A" in oriented.getbands() else "RGB")
            )
            clean = Image.new(rgb.mode, rgb.size)
            clean.paste(rgb)
            buf = io.BytesIO()
            if fmt == "JPEG":
                clean.save(buf, format="JPEG", quality=90, optimize=True)
                return CleanedImage(
                    data=buf.getvalue(),
                    mime="image/jpeg",
                    extension="jpg",
                    width=clean.width,
                    height=clean.height,
                )
            clean.save(buf, format="PNG", optimize=True)
            return CleanedImage(
                data=buf.getvalue(),
                mime="image/png",
                extension="png",
                width=clean.width,
                height=clean.height,
            )
    except Image.DecompressionBombError as exc:
        raise DomainError(
            "payload_too_large", "Image exceeds safe pixel limit.", status_code=413
        ) from exc
    except UnidentifiedImageError as exc:
        raise DomainError(
            "unsupported_media",
            "Uploaded file is not a valid JPEG or PNG image.",
            status_code=415,
        ) from exc
    except OSError as exc:
        raise DomainError(
            "unsupported_media",
            "Uploaded image could not be decoded.",
            status_code=415,
        ) from exc


def find_media_binary(name: Literal["ffmpeg", "ffprobe"]) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            pkg_root = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
            if pkg_root.exists():
                for match in pkg_root.glob(f"Gyan.FFmpeg*/**/bin/{name}.exe"):
                    if match.is_file():
                        return str(match)
    return None


def inspect_wav_bytes(wav_bytes: bytes) -> float:
    """Validate WAV container and return exact duration in seconds."""
    if not wav_bytes or len(wav_bytes) < 44:
        raise DomainError("invalid_audio", "Audio data is not a valid WAV.", status_code=422)
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            if rate <= 0 or channels <= 0 or sampwidth <= 0:
                raise DomainError("invalid_audio", "Invalid WAV audio parameters.", status_code=422)
            return frames / float(rate)
    except (wave.Error, EOFError, OSError) as exc:
        raise DomainError(
            "invalid_audio", "Corrupt or unsupported WAV audio.", status_code=422
        ) from exc


def normalize_audio_upload(raw_bytes: bytes) -> NormalizedAudio:
    """Inspect real stream via ffprobe and normalize to mono 16 kHz PCM WAV using sandboxed ffmpeg."""
    if not raw_bytes:
        raise DomainError("invalid_audio", "Audio file is empty.", status_code=422)
    if len(raw_bytes) > MAX_AUDIO_BYTES:
        raise DomainError("payload_too_large", "Audio file exceeds 6 MiB limit.", status_code=413)

    ffmpeg_bin = find_media_binary("ffmpeg")
    ffprobe_bin = find_media_binary("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        raise DomainError(
            "media_tooling_unavailable",
            "FFmpeg/ffprobe are not available on this host.",
            status_code=503,
            retryable=False,
        )

    with tempfile.TemporaryDirectory(prefix="book_adalat_audio_") as tmpdir:
        tmp_path = Path(tmpdir)
        in_file = tmp_path / "input.bin"
        out_file = tmp_path / "output.wav"
        in_file.write_bytes(raw_bytes)

        try:
            probe = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file",
                    "-select_streams",
                    "a:0",
                    "-show_entries",
                    "stream=codec_name,codec_type:format=format_name,duration",
                    "-of",
                    "json",
                    str(in_file),
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DomainError(
                "invalid_audio", "Audio inspection timed out.", status_code=422
            ) from exc

        if probe.returncode != 0:
            raise DomainError(
                "unsupported_media", "Uploaded file is not valid audio.", status_code=415
            )

        try:
            info = json.loads(probe.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise DomainError(
                "unsupported_media", "Audio metadata could not be read.", status_code=415
            ) from exc

        streams = info.get("streams") or []
        if not streams or streams[0].get("codec_type") != "audio":
            raise DomainError(
                "unsupported_media", "No audio stream found in upload.", status_code=415
            )

        codec_name = str(streams[0].get("codec_name", "")).lower()
        fmt_name = str((info.get("format") or {}).get("format_name", "")).lower()
        allowed_codec = codec_name.startswith("pcm_") or codec_name in {"opus", "aac", "vorbis"}
        allowed_fmt = any(
            token in fmt_name for token in ("wav", "webm", "matroska", "mp4", "mov", "m4a", "ogg")
        )
        if not (allowed_codec and allowed_fmt):
            raise DomainError(
                "unsupported_media",
                "Only WAV, WebM/Opus, or MP4/AAC audio is supported.",
                status_code=415,
            )

        try:
            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostdin",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file",
                    "-t",
                    "31",
                    "-i",
                    str(in_file),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-acodec",
                    "pcm_s16le",
                    "-f",
                    "wav",
                    str(out_file),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DomainError(
                "invalid_audio", "Audio decoding timed out.", status_code=422
            ) from exc

        if proc.returncode != 0 or not out_file.is_file():
            raise DomainError("invalid_audio", "Audio could not be decoded.", status_code=422)

        wav_bytes = out_file.read_bytes()
        if len(wav_bytes) > 2 * 1024 * 1024:
            raise DomainError(
                "payload_too_large", "Decoded audio exceeds size limit.", status_code=413
            )

        duration = inspect_wav_bytes(wav_bytes)
        if duration <= 0.0:
            raise DomainError("invalid_audio", "Audio clip is empty (0 seconds).", status_code=422)
        if duration >= MAX_AUDIO_DURATION_SECONDS:
            raise DomainError(
                "audio_too_long",
                "Audio defence must be strictly under 30 seconds.",
                status_code=422,
            )
        return NormalizedAudio(wav_bytes=wav_bytes, duration_seconds=duration)


def extract_markdown_from_zip(zip_bytes: bytes) -> str:
    """Safely inspect bounded Parse output ZIP in memory and return combined Markdown text."""
    if not zip_bytes:
        raise DomainError("unreadable_page", "Parse download archive is empty.", status_code=422)
    if len(zip_bytes) > MAX_ZIP_BYTES:
        raise DomainError("unreadable_page", "Parse archive exceeds 10 MiB limit.", status_code=422)

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise DomainError(
            "unreadable_page", "Parse archive is corrupted.", status_code=422
        ) from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise DomainError(
                "unreadable_page", "Parse archive contains too many entries.", status_code=422
            )

        total_expanded = 0
        md_parts: list[str] = []
        for entry in infos:
            name = entry.filename
            if (
                name.startswith("/")
                or name.startswith("\\")
                or ".." in Path(name).parts
                or ":" in name
            ):
                raise DomainError(
                    "unreadable_page", "Unsafe path in parse archive.", status_code=422
                )
            unix_mode = (entry.external_attr >> 16) & 0o170000
            if unix_mode == stat.S_IFLNK:
                raise DomainError(
                    "unreadable_page", "Symlinks are forbidden in parse archive.", status_code=422
                )
            if entry.is_dir():
                continue
            lower = name.lower()
            if lower.endswith((".zip", ".tar", ".gz", ".rar", ".7z")):
                raise DomainError(
                    "unreadable_page", "Nested archives are forbidden.", status_code=422
                )
            if entry.file_size < 0 or entry.file_size > MAX_ZIP_EXPANDED_BYTES:
                raise DomainError(
                    "unreadable_page", "Archive entry exceeds size cap.", status_code=422
                )

            with zf.open(entry, "r") as member:
                chunk = member.read(MAX_ZIP_EXPANDED_BYTES - total_expanded + 1)
            total_expanded += len(chunk)
            if total_expanded > MAX_ZIP_EXPANDED_BYTES:
                raise DomainError(
                    "unreadable_page", "Expanded archive exceeds 20 MiB cap.", status_code=422
                )

            if lower.endswith((".md", ".markdown", ".txt")):
                md_parts.append(chunk.decode("utf-8", errors="replace"))

        combined = "\n\n".join(part.strip() for part in md_parts if part.strip()).strip()
        if not combined:
            raise DomainError(
                "unreadable_page", "No readable text found in parsed page.", status_code=422
            )
        return combined


def validate_provider_download_url(url: str) -> None:
    """Restrict provider signed downloads to verified HTTPS storage hosts."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise DomainError(
            "provider_unavailable", "Refusing non-HTTPS download URL.", status_code=503
        )
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise DomainError(
            "provider_unavailable", "Refusing internal download host.", status_code=503
        )
    if not any(
        host.endswith(suffix) or host == suffix.lstrip(".")
        for suffix in ALLOWED_DOWNLOAD_HOSTS_SUFFIXES
    ):
        raise DomainError(
            "provider_unavailable", "Download host is not allowlisted.", status_code=503
        )
