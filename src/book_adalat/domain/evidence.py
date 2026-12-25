from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Sequence

from book_adalat.domain.entities import EvidenceLine
from book_adalat.domain.errors import ValidationDomainError

MAX_SEGMENT_CHARS = 300
MIN_PASSAGE_CHARS = 40
MAX_PASSAGE_CHARS = 8000
MAX_KEYTERMS = 10

_TAG_RE = re.compile(r"<[^>]+>")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_MARKER_RE = re.compile(r"(^|\n)\s{0,3}(?:#{1,6}\s+|>\s*|[-*+]\s+)")
_MD_INLINE_RE = re.compile(r"(\*\*|__|\*|_|`+)")
_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।॥])\s+")
_WORD_RE = re.compile(r"[\w\u0900-\u097F]+", re.UNICODE)
_NEGATION_TOKENS = frozenset(
    {
        "no",
        "not",
        "never",
        "none",
        "nobody",
        "nothing",
        "neither",
        "nor",
        "without",
        "hardly",
        "only",
        "but",
        "however",
        "although",
        "though",
        "yet",
        "unless",
        "except",
        "नहीं",
        "न",
        "बिना",
        "कोई",
        "सिर्फ",
        "केवल",
        "लेकिन",
        "परंतु",
        "मगर",
        "nahi",
        "nahin",
        "bina",
        "lekin",
        "sirf",
    }
)


def strip_markup(raw: str) -> str:
    """Deterministically strip HTML/Markdown markup and normalize Unicode NFC + line endings."""
    text = html.unescape(raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _TAG_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _MD_MARKER_RE.sub(r"\1", text)
    text = _MD_INLINE_RE.sub("", text)
    text = unicodedata.normalize("NFC", text)
    lines = [_WHITESPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def _split_long_segment(segment: str, limit: int = MAX_SEGMENT_CHARS) -> list[str]:
    if len(segment) <= limit:
        return [segment]
    pieces: list[str] = []
    remaining = segment.strip()
    while len(remaining) > limit:
        cut = remaining.rfind(" ", 0, limit + 1)
        if cut <= 0:
            cut = limit
        piece = remaining[:cut].strip()
        if piece:
            pieces.append(piece)
        remaining = remaining[cut:].strip()
    if remaining:
        pieces.append(remaining)
    return pieces


def segment_evidence(raw_text: str, *, validate_length: bool = True) -> tuple[EvidenceLine, ...]:
    """Clerk segmentation: strip markup, NFC normalize, split on sentence/danda boundaries, number L1..Ln."""
    cleaned = strip_markup(raw_text)
    if validate_length:
        if len(cleaned) < MIN_PASSAGE_CHARS:
            raise ValidationDomainError(
                f"Passage must be at least {MIN_PASSAGE_CHARS} characters after trimming.",
                code="invalid_passage",
                fields=("text",),
            )
        if len(cleaned) > MAX_PASSAGE_CHARS:
            raise ValidationDomainError(
                f"Passage must be at most {MAX_PASSAGE_CHARS} characters after trimming.",
                code="invalid_passage",
                fields=("text",),
            )
    elif not cleaned:
        return ()

    segments: list[str] = []
    for paragraph in cleaned.split("\n"):
        para = paragraph.strip()
        if not para:
            continue
        for sentence in _SENTENCE_SPLIT_RE.split(para):
            sent = sentence.strip()
            if not sent:
                continue
            segments.extend(_split_long_segment(sent, MAX_SEGMENT_CHARS))

    return tuple(EvidenceLine(id=f"L{idx}", text=seg) for idx, seg in enumerate(segments, start=1))


def evidence_map(evidence: Sequence[EvidenceLine]) -> dict[str, str]:
    return {line.id: line.text for line in evidence}


def resolve_quote(evidence: Sequence[EvidenceLine], line_id: str) -> str:
    mapping = evidence_map(evidence)
    if line_id not in mapping:
        raise ValidationDomainError(
            f"Unknown evidence line ID: {line_id}.",
            code="invalid_line_id",
            fields=("line_id",),
        )
    return mapping[line_id]


def ground_keyterms(
    keyterms: Sequence[str],
    evidence: Sequence[EvidenceLine],
    *,
    limit: int = MAX_KEYTERMS,
) -> tuple[str, ...]:
    """Retain only short terms present verbatim (NFC-normalized) in approved evidence."""
    if not evidence or not keyterms:
        return ()
    haystack = unicodedata.normalize("NFC", " ".join(line.text for line in evidence))
    haystack_cf = haystack.casefold()
    kept: list[str] = []
    seen: set[str] = set()
    for raw_term in keyterms:
        term = unicodedata.normalize("NFC", raw_term).strip()
        if not term or len(term) > 60:
            continue
        key = term.casefold()
        if key in seen:
            continue
        if key in haystack_cf:
            seen.add(key)
            kept.append(term)
        if len(kept) >= limit:
            break
    return tuple(kept)


def select_evidence_for_prompt(
    evidence: Sequence[EvidenceLine],
    *,
    chosen_line_id: str | None = None,
    defence: str = "",
    max_total_chars: int | None = None,
) -> tuple[EvidenceLine, ...]:
    """Return full passage by default; if capped, retain chosen line, context, defence matches, and negations."""
    if not evidence:
        return ()
    full_chars = sum(len(line.text) for line in evidence)
    if max_total_chars is None or full_chars <= max_total_chars:
        return tuple(evidence)

    # Preserve order while selecting decisive lines (especially late counterevidence/negations).
    selected_indices: set[int] = set()
    defence_tokens = {tok.casefold() for tok in _WORD_RE.findall(defence) if len(tok) >= 3}

    if chosen_line_id is not None:
        for idx, line in enumerate(evidence):
            if line.id == chosen_line_id:
                selected_indices.add(idx)
                if idx - 1 >= 0:
                    selected_indices.add(idx - 1)
                if idx + 1 < len(evidence):
                    selected_indices.add(idx + 1)

    # Always keep explicit line ID mentions and final line (common counterevidence location).
    selected_indices.add(len(evidence) - 1)
    for idx, line in enumerate(evidence):
        line_tokens = {tok.casefold() for tok in _WORD_RE.findall(line.text)}
        if (
            line.id.casefold() in defence.casefold()
            or bool(line_tokens & defence_tokens)
            or bool(line_tokens & _NEGATION_TOKENS)
        ):
            selected_indices.add(idx)

    # If the selection still exceeds max_total_chars, fall back to full passage rather than dropping negations.
    candidate = tuple(evidence[i] for i in sorted(selected_indices))
    if sum(len(line.text) for line in candidate) > max_total_chars:
        return tuple(evidence)
    return candidate
