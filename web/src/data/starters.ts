import type { StarterPreview } from "../api.ts";
import { chapters } from "../books.ts";

export const FALLBACK_STARTERS: StarterPreview[] = chapters.map(card=>({
  id:card.id, title:card.title, locale:"en-IN", mode:"fiction", subject:card.subject,
  text:card.text, question:card.question
}));
