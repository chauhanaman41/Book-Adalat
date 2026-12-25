import type { StarterPreview } from "../api.ts";

// Public starter previews only — worked answers are never shipped to the browser.
export const FALLBACK_STARTERS: StarterPreview[] = [
  {
    id: "bus",
    title: "Free Fridays",
    locale: "en-IN",
    mode: "nonfiction",
    subject: null,
    text: "A town made buses free on Fridays. Friday ridership doubled. The same week, a bridge closed to cars.",
    question: "What makes it hard to credit free fares for the whole increase?",
  },
  {
    id: "library",
    title: "Sunday Hours",
    locale: "en-IN",
    mode: "nonfiction",
    subject: null,
    text: "A library asked its weekday visitors about opening on Sundays. Most said they would never come on a Sunday.",
    question: "Whose opinion might change the library’s decision?",
  },
  {
    id: "key",
    title: "Mira’s Promise",
    locale: "en-IN",
    mode: "fiction",
    subject: "Mira",
    text: "Mira promised to keep the garden locked. At dawn she found a lost dog inside. She opened the gate and stayed until its owner came.",
    question: "How could you defend Mira while acknowledging the promise she broke?",
  },
  {
    id: "revision",
    title: "Familiar Steps",
    locale: "en-IN",
    mode: "nonfiction",
    subject: null,
    text: "Dev reread the solution until every step looked familiar. With the book closed, he could not decide where to begin.",
    question: "What could Dev try before deciding he knows the solution?",
  },
  {
    id: "queue",
    title: "Shorter Line",
    locale: "en-IN",
    mode: "nonfiction",
    subject: null,
    text: "The café introduced mobile ordering. The queue at the counter shrank, but customers still waited just as long for their drinks.",
    question: "What improved, and what stayed the same?",
  },
  {
    id: "rain",
    title: "बारिश का पार्क",
    locale: "hi-IN",
    mode: "nonfiction",
    subject: null,
    text: "बारिश के दिन पार्क खाली था। अगले दिन अखबार ने लिखा कि लोगों की अब पार्क में दिलचस्पी नहीं रही।",
    question: "अखबार के निष्कर्ष पर शक क्यों हो सकता है?",
  },
];
