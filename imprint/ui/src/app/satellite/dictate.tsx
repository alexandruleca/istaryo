"use client";

import { useEffect, useRef, useState } from "react";
import { Mic, Square } from "lucide-react";
import { toast } from "sonner";
import { insertAtCaret, useStartingPoint, useStopWhenHidden, type DictateProps } from "@/components/dictate";
import { Button } from "@/components/ui/button";

/** What Ranyar tells the page about its dictation (Dictation.kt): the microphone is open, a phrase, or the end. */
type Heard = { token: string; listening?: true; text?: string; ended?: true; error?: string | null };

/** Dictate through Android's speech recognizer, like a voice recorder (ADR 0628): it listens through pauses until
 * Stop, and writes each phrase at the cursor. The host answers the `dictate` prompt at once with a token and sends
 * what it hears under it, so the page stays usable. */
export function AndroidDictate({ field, compact = false, onActive, buttonClassName }: DictateProps) {
  const [phase, setPhase] = useState<"idle" | "starting" | "listening" | "finishing">("idle");
  const [problem, setProblem] = useState("");
  const session = useRef<{ stop: () => void; leave: () => void } | null>(null);
  const active = phase !== "idle";
  useEffect(() => () => session.current?.leave(), []);
  useEffect(() => {
    onActive?.(active);
    return () => onActive?.(false);
  }, [active, onActive]);
  useStopWhenHidden(field, phase === "starting" || phase === "listening", stop);
  const begin = useStartingPoint(field);

  // A message box has no room for a sentence beside its buttons.
  function tell(text: string) {
    if (compact) toast.error(text);
    else setProblem(text);
  }

  function start() {
    setProblem("");
    const token = window.prompt("dictate", "");
    if (!token) return tell("Dictation needs Istaryo Ranyar, the Android app.");
    const hear = (event: Event) => {
      const { detail } = event as CustomEvent<Heard>;
      if (detail.token !== token) return;
      if (detail.listening) setPhase(now => now === "starting" ? "listening" : now);
      if (detail.text && !insertAtCaret(field, detail.text)) {
        tell(`This box takes no words now. Not written: “${detail.text}”`);
        stop();
      }
      if (!detail.ended) return;
      window.removeEventListener("ranyar-dictation", hear);
      session.current = null;
      setPhase("idle");
      if (detail.error) tell(detail.error);
    };
    window.addEventListener("ranyar-dictation", hear);
    const quit = () => { window.prompt("stop-dictation", token); };
    session.current = { stop: quit, leave: () => { window.removeEventListener("ranyar-dictation", hear); quit(); } };
    begin();
    setPhase("starting");
  }

  function stop() {
    if (!session.current) return;
    setPhase("finishing");
    session.current.stop();
  }

  const label = active ? "Stop dictation" : "Start dictation";
  return <div className="flex min-w-0 flex-wrap items-center justify-center gap-1.5 text-xs text-muted-foreground">
    {active && <span role="status" className={compact ? "sr-only" : undefined}>
      {phase === "starting" ? "Starting…" : phase === "listening" ? "Listening…" : "Writing the last words…"}</span>}
    {problem && <span role="alert" className="text-balance">{problem}</span>}
    <Button type="button" aria-label={label} title={label} disabled={phase === "finishing"}
      // Red once the microphone is open: what is said before that is lost.
      variant={phase === "listening" ? "destructive" : compact ? "ghost" : "default"} size={compact ? "icon" : "icon-lg"}
      className={buttonClassName ?? "size-12 rounded-full shadow-sm"} onClick={active ? stop : start}>
      {active ? <Square className="size-3.5 fill-current" /> : <Mic className="size-5" />}
    </Button>
  </div>;
}
