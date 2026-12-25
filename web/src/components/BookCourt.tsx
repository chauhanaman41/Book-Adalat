import { useEffect, useRef, useState } from "react";
import { books, chapterLink, chapters, progress, saveProgress } from "../books.ts";
import "./court.css";

export function Gavel() {
  return <svg viewBox="0 0 110 92" width="90" height="78" aria-hidden="true" className="ink-gavel" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
    <path d="M7 79q27-4 61 0l3 7H4z" fill="#f0d6a0"/>
    <path d="M14 77q1-8 5-9h37q5 0 6 9"/>
    <g className="knock" transform="rotate(-25 49 40)">
      <path d="M39 35L98 39q8 6 0 11L38 44z" fill="#f3d29c"/>
      <path d="M27 17h27v44H27z" fill="#c14a43"/><path d="M23 12h36v9H23zM23 56h36v9H23z" fill="#ffe6ac"/>
      <path d="M34 26v24M91 42h5" stroke="#fff4de"/>
    </g>
    <path d="M12 56l-8-5m8-3-3-7M73 17l3-10m4 16 10-4M17 89h37"/>
  </svg>
}

export function BookCourt({startId,setup}:{startId?:string;setup:()=>void}) {
  const [done,setDone]=useState(progress);
  const [position,setPosition]=useState(()=>{
    const requested=chapters.findIndex(c=>c.id===startId);
    if (requested>=0) return requested;
    const last=chapters.find(c=>c.id===done[done.length-1]);
    const sameBook=chapters.findIndex(c=>c.book===last?.book&&!done.includes(c.id));
    return sameBook>=0?sameBook:Math.max(0,chapters.findIndex(c=>!done.includes(c.id)));
  });
  const [hi,setHi]=useState(false);
  const [text,setText]=useState("");
  const [show,setShow]=useState(false);
  const [hint,setHint]=useState(false);
  const [speaking,setSpeaking]=useState("");
  const [notice,setNotice]=useState("");
  const [saved,setSaved]=useState(true);
  const top=useRef<HTMLDivElement>(null);
  const verdict=useRef<HTMLDivElement>(null);
  const playing=useRef<SpeechSynthesisUtterance|null>(null);
  const entry=chapters[position];
  const card=hi?entry.hindi:entry;
  const book=books[entry.book];
  const count=chapters.filter(c=>c.book===entry.book && done.includes(c.id)).length;
  const next=entry.index<2?position+1:chapters.findIndex(c=>c.book!==entry.book&&!done.includes(c.id));

  function stop() {
    if(playing.current) {
      playing.current=null;
      window.speechSynthesis?.cancel();
    }
    setSpeaking("");
  }
  useEffect(()=>()=>{if(playing.current){playing.current=null;window.speechSynthesis?.cancel();}},[]);
  useEffect(()=>{if(show) verdict.current?.focus();},[show]);
  function play(role:string, words:string) {
    stop(); setNotice("");
    if(role===speaking)return;
    if(!window.speechSynthesis){setNotice("Audio is unavailable in this browser. You can read every line below.");return;}
    const line=new SpeechSynthesisUtterance(words);
    line.lang=card.locale;
    line.rate=role==="Judge"?0.88:0.97;
    const voices=speechSynthesis.getVoices().filter(v=>v.lang.startsWith(hi?"hi":"en") && v.localService);
    if(voices.length)line.voice=voices[role==="Judge"?voices.length-1:0];
    playing.current=line;
    line.onend=()=>{if(playing.current===line){setSpeaking("");playing.current=null;}};
    line.onerror=()=>{if(playing.current===line){setNotice("This device could not play that voice. The text is here to read.");setSpeaking("");playing.current=null;}};
    setSpeaking(role);speechSynthesis.speak(line);
  }
  function choose(i:number) {
    stop();setPosition(i);setText("");setShow(false);setHint(false);setNotice("");
    top.current?.scrollIntoView({block:"start"});
  }
  function listen(role:string,words:string) {
    return <button type="button" className="court-listen" onClick={()=>play(role,words)}>{speaking===role?"■ Stop":"▷ Listen"}<span> · {role}</span></button>
  }
  const detail=hi?entry.hint:entry.clue;
  const feedback=text.trim().split(/\s+/).length<5
    ? hi?"एक कारण भी बताइए। कहानी की कौन सी बात आपके जवाब का साथ देती है?":"Try adding a reason. Which detail in the scene backs up your answer?"
    : hi?"अपने तर्क से इस जवाब की तुलना करें। एक अलग राय भी सही हो सकती है।":"Compare your reasoning with this defence. You can disagree if you can point to a detail in the story.";
  return <section className="court-wrap" ref={top} aria-label="Book trial">
    <div className="court-tools">
      <label>On the docket
        <select value={position} onChange={e=>choose(Number(e.target.value))}>
          {books.map((b,i)=><optgroup key={b.id} label={b.title}>{chapters.map((c,j)=>c.book===i&&<option key={c.id} value={j}>{done.includes(c.id)?"✓ ":""}{c.index+1}. {c.title}</option>)}</optgroup>)}
        </select>
      </label>
      <button type="button" className="btn-pill btn-ghost btn-sm" onClick={()=>{stop();setHi(!hi); setShow(false);setNotice("");}}>{hi?"English":"हिन्दी"}</button>
      <div className="court-progress"><progress value={count} max={3}/>{count}/3 trials · {done.length}/6 overall</div>
    </div>
    <div className="court-spread">
      <article className="court-page">
        <div className="eyebrow">Exhibit {entry.index+1} · {book.author}</div>
        <h2 className="display-serif">{entry.title}</h2>
        <p className="book-ref">{book.title} · Chapter {entry.index+1}</p>
        <blockquote>“{entry.quote}”</blockquote>
        <p className="court-story" lang={hi?"hi":"en"}>{card.text}</p>
        <div className="court-line">{listen("Clerk",card.text)}<a href={chapterLink(entry.book,entry.index)} target="_blank" rel="noopener noreferrer">Read full chapter ↗</a></div>
        <p className="court-small">Original line above · Scene retold for this trial</p>
        <div className="ink-note"><Gavel/> <span>What would you<br/>tell the jury?</span></div>
      </article>
      <article className="court-page">
        <div className="court-line"><div className="eyebrow">The Prosecutor</div>{listen("Prosecutor",card.question)}</div>
        <h3 lang={hi?"hi":"en"}>{card.question}</h3>
        <button type="button" className="court-listen" aria-expanded={hint} onClick={()=>setHint(!hint)}>{hint?"Hide clue":"✧ Give me a clue"}</button>
        {hint&&<div className="quote-callout">{detail}</div>}
        <form onSubmit={e=>{
          e.preventDefault();if(!text.trim())return;
          stop();setShow(true);
          const updated=[...done.filter(id=>id!==entry.id),entry.id];setDone(updated);setSaved(saveProgress(updated));
        }}>
          <label htmlFor="plea">{hi?"आपकी दलील":"Your defence"}</label>
          <textarea id="plea" className="wb-textarea" maxLength={1500} value={text}
            onChange={e=>{setText(e.target.value);setShow(false);}}
            placeholder={hi?"मेरे हिसाब से… क्योंकि…":"I think… because…  ·  English, हिन्दी or Hinglish"}/>
          <button className="btn-pill btn-crimson" type="submit" disabled={!text.trim()}>{hi?"फ़ैसला देखें":"Hear the Judge’s view"} →</button>
        </form>
        {!show&&<p className="court-small">Guided self-check · Browser voices · Your answer stays on this page.</p>}
        {show&&<div className="court-verdict" ref={verdict} tabIndex={-1} aria-live="polite">
          <div className="court-line"><strong>✓ Case heard</strong>{listen("Judge",feedback+" "+card.check)}</div>
          <p>{feedback}</p><strong>{hi?"एक संभावित दलील":"One possible defence"}</strong><p>{card.check}</p>
          <p className="court-small">Prepared feedback, no AI score. {saved?"Bookmark saved on this device.":"Bookmark available for this visit only."}</p>
          <strong>Next chapter</strong><p>{entry.next}</p>
          <div className="court-line"><a target="_blank" rel="noopener noreferrer" href={chapterLink(entry.book,entry.index+1)}>Read chapter {entry.index+2} ↗</a>
          {next>=0&&<button className="btn-pill btn-dark btn-sm" onClick={()=>choose(next)}>{entry.index===2?"Next book":"Next trial"} →</button>}</div>
        </div>}
      </article>
    </div>
    {notice&&<p role="status">{notice}</p>}
    <div className="court-tools"><span className="court-small">Only completed chapter IDs are saved in this browser.</span>
    {!!done.length&&<button className="court-listen" onClick={()=>{setDone([]);setSaved(saveProgress([]));choose(0);}}>Reset bookmarks</button>}</div>
    <div className="court-invite"><div><div className="eyebrow">Unlock the spoken court</div><h3>Bring your own book with Sarvam AI</h3>
      <p>On your laptop, Sarvam Vision reads a page photo. Listen to Bulbul, defend aloud with Saaras, and get a personal verdict from Sarvam 105B. Use your own API key in the local setup only.</p></div>
      <button type="button" className="btn-pill btn-dark" onClick={setup}>Set up Sarvam →</button>
    </div>
  </section>;
}
