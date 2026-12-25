from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    """Canonical UTF-8 JSON preserving punctuation, case, script, and list order."""
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def compute_cache_digest(
    *,
    is_public: bool,
    payload: dict[str, Any],
    series_id: str | None = None,
    hmac_secret: bytes | None = None,
    hmac_version: str = "v1",
) -> str:
    """Public inputs use SHA-256; private inputs use HMAC-SHA-256 bound to secret version and series."""
    canonical = canonical_json_bytes(payload)
    if is_public:
        return "sha256:" + hashlib.sha256(canonical).hexdigest()

    if not hmac_secret or not series_id:
        raise ValueError("Private cache digest requires hmac_secret and series_id.")
    namespaced = f"{hmac_version}:{series_id}:".encode() + canonical
    mac = hmac.new(hmac_secret, namespaced, hashlib.sha256).hexdigest()
    return f"hmac-{hmac_version}:{mac}"


def build_question_cache_payload(
    *,
    provider: str,
    model: str,
    mode: str,
    subject: str | None,
    court_locale: str,
    page_locale: str | None,
    prompt_version: str,
    schema_version: str,
    max_tokens: int,
    evidence: list[dict[str, str]],
    note: str | None,
    prior_miss: str | None,
    excluded_questions: list[str],
    appeal_intent: bool,
    selection_version: str = "full_v1",
) -> dict[str, Any]:
    return {
        "feature": "prosecutor",
        "provider": provider,
        "model": model,
        "mode": mode,
        "subject": subject,
        "court_locale": court_locale,
        "page_locale": page_locale,
        "prompt_version": prompt_version,
        "schema_version": schema_version,
        "max_tokens": max_tokens,
        "evidence": evidence,
        "note": note,
        "prior_miss": prior_miss,
        "excluded_questions": excluded_questions,
        "appeal_intent": appeal_intent,
        "selection_version": selection_version,
    }


def build_playback_cache_payload(
    *,
    provider: str,
    model: str,
    role: str,
    speaker: str,
    language_code: str,
    text: str,
    dictionary_revision: str,
    speed: str = "1.0",
    audio_format: str = "wav",
    sample_rate: int = 16000,
) -> dict[str, Any]:
    return {
        "feature": "tts",
        "provider": provider,
        "model": model,
        "role": role,
        "speaker": speaker,
        "language_code": language_code,
        "text": text,
        "dictionary_revision": dictionary_revision,
        "speed": speed,
        "audio_format": audio_format,
        "sample_rate": sample_rate,
    }


def build_caption_cache_payload(
    *,
    provider: str,
    model: str,
    kind: str,
    source_locale: str,
    target_locale: str,
    romanize: bool,
    text: str,
    step: str,
) -> dict[str, Any]:
    return {
        "feature": step,
        "provider": provider,
        "model": model,
        "kind": kind,
        "source_locale": source_locale,
        "target_locale": target_locale,
        "romanize": romanize,
        "text": text,
    }
