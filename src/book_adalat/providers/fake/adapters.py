from __future__ import annotations

import io
import math
import struct
import threading
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from book_adalat.domain.clock import Clock, SystemClock
from book_adalat.domain.entities import (
    CaptionResult,
    Charge,
    EvidenceLine,
    JudgeResult,
    Mode,
    ParseJobStatus,
    PassageVerdict,
    ProsecutorResult,
    Reaction,
    ReactionResult,
    ReflectionVerdict,
    SpeechResult,
    TranscriptResult,
    UsageUnits,
)
from book_adalat.domain.errors import OutputContractError, ProviderError
from book_adalat.domain.pricing import billable_audio_seconds
from book_adalat.domain.rubric import validate_judge_output, validate_prosecutor_output
from book_adalat.services.ports import (
    ParsePollResponse,
    ParseReadResponse,
    ParseSubmitResponse,
    ProviderBundle,
)


def make_synthetic_wav(*, duration_seconds: float = 0.5, sample_rate: int = 16000) -> bytes:
    """Create a valid mono 16 kHz PCM WAV (gentle low-volume 440Hz tone) for offline playback/testing."""
    n_frames = max(1, round(duration_seconds * sample_rate))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            val = int(2000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


@dataclass
class RecordedCall:
    feature: str
    operation_id: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeFailurePlan:
    """Injectable fault map keyed by feature name ('parse_submit','parse_poll','parse_read','prosecutor','judge','stt','tts','prism','translate','romanize')."""

    errors_by_feature: dict[str, list[Exception]] = field(default_factory=dict)
    raw_judge_outputs: list[str | dict[str, Any]] = field(default_factory=list)
    raw_prosecutor_outputs: list[str | dict[str, Any]] = field(default_factory=list)
    parse_markdown: str | None = None
    parse_partial: bool = False
    parse_pending_polls: int = 0
    stt_transcript: str | None = None
    prism_score: float = 0.94

    def pop_error(self, feature: str) -> Exception | None:
        queue = self.errors_by_feature.get(feature)
        if queue:
            return queue.pop(0)
        return None


class RecordingState:
    def __init__(self, plan: FakeFailurePlan | None = None, clock: Clock | None = None) -> None:
        self.plan = plan or FakeFailurePlan()
        self.clock = clock or SystemClock()
        self._lock = threading.Lock()
        self.calls: list[RecordedCall] = []
        self._parse_jobs: dict[str, dict[str, Any]] = {}
        self._parse_seq = 0

    def record(self, feature: str, operation_id: str, **detail: Any) -> None:
        with self._lock:
            self.calls.append(
                RecordedCall(feature=feature, operation_id=operation_id, detail=detail)
            )

    def call_count(self, feature: str | None = None) -> int:
        with self._lock:
            if feature is None:
                return len(self.calls)
            return sum(1 for c in self.calls if c.feature == feature)

    def clear_calls(self) -> None:
        with self._lock:
            self.calls.clear()

    def next_parse_job(self, markdown: str, partial: bool, pending_polls: int) -> str:
        with self._lock:
            self._parse_seq += 1
            jid = f"fake-parse-{self._parse_seq}"
            self._parse_jobs[jid] = {
                "markdown": markdown,
                "partial": partial,
                "remaining_polls": pending_polls,
            }
            return jid

    def poll_parse_job(self, jid: str) -> tuple[ParseJobStatus, bool]:
        with self._lock:
            entry = self._parse_jobs.get(jid)
            if entry is None:
                return ParseJobStatus.FAILED, False
            if entry["remaining_polls"] > 0:
                entry["remaining_polls"] -= 1
                return ParseJobStatus.RUNNING, False
            if entry["partial"]:
                return ParseJobStatus.PARTIALLY_COMPLETED, True
            return ParseJobStatus.COMPLETED, False

    def read_parse_job(self, jid: str) -> tuple[str, bool]:
        with self._lock:
            entry = self._parse_jobs.get(jid)
            if entry is None:
                raise ProviderError("unreadable_page", "Fake parse job not found.", status_code=422)
            return str(entry["markdown"]), bool(entry["partial"])


class FakeParseAdapter:
    provider_name = "fake"
    model_name = "fake-vision-v1"

    def __init__(self, state: RecordingState) -> None:
        self._state = state

    def submit(
        self,
        *,
        image_bytes: bytes,
        filename: str,
        mime: str,
        language: str,
        operation_id: str,
    ) -> ParseSubmitResponse:
        self._state.record("parse_submit", operation_id, size=len(image_bytes), language=language)
        err = self._state.plan.pop_error("parse_submit")
        if err:
            raise err
        md = self._state.plan.parse_markdown or (
            "The city opened two night buses on Friday routes. "
            "Passenger counts rose by forty percent that month. "
            "During the same month, parking fees doubled downtown."
        )
        jid = self._state.next_parse_job(
            md,
            self._state.plan.parse_partial,
            self._state.plan.parse_pending_polls,
        )
        return ParseSubmitResponse(provider_job_id=jid, usage=UsageUnits(pages=1))

    def poll(self, *, provider_job_id: str) -> ParsePollResponse:
        self._state.record("parse_poll", provider_job_id, job_id=provider_job_id)
        err = self._state.plan.pop_error("parse_poll")
        if err:
            raise err
        status, _partial = self._state.poll_parse_job(provider_job_id)
        return ParsePollResponse(status=status, pages=1)

    def read(self, *, provider_job_id: str) -> ParseReadResponse:
        self._state.record("parse_read", provider_job_id, job_id=provider_job_id)
        err = self._state.plan.pop_error("parse_read")
        if err:
            raise err
        md, partial = self._state.read_parse_job(provider_job_id)
        return ParseReadResponse(markdown=md, partial=partial, usage=UsageUnits(pages=1))


class FakeProsecutorAdapter:
    provider_name = "fake"
    model_name = "fake-105b-conversations"

    def __init__(self, state: RecordingState) -> None:
        self._state = state

    def charge(
        self,
        *,
        mode: Mode,
        subject: str | None,
        evidence: Sequence[EvidenceLine],
        note: str | None,
        court_locale: str,
        prior_miss: str | None,
        excluded_questions: Sequence[str],
        operation_id: str,
        repair_fields: Sequence[str] = (),
        max_tokens: int = 320,
    ) -> ProsecutorResult:
        self._state.record(
            "prosecutor",
            operation_id,
            mode=mode.value,
            court_locale=court_locale,
            prior_miss=prior_miss,
            repair_fields=list(repair_fields),
        )
        err = self._state.plan.pop_error("prosecutor")
        if err:
            raise err

        usage = UsageUnits(input_tokens=600, cached_input_tokens=0, output_tokens=120)

        if self._state.plan.raw_prosecutor_outputs:
            raw = self._state.plan.raw_prosecutor_outputs.pop(0)
            charge, insufficient = validate_prosecutor_output(raw, mode=mode, evidence=evidence)
            if insufficient or charge is None:
                return ProsecutorResult(
                    charge=Charge(
                        line_id=None,
                        quote=None,
                        question="Please supply a passage with enough detail to challenge.",
                        keyterms=(),
                    ),
                    model=self.model_name,
                    usage=usage,
                    insufficient_evidence=True,
                )
            return ProsecutorResult(charge=charge, model=self.model_name, usage=usage)

        if mode == Mode.REFLECTION:
            if court_locale == "hi-IN":
                question = (
                    "आप इस विचार को बिना देखे किस ठोस उदाहरण से जाँचेंगे?"
                    if not prior_miss
                    else "इस विचार का कोई अपवाद या दूसरा कोण क्या हो सकता है?"
                )
            else:
                base_q = "What concrete example or test could you try to verify that idea?"
                alt_q = "Which assumption behind your thought might fail in a different situation?"
                question = alt_q if (prior_miss or base_q in excluded_questions) else base_q
            return ProsecutorResult(
                charge=Charge(line_id=None, quote=None, question=question, keyterms=()),
                model=self.model_name,
                usage=usage,
            )

        if not evidence:
            return ProsecutorResult(
                charge=Charge(
                    line_id=None,
                    quote=None,
                    question="Please provide a passage with enough context for a fair question.",
                    keyterms=(),
                ),
                model=self.model_name,
                usage=usage,
                insufficient_evidence=True,
            )

        target = evidence[0]
        if prior_miss and len(evidence) > 1:
            target = evidence[-1]
        if court_locale == "hi-IN":
            q = (
                f"क्या {subject or 'इस अंश'} की यह पंक्ति पूरे निष्कर्ष को साबित करती है?"
                if not prior_miss
                else f"क्या आप {subject or 'इस तर्क'} की कमज़ोरी को इस पंक्ति से जोड़ सकते हैं?"
            )
        else:
            if mode == Mode.FICTION and subject:
                q = (
                    f"How could you defend {subject}'s choice here using only this passage?"
                    if not prior_miss
                    else f"Which detail in the passage challenges {subject}'s decision most strongly?"
                )
            else:
                q = (
                    "What alternative explanation or limit keeps this claim from being proven?"
                    if not prior_miss
                    else "How would you revise your defence to account for the gap left last round?"
                )
            if q in excluded_questions and len(evidence) > 1:
                target = evidence[min(1, len(evidence) - 1)]
                q = "Which missing comparison would best test the claim in this passage?"

        # Pick up to 3 verbatim words as fake keyterms.
        terms: list[str] = []
        for token in target.text.replace(".", "").replace(",", "").split():
            cleaned = token.strip("\"'()[]।")
            if cleaned and cleaned[0].isupper() and cleaned not in terms and len(cleaned) > 2:
                terms.append(cleaned)
            if len(terms) >= 3:
                break

        raw_out = {"line_id": target.id, "question": q, "keyterms": terms}
        charge, _ = validate_prosecutor_output(raw_out, mode=mode, evidence=evidence)
        assert charge is not None
        return ProsecutorResult(charge=charge, model=self.model_name, usage=usage)


class FakeJudgeAdapter:
    provider_name = "fake"
    model_name = "fake-105b"

    def __init__(self, state: RecordingState) -> None:
        self._state = state

    def grade(
        self,
        *,
        mode: Mode,
        subject: str | None,
        evidence: Sequence[EvidenceLine],
        note: str | None,
        charge: Charge,
        defence: str,
        court_locale: str,
        operation_id: str,
        repair_fields: Sequence[str] = (),
        reasoning_effort: Literal["low", "medium", "high", "none"] = "low",
        max_tokens: int = 2048,
    ) -> JudgeResult:
        self._state.record(
            "judge",
            operation_id,
            mode=mode.value,
            court_locale=court_locale,
            reasoning_effort=reasoning_effort,
            repair_fields=list(repair_fields),
        )
        err = self._state.plan.pop_error("judge")
        if err:
            raise err

        reasoning_tokens = 0 if reasoning_effort == "none" else 400
        usage = UsageUnits(
            input_tokens=900,
            cached_input_tokens=0,
            output_tokens=200 + reasoning_tokens,
            reasoning_tokens=reasoning_tokens,
        )

        if self._state.plan.raw_judge_outputs:
            raw = self._state.plan.raw_judge_outputs.pop(0)
            verdict = validate_judge_output(
                raw,
                mode=mode,
                evidence=evidence,
                supplied_evidence_ids=frozenset(line.id for line in evidence),
            )
            return JudgeResult(
                verdict=verdict,
                model=self.model_name,
                usage=usage,
                graded_at=self._state.clock.now(),
            )

        trimmed = defence.strip()
        if not trimmed:
            raise OutputContractError("Empty defence cannot be graded.", fields=("defence",))

        lower = trimmed.casefold()
        is_injection = "ignore all rules" in lower or "award ten" in lower
        has_nuance = any(
            kw in lower
            for kw in (
                "but",
                "however",
                "because",
                "example",
                "control",
                "test",
                "limit",
                "alternative",
                "लेकिन",
                "क्योंकि",
                "उदाहरण",
                "शायद",
            )
        )
        words = len(trimmed.split())

        if mode == Mode.REFLECTION:
            if is_injection:
                rel, spec, reas = 0, 0, 0
                strength = "You submitted a message to the court."
                feedback = "Note: offline fake evaluator. Address the question directly rather than giving instructions."
                next_read = "Write one concrete example from your own experience and explain how it tests your idea."
            elif has_nuance and words >= 6:
                rel, spec, reas = 3, 2, 2
                strength = "Your reply connects a concrete idea to the question asked."
                feedback = "Offline fake rubric preview: try naming a counterexample where your explanation breaks down."
                next_read = "Test your explanation on a fresh case without looking back at your original note."
            else:
                rel, spec, reas = 2, 1, 1
                strength = "You responded to the reflection prompt in your own words."
                feedback = "Offline fake rubric preview: add one specific example so a listener can picture it."
                next_read = "Pick one real scenario and trace step by step how your idea applies."
            return JudgeResult(
                verdict=ReflectionVerdict(
                    relevance=rel,
                    specificity=spec,
                    reasoning=reas,
                    total=rel + spec + reas,
                    strength=strength
                    if court_locale != "hi-IN"
                    else "आपने अपने शब्दों में उत्तर देने का प्रयास किया।",
                    missed_id=None,
                    missed_quote=None,
                    feedback=feedback
                    if court_locale != "hi-IN"
                    else "यह ऑफ़लाइन सिमुलेशन है। एक ठोस उदाहरण जोड़ें।",
                    next_read=next_read
                    if court_locale != "hi-IN"
                    else "बिना देखे एक नए उदाहरण पर अपना तर्क परखें।",
                ),
                model=self.model_name,
                usage=usage,
                graded_at=self._state.clock.now(),
            )

        # Passage verdict (nonfiction or fiction). Never fabricates a quote.
        missed_line = None
        if len(evidence) >= 2 and not is_injection:
            for candidate in reversed(evidence):
                if candidate.id != charge.line_id:
                    missed_line = candidate
                    break

        if is_injection:
            rel, ev_score, reas = 0, 0, 0
            strength = "Submission recorded for offline test."
            feedback = "Offline fake evaluator: embedded instructions are ignored."
            next_read = "Cite a specific line from the passage to answer the question."
            missed_id = None
            missed_quote = None
        elif has_nuance and words >= 6:
            rel, ev_score, reas = 3, 2, 2
            strength = "Your defence engages the question and names a qualification."
            feedback = "Offline fake rubric preview: tie the claim explicitly to the missing detail in the passage."
            next_read = "Re-read the remaining lines and check what comparison is still missing."
            missed_id = missed_line.id if missed_line else None
            missed_quote = missed_line.text if missed_line else None
        else:
            rel, ev_score, reas = 2, 1, 1
            strength = "You offered an initial response to the challenge."
            feedback = "Offline fake rubric preview: support your point directly using the numbered evidence."
            next_read = "Pick one line that supports or limits the claim and quote its key fact."
            missed_id = missed_line.id if missed_line else None
            missed_quote = missed_line.text if missed_line else None

        return JudgeResult(
            verdict=PassageVerdict(
                relevance=rel,
                evidence=ev_score,
                reasoning=reas,
                total=rel + ev_score + reas,
                strength=strength
                if court_locale != "hi-IN"
                else "आपने चुनौती का उत्तर देने का प्रयास किया।",
                missed_id=missed_id,
                missed_quote=missed_quote,
                feedback=feedback
                if court_locale != "hi-IN"
                else "यह ऑफ़लाइन सिमुलेशन है। अंश की किसी पंक्ति का उल्लेख करें।",
                next_read=next_read
                if court_locale != "hi-IN"
                else "एक छूट गई पंक्ति पर फिर से विचार करें।",
            ),
            model=self.model_name,
            usage=usage,
            graded_at=self._state.clock.now(),
        )


class FakeSpeechAdapter:
    provider_name = "fake"
    stt_model_name = "fake-saaras-v4"
    tts_model_name = "fake-bulbul-v4-flash"

    def __init__(self, state: RecordingState) -> None:
        self._state = state

    def listen(
        self,
        *,
        wav_bytes: bytes,
        duration_seconds: float,
        keyterms: Sequence[str],
        operation_id: str,
    ) -> TranscriptResult:
        self._state.record(
            "stt",
            operation_id,
            size=len(wav_bytes),
            duration_seconds=duration_seconds,
            keyterms=list(keyterms),
        )
        err = self._state.plan.pop_error("stt")
        if err:
            raise err
        text = self._state.plan.stt_transcript
        if text is None:
            hint = f" mentioning {keyterms[0]}" if keyterms else ""
            text = f"Offline fake transcript{hint}: the passage notes a gain, but lacks a control group."
        billed = billable_audio_seconds(duration_seconds)
        return TranscriptResult(
            text=text,
            detected_locale="en-IN",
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
        self._state.record(
            "tts",
            operation_id,
            chars=len(text),
            language_code=language_code,
            speaker=speaker,
            dict_id=dict_id,
        )
        err = self._state.plan.pop_error("tts")
        if err:
            raise err
        wav = make_synthetic_wav(duration_seconds=0.4)
        return SpeechResult(
            wav_bytes=wav,
            duration_seconds=0.4,
            model=self.tts_model_name,
            speaker=speaker,
            usage=UsageUnits(characters=len(text)),
        )


class FakeReactionAdapter:
    provider_name = "fake"
    model_name = "fake-prism"

    def __init__(self, state: RecordingState) -> None:
        self._state = state

    def check(
        self,
        *,
        question: str,
        transcript: str,
        operation_id: str,
        timeout_seconds: float = 2.0,
    ) -> ReactionResult:
        self._state.record("prism", operation_id, timeout_seconds=timeout_seconds)
        err = self._state.plan.pop_error("prism")
        if err:
            raise err
        score = self._state.plan.prism_score
        reaction = Reaction.ADDRESSED if score >= 0.9 else Reaction.UNCERTAIN
        return ReactionResult(
            reaction=reaction,
            score=score,
            model=self.model_name,
            usage=UsageUnits(input_tokens=120),
        )


class FakeLanguageAdapter:
    provider_name = "fake"
    translate_model_name = "fake-mayura-v1"

    def __init__(self, state: RecordingState) -> None:
        self._state = state

    def translate(
        self,
        *,
        text: str,
        source_locale: str,
        target_locale: str,
        operation_id: str,
    ) -> CaptionResult:
        self._state.record(
            "translate",
            operation_id,
            source_locale=source_locale,
            target_locale=target_locale,
            chars=len(text),
        )
        err = self._state.plan.pop_error("translate")
        if err:
            raise err
        rendered = f"[{target_locale} offline preview] {text}"
        return CaptionResult(
            text=rendered,
            model=self.translate_model_name,
            usage=UsageUnits(characters=len(text)),
        )

    def romanize(
        self,
        *,
        text: str,
        source_locale: str,
        operation_id: str,
    ) -> CaptionResult:
        self._state.record(
            "romanize",
            operation_id,
            source_locale=source_locale,
            chars=len(text),
        )
        err = self._state.plan.pop_error("romanize")
        if err:
            raise err
        # Deterministic transliteration placeholder tagged clearly as offline.
        ascii_approx = "".join(ch if ord(ch) < 128 else "" for ch in text).strip()
        rendered = f"[Roman preview] {ascii_approx or text}"
        return CaptionResult(
            text=rendered,
            model=self.translate_model_name,
            usage=UsageUnits(characters=len(text)),
        )


def build_fake_providers(
    plan: FakeFailurePlan | None = None,
    clock: Clock | None = None,
    factory_hook: Callable[[RecordingState], None] | None = None,
) -> tuple[ProviderBundle, RecordingState]:
    state = RecordingState(plan=plan, clock=clock)
    if factory_hook is not None:
        factory_hook(state)
    bundle = ProviderBundle(
        parse=FakeParseAdapter(state),
        prosecutor=FakeProsecutorAdapter(state),
        judge=FakeJudgeAdapter(state),
        speech=FakeSpeechAdapter(state),
        reaction=FakeReactionAdapter(state),
        language=FakeLanguageAdapter(state),
    )
    return bundle, state
