from __future__ import annotations

import io
import stat
import wave
import zipfile
from types import SimpleNamespace

import pytest
from PIL import Image

from book_adalat.domain.entities import Charge, EvidenceLine, Mode
from book_adalat.domain.errors import DomainError, OutputContractError, ProviderError
from book_adalat.providers.fake.adapters import make_synthetic_wav
from book_adalat.providers.sarvam.chat import SarvamJudgeAdapter, SarvamProsecutorAdapter
from book_adalat.providers.sarvam.parse import SarvamParseAdapter
from book_adalat.providers.sarvam.speech import SarvamSpeechAdapter
from book_adalat.services.media_safety import (
    extract_markdown_from_zip,
    normalize_audio_upload,
    validate_and_clean_image,
    validate_provider_download_url,
)


def _zip_bytes(entries: list[tuple[str, bytes, int]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data, mode in entries:
            zi = zipfile.ZipInfo(name)
            zi.external_attr = mode << 16
            zf.writestr(zi, data)
    return buf.getvalue()


def test_audio_boundaries_with_real_ffmpeg() -> None:
    # 0-second WAV rejected
    empty_wav = io.BytesIO()
    with wave.open(empty_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"")
    with pytest.raises(DomainError):
        normalize_audio_upload(empty_wav.getvalue())

    # 29s and 29.5s accepted
    ok_29 = normalize_audio_upload(make_synthetic_wav(duration_seconds=29.0))
    assert 28.9 <= ok_29.duration_seconds <= 29.1

    # 30.0s rejected
    with pytest.raises(DomainError) as exc_30:
        normalize_audio_upload(make_synthetic_wav(duration_seconds=30.0))
    assert exc_30.value.code == "audio_too_long"

    # Garbage rejected as 415
    with pytest.raises(DomainError) as exc_bad:
        normalize_audio_upload(b"not an audio file at all")
    assert exc_bad.value.status_code == 415


def test_image_validation_exif_strip_and_zip_guards() -> None:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 48), color=(200, 180, 150))
    exif = Image.Exif()
    exif[271] = "SecretCamera"
    img.save(buf, format="JPEG", exif=exif.tobytes())
    cleaned = validate_and_clean_image(buf.getvalue())
    assert cleaned.mime == "image/jpeg"
    with Image.open(io.BytesIO(cleaned.data)) as reopened:
        assert len(reopened.getexif()) == 0

    # Unsupported format (GIF) -> 415
    gif_buf = io.BytesIO()
    Image.new("RGB", (10, 10)).save(gif_buf, format="GIF")
    with pytest.raises(DomainError) as exc_gif:
        validate_and_clean_image(gif_buf.getvalue())
    assert exc_gif.value.status_code == 415

    # Safe ZIP works
    assert "Hello world" in extract_markdown_from_zip(
        _zip_bytes([("doc.md", b"# Hello world\n", 0o100644)])
    )
    # Traversal blocked
    with pytest.raises(DomainError):
        extract_markdown_from_zip(_zip_bytes([("../evil.md", b"boom", 0o100644)]))
    # Symlink blocked
    with pytest.raises(DomainError):
        extract_markdown_from_zip(_zip_bytes([("link.md", b"target", stat.S_IFLNK | 0o777)]))
    # Nested archive blocked
    with pytest.raises(DomainError):
        extract_markdown_from_zip(_zip_bytes([("inner.zip", b"PK\x03\x04", 0o100644)]))
    # Empty ZIP blocked
    with pytest.raises(DomainError):
        extract_markdown_from_zip(_zip_bytes([("empty.png", b"data", 0o100644)]))

    # Download URL allowlist
    validate_provider_download_url("https://storage.sarvam.ai/out.zip")
    for bad_url in (
        "http://storage.sarvam.ai/out.zip",
        "https://localhost/out.zip",
        "https://evil.example.com/out.zip",
    ):
        with pytest.raises(DomainError):
            validate_provider_download_url(bad_url)


