import cards from "../../samples/quick.json";
export const books = [
  {title:"Alice’s Adventures in Wonderland", author:"Lewis Carroll", id:"11"},
  {title:"The Wonderful Wizard of Oz", author:"L. Frank Baum", id:"55"},
];
const notes = [
  {
    "title": "Down the Rabbit-Hole",
    "book": 0,
    "index": 0,
    "quote": "burning with curiosity",
    "clue": "She takes speech in stride. The watch is what makes her get up.",
    "next": "When Alice changes size, watch what she loses control of first.",
    "hint": "बोलने और घड़ी निकालने पर उसकी प्रतिक्रिया की तुलना करो।"
  },
  {
    "title": "The Pool of Tears",
    "book": 0,
    "index": 1,
    "quote": "the pool of tears which she had wept",
    "clue": "Compare the depth of the water with her two very different sizes.",
    "next": "Look for a race where nobody can agree when to stop.",
    "hint": "दोनों बार उसका कद कितना था?"
  },
  {
    "title": "A Caucus-Race and a Long Tale",
    "book": 0,
    "index": 2,
    "quote": "Everybody has won, and all must have prizes.",
    "clue": "There was no common start, but everyone reached the same practical goal.",
    "next": "Read chapter IV, The Rabbit Sends in a Little Bill. Who mistakes Alice for someone else?",
    "hint": "दौड़ का असली मकसद क्या था?"
  },
  {
    "title": "The Cyclone",
    "book": 1,
    "index": 0,
    "quote": "It was Toto that made Dorothy laugh",
    "clue": "Look back at the one thing that still makes Dorothy laugh.",
    "next": "See how the people of Oz interpret Dorothy’s arrival.",
    "hint": "डोरोथी की खुशी किससे जुड़ी थी?"
  },
  {
    "title": "The Council with the Munchkins",
    "book": 1,
    "index": 1,
    "quote": "setting our people free from bondage",
    "clue": "Separate the result of the landing from Dorothy’s intention.",
    "next": "On the yellow brick road, notice who asks for a brain.",
    "hint": "इरादा और नतीजा अलग रखो।"
  },
  {
    "title": "How Dorothy Saved the Scarecrow",
    "book": 1,
    "index": 2,
    "quote": "lifted the figure off the pole",
    "clue": "Who figured out how to get him down?",
    "next": "Read chapter IV, The Road Through the Forest. What can a body made of straw survive?",
    "hint": "उपाय किसने बताया?"
  }
];
export const chapters = notes.map((n,i)=>({...n,...cards[i],hindi:cards[i+notes.length]}));
export function chapterLink(book:number, index:number) {
  const id = books[book].id;
  return "https://www.gutenberg.org/files/"+id+"/"+id+"-h/"+id+"-h.htm#chap"+String(index+1).padStart(2,"0");
}
const key = "adalat.books.v1";
export function progress(): string[] {
  try {
    const ids = JSON.parse(localStorage.getItem(key) || "[]");
    if (!Array.isArray(ids)) return [];
    return [...new Set(ids.filter(id=>chapters.some(c=>c.id===id)))];
  } catch {return [];}
}
export function saveProgress(ids:string[]) {
  try { localStorage.setItem(key, JSON.stringify(ids)); return true; } catch {return false;}
}
export const localRoom = ["localhost","127.0.0.1","[::1]"].includes(location.hostname) || Boolean(import.meta.env.VITE_API_BASE_URL);
