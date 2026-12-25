from __future__ import annotations

from typing import Any

from sarvamai import SarvamAI

from book_adalat.domain.entities import Reaction, ReactionResult, UsageUnits
from book_adalat.domain.errors import ProviderError
from book_adalat.providers.sarvam.client import map_sarvam_exception


class SarvamReactionAdapter:
    provider_name = "sarvam"

    def __init__(self, client: SarvamAI, *, model_name: str = "sarvam-prism") -> None:
        self._client = client
        self.model_name = model_name

    def check(
        self,
        *,
        question: str,
        transcript: str,
        operation_id: str,
        timeout_seconds: float = 2.0,
    ) -> ReactionResult:
        state = {"question": question, "defence": transcript}
        questions: dict[str, Any] = {
            "addressed": {
                "type": "noul",
                "instructions": "Does the defence engage the question, regardless of correctness?",
            }
        }
        try:
            response = self._client.decisions.create(
                model=self.model_name,
                state=state,
                questions=questions,
                request_options={
                    "max_retries": 0,
                    "timeout_in_seconds": max(1, round(timeout_seconds)),
                },
            )
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="prism", is_write=True) from exc

        answers = getattr(response, "answers", None) or {}
        entry = answers.get("addressed")
        noul = float(getattr(entry, "noul", 0.0) if entry is not None else 0.0)
        if not (0.0 <= noul <= 1.0):
            raise ProviderError("invalid_output", "Prism returned invalid score.", status_code=502)

        reaction = Reaction.ADDRESSED if noul >= 0.9 else Reaction.UNCERTAIN
        usage_obj = getattr(response, "usage", None)
        input_tokens = int(
            getattr(usage_obj, "input_tokens", 0) or getattr(usage_obj, "prompt_tokens", 0) or 0
        )
        return ReactionResult(
            reaction=reaction,
            score=noul,
            model=self.model_name,
            usage=UsageUnits(input_tokens=input_tokens),
        )
