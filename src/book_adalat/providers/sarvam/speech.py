from __future__ import annotations

import base64
import io
from collections.abc import Sequence

from sarvamai import SarvamAI

from book_adalat.domain.entities import SpeechResult, TranscriptResult, UsageUnits
from book_adalat.domain.errors import ProviderError
from book_adalat.domain.pricing import billable_audio_seconds
from book_adalat.providers.sarvam.client import map_sarvam_exception
from book_adalat.services.media_safety import inspect_wav_bytes


class SarvamSpeechAdapter:
    provider_name = "sarvam"

    def __init__(
        self,
        client: SarvamAI,
        *,
        stt_model_name: str = "saaras:v4",
        tts_model_name: str = "bulbul:v4-flash",
    ) -> None:
        self._client = client
        self.stt_model_name = stt_model_name
        self.tts_model_name = tts_model_name

    def listen(
        self,
        *,
        wav_bytes: bytes,
        duration_seconds: float,
        keyterms: Sequence[str],
        operation_id: str,
    ) -> TranscriptResult:
        if duration_seconds >= 30.0:
            raise ProviderError(
                "audio_too_long", "Audio must be under 30 seconds.", status_code=422
            )

        capped_terms = [t.strip() for t in keyterms if t.strip()][:10]
        stream = io.BytesIO(wav_bytes)
        stream.name = "defence.wav"
        kwargs: dict[str, object] = {
            "file": ("defence.wav", stream, "audio/wav"),
            "model": self.stt_model_name,
            "mode": "codemix",
            "input_audio_codec": "wav",
            "request_options": {"max_retries": 0, "timeout_in_seconds": 25},
        }
        if capped_terms:
            kwargs["keyterms"] = capped_terms

        try:
            response = self._client.speech_to_text.transcribe(**kwargs)
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="stt", is_write=True) from exc

        transcript = str(getattr(response, "transcript", "") or "").strip()
        detected = getattr(response, "language_code", None)
        billed = billable_audio_seconds(duration_seconds)
        if not transcript:
            raise ProviderError(
                "empty_transcript",
                "Could not hear any speech. Please record again or type your defence.",
                retryable=False,
                status_code=422,
                units=UsageUnits(audio_seconds_billed=billed).to_dict(),
            )
        return TranscriptResult(
            text=transcript,
            detected_locale=str(detected) if detected else None,
            audio_duration_seconds=duration_seconds,
            model=self.stt_model_name,
            usage=UsageUnits(audio_seconds_billed=billed),
        )

    def speak(
        self,
        *,
        text: str,
        language_code: str,
        speaker: str,
        dict_id: str | None,
        operation_id: str,
    ) -> SpeechResult:
        clipped = text.strip()
        if not clipped or len(clipped) > 1000:
            raise ProviderError(
                "invalid_tts_text",
                "Spoken text must be 1-1000 characters.",
                confirmed_not_accepted=True,
                status_code=422,
            )
        kwargs: dict[str, object] = {
            "text": clipped,
            "language_code": language_code,
            "model": self.tts_model_name,
            "speaker": speaker,
            "output_audio_codec": "wav",
            "speech_sample_rate": 16000,
            "request_options": {"max_retries": 0, "timeout_in_seconds": 25},
        }
        if dict_id:
            kwargs["dict_id"] = dict_id

        try:
            response = self._client.text_to_speech.convert(**kwargs)
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="tts", is_write=True) from exc

        audios = getattr(response, "audios", None) or []
        if not audios:
            raise ProviderError(
                "tts_unavailable",
                "TTS returned no audio.",
                status_code=503,
                units=UsageUnits(characters=len(clipped)).to_dict(),
            )
        try:
            wav_bytes = base64.b64decode(audios[0], validate=True)
        except Exception as exc:
            raise ProviderError(
                "tts_unavailable",
                "TTS returned invalid base64 audio.",
                status_code=503,
                units=UsageUnits(characters=len(clipped)).to_dict(),
            ) from exc

        duration = inspect_wav_bytes(wav_bytes)
        return SpeechResult(
            wav_bytes=wav_bytes,
            duration_seconds=duration,
            model=self.tts_model_name,
            speaker=speaker,
            usage=UsageUnits(characters=len(clipped)),
        )
