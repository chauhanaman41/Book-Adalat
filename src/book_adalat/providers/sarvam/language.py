from __future__ import annotations

from sarvamai import SarvamAI

from book_adalat.domain.entities import CaptionResult, UsageUnits
from book_adalat.domain.errors import ProviderError
from book_adalat.providers.sarvam.client import map_sarvam_exception


class SarvamLanguageAdapter:
    provider_name = "sarvam"

    def __init__(self, client: SarvamAI, *, translate_model_name: str = "mayura:v1") -> None:
        self._client = client
        self.translate_model_name = translate_model_name

    def translate(
        self,
        *,
        text: str,
        source_locale: str,
        target_locale: str,
        operation_id: str,
    ) -> CaptionResult:
        try:
            response = self._client.text.translate(
                input=text,
                source_language_code=source_locale,
                target_language_code=target_locale,
                model=self.translate_model_name,
                request_options={"max_retries": 0, "timeout_in_seconds": 20},
            )
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="translate", is_write=True) from exc

        translated = str(getattr(response, "translated_text", "") or "").strip()
        if not translated:
            raise ProviderError(
                "invalid_output", "Translation returned empty text.", status_code=502
            )
        return CaptionResult(
            text=translated,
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
        try:
            response = self._client.text.transliterate(
                input=text,
                source_language_code=source_locale,
                target_language_code="en-IN",
                request_options={"max_retries": 0, "timeout_in_seconds": 20},
            )
        except Exception as exc:
            raise map_sarvam_exception(exc, operation="transliterate", is_write=True) from exc

        transliterated = str(getattr(response, "transliterated_text", "") or "").strip()
        if not transliterated:
            raise ProviderError(
                "invalid_output", "Transliteration returned empty text.", status_code=502
            )
        return CaptionResult(
            text=transliterated,
            model=self.translate_model_name,
            usage=UsageUnits(characters=len(text)),
        )
