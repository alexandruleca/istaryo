"use client";

import { useEffect, useEffectEvent, useRef, useState, type RefObject } from "react";
import { Keyboard, Lock, Mic, MicOff, X } from "lucide-react";
import { aloud, spoken } from "../sentences";
import { EchoButton, talkState, useTalk, Wave, type Said, type Talk } from "../talk";
import "./echo.css";

type Turn = Said & { locked?: boolean };
/** A line of Chat's answer to question `number`, or its end (EchoAnswers.kt). */
type Told = { number: number; line?: string; done?: true; error?: string | null };

const LOCKED = "That needs your PIN. Lights, heating and timers work without it.";
const FAILED_MS = 6000;
const native = (message: string, value = "") => window.prompt(message, value);

/** Echo over the app in use (ADR 0652): a card, a stage or the corner beside it. This page comes out of the APK, and
 * knows no address and no credential: EchoSession.kt listens, checks the PIN and asks Chat. */
export default function EchoOverApps() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [problem, setProblem] = useState("");
  const answering = useRef<{ number: number; reading: ReturnType<typeof aloud> } | null>(null);
  const latest = (change: (turn: Turn) => Turn) => setTurns(all => [...all.slice(0, -1), change(all[all.length - 1])]);

  const { talk, start } = useTalk({
    failed: setProblem,
    interrupted: () => {
      if (answering.current) native("echo-stop");
      answering.current = null;
    },
    answer: (you, said, say, number) => {
      // Asked once more after the PIN, a question keeps its place.
      setTurns(all => [...(all.at(-1)?.locked && all.at(-1)!.you === you ? all.slice(0, -1) : all), { you, echo: said ?? "" }]);
      if (said) return say(said, true);
      if (native("echo-ask", JSON.stringify({ number, question: you })) === "locked") {
        latest(turn => ({ ...turn, echo: LOCKED, locked: true }));
        return say(LOCKED, true);
      }
      answering.current = { number, reading: aloud(say) };
    },
  });
  const hear = useEffectEvent(({ number, line, done, error }: Told) => {
    const now = answering.current;
    if (now?.number !== number) return;
    const event = line ? JSON.parse(line) as { type: string; text?: string; error?: string } : null;
    const trouble = event?.error || error;
    if (event?.type === "token") {
      now.reading.more(event.text!);
      latest(turn => ({ ...turn, echo: turn.echo + event.text }));
    }
    if (trouble) latest(turn => ({ ...turn, echo: [turn.echo, trouble].filter(Boolean).join(" ") }));
    if (!trouble && !done) return;
    answering.current = null;
    now.reading.end(trouble ?? "");
  });
  useEffect(() => {
    const listen = (event: Event) => hear((event as CustomEvent<Told>).detail);
    window.addEventListener("ranyar-answer", listen);
    return () => window.removeEventListener("ranyar-answer", listen);
  }, []);

  // It listens as soon as it shows, and the window closes with the conversation.
  const begin = useEffectEvent(() => { start(); });
  useEffect(() => begin(), []);
  const began = useRef(false);
  const token = talk?.token;
  useEffect(() => {
    if (token) began.current = true;
    else if (began.current && !problem) native("echo-close");
  }, [token, problem]);
  useEffect(() => {
    if (!problem) return;
    const timer = setTimeout(() => native("echo-close"), FAILED_MS);
    return () => clearTimeout(timer);
  }, [problem]);
  const locked = turns.at(-1)?.locked === true;
  const resting = talk?.phase === "resting";
  // Nobody speaks. A question that waits for the PIN gives the person longer.
  useEffect(() => {
    if (!resting) return;
    const timer = setTimeout(() => native("echo-close"), locked ? 30_000 : 0);
    return () => clearTimeout(timer);
  }, [resting, locked]);

  if (problem) return <div className="echo-over" data-place="card"><section className="panel"><p role="alert" className="echo">{problem}</p></section></div>;
  return talk ? <Overlay talk={talk} turns={talk.last ? [talk.last, ...turns] : turns} locked={locked} /> : <div className="echo-over" />;
}

function Overlay({ talk, turns, locked }: { talk: Talk; turns: Turn[]; locked: boolean }) {
  const { phase, words, muted, place } = talk;
  const box = useRef<HTMLDivElement>(null);
  useCovered(box, place === "beside");
  const last = turns.at(-1);
  // What is being said now, else the question that was answered last.
  const you = words || last?.you;
  const echo = words ? "" : spoken(last?.echo ?? "");
  // Said in the window before this one.
  const old = !words && !!last && last === talk.last ? " old" : "";
  const bubble = { "data-covers": place === "beside" || undefined };
  const before = place === "beside" ? words ? last : turns.at(-2) : undefined;
  const above = before && !before.locked && <>
    <p className="you old" {...bubble}>{before.you}</p><p className="echo old" {...bubble}>{spoken(before.echo)}</p>
  </>;
  const said = <>
    {above}
    {you && <p className={"you" + old} {...bubble}><span className="sr-only">You said: </span>{you}</p>}
    {phase === "thinking" && !echo ? <p className="echo" {...bubble}><span className="dots" aria-label="Echo is thinking"><i /><i /><i /></span></p>
      : echo && <p className={"echo" + old} {...bubble}>{echo}</p>}
    {locked && !words && <button type="button" className="pin" {...bubble} onClick={() => native("echo-unlock")}><Lock aria-hidden />Enter PIN</button>}
  </>;
  const state = <span role="status" className="state"><Wave on={phase === "listening" && !muted} />{talkState(talk)}</span>;
  const tools = <span className="buttons">
    <button type="button" aria-pressed={muted} aria-label="Mute the microphone" onClick={talk.mute}>{muted ? <MicOff /> : <Mic />}</button>
    <button type="button" aria-label="Type in Ranyar instead" onClick={() => native("echo-type")}><Keyboard /></button>
    <button type="button" aria-label="Close Echo" onClick={talk.end}><X /></button>
  </span>;
  if (place === "beside") return <div ref={box} className="echo-over" data-place={place} data-phase={phase}>
    <div className="words" aria-live="polite">{said}</div>
    <div className="corner" data-covers><EchoButton talk={talk} className="avatar" />{state}{tools}</div>
  </div>;
  const inside = <><EchoButton talk={talk} className="avatar" /><div className="words" aria-live="polite">{said}</div><div className="tools">{state}{tools}</div></>;
  // A tap beside it closes Echo, as it closes a dialog.
  return <div ref={box} className="echo-over" data-place={place} data-phase={phase} onClick={event => { if (event.target === event.currentTarget) talk.end(); }}>
    {place === "card" ? <section className="panel">{inside}</section> : inside}
  </div>;
}

/** Tells Android which parts of the window show something: everything else belongs to the app under it. */
function useCovered(box: RefObject<HTMLElement | null>, on: boolean) {
  const told = useRef("");
  useEffect(() => {
    const root = box.current;
    if (!on || !root) return;
    const tell = () => {
      const scale = devicePixelRatio * (visualViewport?.scale ?? 1);
      const areas = JSON.stringify([...root.querySelectorAll("[data-covers]")].map(part => {
        const { left, top, right, bottom } = part.getBoundingClientRect();
        return [left, top, right, bottom].map(side => Math.round(side * scale));
      }));
      if (areas !== told.current) native("echo-area", told.current = areas);
    };
    tell();
    const sizes = new ResizeObserver(tell);
    sizes.observe(root);
    root.addEventListener("animationend", tell);
    return () => { sizes.disconnect(); root.removeEventListener("animationend", tell); };
  });
}

