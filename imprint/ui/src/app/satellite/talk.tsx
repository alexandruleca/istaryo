import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Keyboard, Mic, MicOff, X } from "lucide-react";
import { cn } from "@/lib/utils";

const EchoAvatar = dynamic(() => import("@/components/echo-avatar"), { ssr: false });

/** What Ranyar tells the page of a spoken conversation (Conversation.kt): whose turn it is, the words as they come, a whole
 * question with its number and what Echo itself answered to it, how loud Echo speaks, and the end. */
type Told = {
  token: string; state?: "listening" | "speaking" | "interrupted" | "resting"; words?: string;
  asked?: string; number?: number; said?: string | null; level?: number; ended?: true; error?: string | null;
};

export type TalkPhase = "listening" | "thinking" | "speaking" | "resting";
/** How Echo shows over another app (ADR 0652). */
export type Place = "card" | "stage" | "beside";
/** Hands the next sentences of an answer to Echo's voice. */
export type Say = (text: string, last: boolean) => void;

/** A question and its answer. */
export type Said = { you: string; echo: string };

export type Talk = {
  token: string; phase: TalkPhase; words: string; muted: boolean; look: string; place: Place;
  /** What the window before was about, where this one goes on with it (EchoTalk.kt). */
  last: Said | null;
  /** How loud Echo speaks now, 0 to 1. */
  energy: () => number;
  tap: () => void; mute: () => void; end: () => void;
};

const host = (action: string) => window.prompt("talk", action);

/** A spoken conversation (ADR 0650): Ranyar listens and reads aloud, the page has Chat answer. `answer` gets each
 * question, its number and `say` for its answer; `interrupted` means that the person spoke or tapped meanwhile, and
 * `failed` says why it did not start or ended by itself. */
export function useTalk({ answer, interrupted, failed }: {
  answer: (question: string, said: string | null, say: Say, number: number) => void; interrupted: () => void;
  failed: (why: string) => void;
}): { talk: Talk | null; start: () => boolean } {
  const [on, setOn] = useState<Pick<Talk, "token" | "look" | "place" | "last"> | null>(null);
  const [phase, setPhase] = useState<TalkPhase>("listening");
  const [words, setWords] = useState("");
  const [muted, setMuted] = useState(false);
  const level = useRef(0);
  const energy = useCallback(() => level.current, []);

  const hear = useEffectEvent((told: Told) => {
    if (told.level !== undefined) { level.current = told.level; return; }
    if (told.words !== undefined) return setWords(told.words);
    if (told.asked !== undefined) {
      setWords("");
      setPhase("thinking");
      const number = told.number!;
      return answer(told.asked, told.said ?? null, (text, last) => {
        window.prompt("talk-say", JSON.stringify({ number, text, last }));
      }, number);
    }
    level.current = 0;
    if (told.ended) {
      setOn(null);
      interrupted();
      if (told.error) failed(told.error);
      return;
    }
    if (told.state === "interrupted") interrupted();
    if (told.state) setPhase(told.state === "interrupted" ? "listening" : told.state);
    if (told.state === "listening") setWords("");
  });
  const token = on?.token;
  useEffect(() => {
    if (!token) return;
    const listen = (event: Event) => {
      const { detail } = event as CustomEvent<Told>;
      if (detail.token === token) hear(detail);
    };
    window.addEventListener("ranyar-talk", listen);
    // The page leaves Ask, or another conversation starts: the microphone closes.
    return () => { window.removeEventListener("ranyar-talk", listen); host("end"); };
  }, [token]);

  const start = () => {
    const told = host("start");
    if (!told) { failed("Echo needs Istaryo Ranyar, the Android app."); return false; }
    const { token, error, look, place, last } = JSON.parse(told) as { error?: string } & Partial<Talk>;
    if (!token) { failed(error || "Echo could not listen. Try again."); return false; }
    setPhase("listening");
    setWords("");
    setMuted(false);
    setOn({ token, look: look ?? "echo", place: place ?? "card", last: last ?? null });
    return true;
  };
  const talk = on && {
    ...on, phase, words, muted, energy,
    tap: () => { host("tap"); },
    mute: () => { host(muted ? "unmute" : "mute"); setMuted(!muted); },
    end: () => { setOn(null); interrupted(); },
  };
  return { talk, start };
}

const STATES: Record<TalkPhase, string> = { listening: "Listening", thinking: "Thinking", speaking: "Tap to stop", resting: "Tap to go on" };
const TOOL = "grid size-14 place-items-center rounded-full bg-[#a5d0e31f] outline-none hover:bg-[#a5d0e333] focus-visible:ring-3 focus-visible:ring-[#8bdefe]";

export function talkState({ phase, muted }: Talk) {
  return muted && phase !== "speaking" ? "Microphone off" : STATES[phase];
}

/** Echo itself, which a tap stops while it thinks or speaks. */
export function EchoButton({ talk, className }: { talk: Talk; className?: string }) {
  const { phase } = talk;
  return <button type="button" onClick={talk.tap} aria-label={phase === "speaking" || phase === "thinking" ? "Stop Echo" : "Echo"}
    className={cn("relative outline-none focus-visible:ring-3 focus-visible:ring-[#8bdefe] [&>.echo-canvas]:absolute [&>.echo-canvas]:inset-0", className)}>
    <EchoAvatar phase={phase === "resting" ? "ready" : phase} energy={talk.energy} model={talk.look} compact />
  </button>;
}

/** Echo itself, beside the conversation on a tablet and above it on a phone (layout In Chat of Artifact A-6hk31). */
export function TalkPanel({ talk, type }: { talk: Talk; type: () => void }) {
  const { phase, muted } = talk;
  return <section aria-label="Conversation with Echo" data-phase={phase}
    className="flex h-[46%] min-h-60 shrink-0 flex-col items-center gap-2 rounded-3xl p-3 text-[#e6f0f5] md:h-auto md:w-[42%] md:max-w-[460px]"
    style={{ background: "radial-gradient(90% 60% at 50% 42%, #10232f, #070d12)" }}>
    <EchoButton talk={talk} className="min-h-0 w-full flex-1 rounded-2xl" />
    <p role="status" className="flex items-center gap-2.5 text-sm text-[#9fb2be]"><Wave on={phase === "listening" && !muted} />{talkState(talk)}</p>
    <div className="flex gap-3.5">
      <button type="button" className={TOOL} aria-pressed={muted} aria-label="Mute the microphone" title={muted ? "Turn the microphone on" : "Mute the microphone"}
        onClick={talk.mute}>{muted ? <MicOff className="size-5.5" /> : <Mic className="size-5.5" />}</button>
      <button type="button" className={TOOL} aria-label="Type instead" title="Type instead" onClick={type}><Keyboard className="size-5.5" /></button>
      <button type="button" className={TOOL} aria-label="End the conversation" title="End the conversation" onClick={talk.end}><X className="size-5.5" /></button>
    </div>
  </section>;
}

/** Seven bars that move while the microphone is open. */
export function Wave({ on }: { on: boolean }) {
  return <span aria-hidden className="inline-flex h-5 items-center gap-[3px]">{[0, 1, 2, 3, 4, 5, 6].map(i =>
    <i key={i} className={cn("h-1 w-[3px] rounded-full bg-[#9fb2be]", on && "animate-[talk-wave_.7s_ease-in-out_infinite_alternate] bg-[#8bdefe] motion-reduce:animate-none")}
      style={{ animationDelay: `${-i * 137 % 700}ms` }} />)}</span>;
}
