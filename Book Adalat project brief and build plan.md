# Book Adalat: project brief and build plan

*Team draft · 23 December 2026 · Sarvam Year-End Hackathon, 25–30 December*

## The brief

**Put the book you’re reading on trial.** You photograph a page. An AI prosecutor attacks the author’s argument, you defend it aloud in your own language mix, and a judge rules on what you got right and what you missed. The court then adjourns until you have read further. For fiction, a character stands trial.

- **Problem:** people read, then forget. Defending an idea forces you to recall it, which helps memory more than rereading.
- **For:** students, non-fiction readers and book clubs.
- **Track:** Read More Books or Beta Testers, chosen at submission. For the beta track, add a page where people blind-rate the same lines in Bulbul v4 Pro and Flash.
- **Why it can do well:** it is theatre, so a judge gets it quickly, and a one-click sample case lets them try it with no book.

## One trial, end to end

```
photo of a page
  -> Document AI parse (Sarvam Vision)     Clerk builds the case file
  -> Sarvam 105B Conversations             Prosecutor files a charge, quoting a line
  -> Bulbul v4                             charge is spoken
  -> you hold to talk (under 30 seconds)
  -> Saaras v4, codemix + names from page  your defence as text
  -> Sarvam Prism                          instant gavel reaction
  -> Sarvam 105B with reasoning            Judge: score, missed line, what to read next
  -> Bulbul v4 + saved memory              verdict spoken, appeal date set
```

Suggested stack: a Python FastAPI backend with the `sarvamai` SDK, SQLite for cases and memory, and one web page with a record button. The API key stays on the server.

## Every Sarvam feature: core, add, stretch or skip

Only three products score on the leaderboard. Four are core here, so everything else has to earn its place with judges.

| Feature | Job in Book Adalat | Call |
| --- | --- | --- |
| Document AI Parse (Sarvam Vision) | Reads the photographed page | Core |
| Sarvam 105B and 105B Conversations | Judge, prosecutor, witness | Core |
| Bulbul v4 Flash, or Pro with access | Courtroom voices | Core |
| Saaras v4 (codemix, keyterms) | Hears your defence, catches names | Core |
| Sarvam Prism | Quick check: did you answer the charge? | Add |
| Mayura or Sarvam-Translate | Subtitles in a second language | Add |
| Transliteration and language ID | Roman-script captions, auto-picks the voice language | Add |
| Pronunciation dictionary | Says author and character names correctly | Add |
| Instant Voice Cloning (beta) | “Past you” testifies: your old defence in your own voice, with consent | Stretch |
| Managed Agents (schedules, sub-agents) | A Clerk that reopens cases by itself | Stretch |
| Batch speech-to-text with diarization | Two friends argue opposite sides | Stretch |
| Dictate | Tidy written closing statement for the share card | Stretch |
| Dubbing (beta) | Second-language cut of your demo video | Stretch |
| Voice Agents | A “court is calling” appeal, but it needs telephony | Skip unless all else is done |
| Document Translation, Extract, Split, Classify | Built for files and forms; the trial doesn’t need them | Skip |
| Cowork, Content Studio, Sarvam Code | Workspace and dashboard tools, unlikely to show in a repo scan | Skip |
| GLM, DeepSeek and other third-party models | Not Sarvam’s own, so they may not count | Skip |
| LiveKit, Pipecat, self-hosting | Extra moving parts for little gain in this window | Skip |

## The 2027 trends: what we actually build

The list is IBM’s eight predictions for 2027, grouped under Build, Think and Act. Use that grouping in the README, and claim only what the last column supports.

| Trend | In Book Adalat | Honest claim |
| --- | --- | --- |
| Build: AI-native architecture and agent swarms | Clerk, Prosecutor and Judge roles (plus a Witness from a second book if time), with a small orchestrator passing JSON between them | A few roles, not a swarm |
| Build: agent-native web | An MCP server with `file_case`, `submit_defence` and `get_verdict`, so another AI can hold a trial | Real; do it once the trial works |
| Think: neuro-architected AI | Prism reacts fast (System 1), 105B deliberates (System 2) | A borrowed design pattern, not a new architecture |
| Think: continual learning | Missed points are saved and the next prosecutor goes after them | Memory, not model training |
| Act: long-horizon agents | Appeals after 1, 3 and 7 days with saved state, plus a labelled fast-forward button for the demo | A scheduled workflow |
| Act: scientific discovery | Five friends: defend versus reread, then a recall check next day | A tiny experiment, not proof |
| Agent identity and certification | Each role has a list of allowed actions, only the Judge writes scores, share cards are signed, and the Judge is “certified” by its pass rate on 15 test defences | Real, and an unusual touch |
| Human-AI pairing beyond coding | You can edit the charge or pick another line, and the AI carries on from your change | The core of the product |

## Build notes

- Install `sarvamai` 0.1.52 or later. Use `client.doc_ai`; the older `document_intelligence` calls are deprecated.
- Set model IDs explicitly: `sarvam-105b`, `sarvam-105b-conversations`, `saaras:v4`, `bulbul:v4-flash`, `sarvam-prism`. Get the Pro ID on Discord and keep it in config.
- Document AI runs as a job: submit, poll about every 5 seconds, and show “the clerk is reading”. Parse the sample case in advance.
- Send Bulbul Indian-language text in its native script. Tamil, Telugu and Kannada have only three Flash voices each.
- Prism is more cautious in Indian languages, so use it for the reaction and leave the verdict to 105B.
- Pay-as-you-go limits are 60 requests a minute for 105B and 150 for speech. A 402 error means credits have run out, so keep the live link funded until winners are announced.
- Use public-domain pages in the sample case and demo video.
- If an AI assistant writes your code, connect it to `https://docs.sarvam.ai/_mcp/server` or run `npx skills add sarvamai/skills`, so it uses current APIs.

## Day by day

| Date | Build | Milestone |
| --- | --- | --- |
| Before 25 | Register, get an API key, confirm Pro access, test calls outside the repo |  |
| 25 | Public repo; photo to written charge; post 1 | Started |
| 26 | Voices, spoken defence and a basic verdict; record a clip | Building |
| 27 | Prism reaction, saved misses, appeals; deploy; recall test, part one |  |
| 28 | Subtitles and names; Judge test set; rating page; recall check; send product feedback | Community points |
| 29 | MCP server if stable; README; demo video; post 2; submit | Shipped |
| 30 | Buffer |  |

Commit every day from the 25th to the 29th, send the update form as you go, and tag @SarvamAI and @SarvamForDevs in posts.

If you fall behind, cut stretch items first, then the MCP server, then subtitles. Keep the voice loop, the verdict and the sample case. A solo builder should plan on no stretch items.

## Sources

- [Hackathon page](https://www.sarvam.ai/year-end-hackathon)
- [Sarvam models](https://docs.sarvam.ai/api/getting-started/models)
- [Rate limits](https://docs.sarvam.ai/api/getting-started/rate-limits)
- [Sarvam Prism](https://docs.sarvam.ai/api/token-factory/models/sarvam-prism)
- [Document AI API](https://docs.sarvam.ai/api/api-guides-tutorials/document-ai/overview)
- [Managed Agents](https://docs.sarvam.ai/managed-agents)
- [IBM’s 2027 predictions, as reported by Longbridge](https://longbridge.com/en/news/309441078)
