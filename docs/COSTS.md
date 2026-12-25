# Sarvam credit plan and cost estimate

**Documentation only, 23 December 2026.** Inspection found placeholders under src/book_adalat, six starter cards and a local comparison exercise. No implemented paid path, provider usage records or benchmark results exist here. The before column models the previous handoff, including its existing free CLI, prepared questions and stored per-case replay. The after column models [the revised contract](CREDIT_POLICY.md). No API calls, credits spent or measured financial savings in this review.

## Published pay-as-you-go rates

Sarvam’s [rate card and credit FAQ](https://www.sarvam.ai/api-pricing) equate one purchased credit with ₹1. Use list prices before discounts, promotional credits, taxes or infrastructure. Recheck before live use. The supplied preview host was inaccessible during review.

| Operation | Billing basis | Rate in INR |
|---|---|---:|
| [105B and Conversations](https://docs.sarvam.ai/api/token-factory/models/sarvam-105b) | million uncached input / cached input / output tokens | 10 / 0.25 / 25 |
| [Prism](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism) | million input / output tokens | 4 / 0 |
| [Bulbul v4 Flash](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/overview) | 1,000 synthesized text characters | 2 |
| [Saaras REST](https://docs.sarvam.ai/api/speech-to-text/faq) | minute, round each clip up to whole seconds, minimum one second | 0.49 |
| Translate or transliterate | 1,000 characters per operation | 2 |
| [Document AI Parse](https://docs.sarvam.ai/doc-ai/parse/overview) | page | 0.50 |

105B rates are introductory through the end of 2026. Expire this price version at 2027-01-01 UTC or earlier on a rate change. No assumed free calls for language ID or other unpriced operations. Verify rates before enabling. Confirm character metering against billing for Hindi combining marks.

Chat cost = (10 × uncached input + 0.25 × verified cached input + 25 × completion) / 1,000,000. Subtract provider-reported cached input from total input once. [Reasoning is billed as completion](https://docs.sarvam.ai/api/token-factory/chat-completions). Count it once, including truncated generations. An application cache hit avoids the request entirely. Conversations has the same unit rate, so savings require fewer tokens or calls.

## Reproducible example per 100 exercises

Keep the same user choices on both sides. Twenty offline self-checks, 30 prepared cases with personalized grading, 20 personal notes, 20 pasted passages and 10 one-page photos. Use fresh private series for each case. All 80 personalized cases receive one verdict. Twelve include a 20-second spoken defence. Four request 250-character translations. No Prism, language detection, transliteration, provider prefix discounts, retries or failed calls. All token figures are assumed averages including instructions and schema, not caps or measured usage.

| Feature | Previous plan | Playback on demand | After validated token reductions |
|---|---:|---:|---:|
| Offline and prepared questions | ₹0 | ₹0 | ₹0 |
| 50 generated challenges | ₹0.75 | ₹0.75 | ₹0.45 |
| 80 personalized verdicts | ₹3.04 | ₹3.04 | ₹1.42 |
| Bulbul | ₹24.00 | ₹4.80 | ₹4.80 |
| Saaras, 240 seconds | ₹1.96 | ₹1.96 | ₹1.96 |
| Parse, 10 pages | ₹5.00 | ₹5.00 | ₹5.00 |
| Translation, 1,000 characters | ₹2.00 | ₹2.00 | ₹2.00 |
| **Total for 100 exercises** | **₹36.75** | **₹17.55** | **₹15.63** |

**Plan around ₹17.55 for this mix**, a projected saving of ₹19.20 (52.2%). This assumes zero cross-case cache hits and unchanged grading. Reserve against upper bounds per request, never these averages.

- Speech generation falls from 60 automatic clips across the 30 standard cases to 12 distinct requested clips, each averaging 200 characters. All 12 are from those standard cases. Same-case replay was already free.
- Challenge prompts average 1,200 input and 120 output tokens initially. The candidate uses 600 input and 120 output.
- The reference Judge averages 1,800 input, 200 visible and 600 reasoning tokens per verdict. The candidate averages 900 input and 200 visible on all 80, plus 600 reasoning tokens on 20. This split illustrates the arithmetic. Routing requires the [paired quality gate](QUALITY.md#paired-quality-gate-before-changing-the-judge).
- At these rates an offline exercise costs ₹0. A candidate personalized starter verdict without reasoning costs ₹0.014. Add ₹0.015 for 600 reasoning tokens or ₹0.40 for a 200-character playback miss.

### Sensitivity to playback and reuse

If all 60 clips are requested and there are no hits, the candidate costs ₹34.83. With unchanged prompts and reasoning it costs the original ₹36.75.

The earlier **₹14.74** estimate represents a different, optimistic warm-cache workload. Starting from ₹15.63, replace 10 fresh challenge generations with eligible exact hits (save ₹0.09) and two syntheses with eligible hits (save ₹0.80). That saves ₹22.01 (59.9%) versus the baseline. This assumes prior warm-up outside the batch and repeat inputs in an authorized scope. It cannot be assumed across fresh private series. Never broaden cache access to achieve this figure.

## Measurement after separate authorization

Freeze the synthetic workload, rates, model IDs, prompt hashes, locale mix and run cap. Run baseline and candidate in separate isolated test namespaces. Record cold and warm cache passes separately. Match delivered outcomes and include errors, abandoned requests, repairs and retries. Sum billed units by feature, compare isolated dashboard debits with the ledger and explain any discrepancy. Report attempts, hit rates, total credits, cost per completed personalized verdict, cost per exercise including offline count, latency p50/p95 and rubric results. Never report a skipped assessment as a cheaper verdict. Keep projected, observed-unit estimates and confirmed billing in separate columns. No live or Gemini measurements have been authorized.
