from __future__ import annotations

from book_adalat.config import Settings
from book_adalat.domain.clock import Clock
from book_adalat.providers.sarvam.chat import SarvamJudgeAdapter, SarvamProsecutorAdapter
from book_adalat.providers.sarvam.client import build_sarvam_client
from book_adalat.providers.sarvam.decisions import SarvamReactionAdapter
from book_adalat.providers.sarvam.language import SarvamLanguageAdapter
from book_adalat.providers.sarvam.parse import SarvamParseAdapter
from book_adalat.providers.sarvam.speech import SarvamSpeechAdapter
from book_adalat.services.ports import ProviderBundle


def build_sarvam_providers(settings: Settings, *, clock: Clock) -> ProviderBundle:
    client = build_sarvam_client(api_key=settings.SARVAM_API_KEY)
    return ProviderBundle(
        parse=SarvamParseAdapter(client, model_name=settings.PARSE_MODEL),
        prosecutor=SarvamProsecutorAdapter(client, model_name=settings.PROSECUTOR_MODEL),
        judge=SarvamJudgeAdapter(client, clock=clock, model_name=settings.JUDGE_MODEL),
        speech=SarvamSpeechAdapter(
            client,
            stt_model_name=settings.STT_MODEL,
            tts_model_name=settings.TTS_MODEL,
        ),
        reaction=SarvamReactionAdapter(client, model_name=settings.PRISM_MODEL),
        language=SarvamLanguageAdapter(client, translate_model_name=settings.TRANSLATE_MODEL),
    )