def test_sarvam_adapters_synthetic_contracts() -> None:
    # Chat reasoning-only / truncated / missing content rejected cleanly.
    def _chat_client(reply_msg: object, finish_reason: str = "stop") -> SimpleNamespace:
        usage = SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=50,
            prompt_tokens_details=SimpleNamespace(cached_tokens=20),
            completion_tokens_details=SimpleNamespace(reasoning_tokens=10),
        )
        choice = SimpleNamespace(message=reply_msg, finish_reason=finish_reason)
        return SimpleNamespace(
            chat=SimpleNamespace(
                completions_v2=lambda **_kw: SimpleNamespace(choices=[choice], usage=usage)
            )
        )

    ev = (EvidenceLine(id="L1", text="Walkers recalled more words."),)
    trunc_adapter = SarvamProsecutorAdapter(
        _chat_client(
            SimpleNamespace(content='{"line_id":"L1","question":"Is this true?"}'),
            finish_reason="length",
        )  # type: ignore[arg-type]
    )
    with pytest.raises(ProviderError) as failed:
        trunc_adapter.charge(
            mode=Mode.NONFICTION,
            subject=None,
            evidence=ev,
            note=None,
            court_locale="en-IN",
            prior_miss=None,
            excluded_questions=(),
            operation_id="op1",
        )

    assert failed.value.code == "invalid_output"
    assert failed.value.units["output_tokens"] == 50
    assert isinstance(failed.value.__cause__, OutputContractError)
    reasoning_only = SarvamProsecutorAdapter(
        _chat_client(SimpleNamespace(content=None, reasoning_content="thinking..."))  # type: ignore[arg-type]
    )
    with pytest.raises(ProviderError) as failed:
        reasoning_only.charge(
            mode=Mode.NONFICTION,
            subject=None,
            evidence=ev,
            note=None,
            court_locale="en-IN",
            prior_miss=None,
            excluded_questions=(),
            operation_id="op2",
        )

    assert failed.value.units["reasoning_tokens"] == 10
    assert isinstance(failed.value.__cause__, OutputContractError)
    # Valid Judge returns cached/reasoning usage cleanly.
    from datetime import UTC, datetime

    from book_adalat.domain.clock import FixedClock

    valid_json = '{"basis":"supported","support_id":"L1","relevance":4,"evidence":2,"reasoning":2,"strength":"Good","missed_id":"L1","feedback":"Cite L1","next_read":"Re-read L1"}'
    j_adapter = SarvamJudgeAdapter(
        _chat_client(SimpleNamespace(content=valid_json)),  # type: ignore[arg-type]
        clock=FixedClock(datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)),
    )
    jres = j_adapter.grade(
        mode=Mode.NONFICTION,
        subject=None,
        evidence=ev,
        note=None,
        charge=Charge(line_id="L1", quote=ev[0].text, question="Does walking help recall?"),
        defence="Walking helped recall here.",
        court_locale="en-IN",
        operation_id="op3",
    )
    assert jres.verdict.total == 8
    assert jres.usage.cached_input_tokens == 20
    assert jres.usage.reasoning_tokens == 10

    # Speech adapter caps keyterms at 10 and rejects corrupt WAV from TTS.
    captured_stt: dict[str, object] = {}

    def _fake_transcribe(**kw: object) -> SimpleNamespace:
        captured_stt.update(kw)
        return SimpleNamespace(transcript="Hello defence", language_code="en-IN")

    def _fake_tts(**_kw: object) -> SimpleNamespace:
        import base64

        return SimpleNamespace(audios=[base64.b64encode(b"not-a-wav").decode("ascii")])

    speech_client = SimpleNamespace(
        speech_to_text=SimpleNamespace(transcribe=_fake_transcribe),
        text_to_speech=SimpleNamespace(convert=_fake_tts),
    )
    sp = SarvamSpeechAdapter(speech_client)  # type: ignore[arg-type]
    sp.listen(
        wav_bytes=make_synthetic_wav(duration_seconds=1.0),
        duration_seconds=1.0,
        keyterms=[f"t{i}" for i in range(15)],
        operation_id="op4",
    )
    assert len(captured_stt["keyterms"]) == 10  # type: ignore[arg-type]

    with pytest.raises(DomainError):
        sp.speak(
            text="Hello.",
            language_code="en-IN",
            speaker="simran_en_customer",
            dict_id=None,
            operation_id="op5",
        )

    # Parse 402 error mapping sanity (non-accepted, credits_unavailable).
    from sarvamai.core.api_error import ApiError

    p_client = SimpleNamespace(
        doc_ai=SimpleNamespace(
            parse=lambda **_kw: (_ for _ in ()).throw(ApiError(status_code=402, body="balance"))
        )
    )
    pa = SarvamParseAdapter(p_client)  # type: ignore[arg-type]
    with pytest.raises(ProviderError) as exc_402:
        pa.submit(
            image_bytes=b"123",
            filename="p.png",
            mime="image/png",
            language="en-IN",
            operation_id="op6",
        )
    assert exc_402.value.code == "credits_unavailable"
    assert exc_402.value.confirmed_not_accepted is True
