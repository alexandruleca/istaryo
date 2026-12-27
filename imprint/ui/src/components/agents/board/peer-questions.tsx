"use client";

import { useState } from "react";
import { MessageCircleQuestion, Send } from "lucide-react";
import { Timestamp } from "@/components/timestamp";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import type { BoardTask, TaskAsk } from "@/lib/api";
import { who } from "./format";

/** A Task's Peer questions nobody has answered yet (ADR 0664). */
export function openAsks(task: BoardTask): TaskAsk[] {
  return (task.asks ?? []).filter((asked) => !asked.answer);
}

/** The Peer questions waiting on a Task, each with whom it waits for. The person may answer one too, which
 * approves nothing: their own Questions stay in Needs you. Without `onAnswer` they only show. */
export function PeerQuestions({ task, now, refs, onAnswer }: {
  task: BoardTask; now: Date; refs: (text: string) => React.ReactNode; onAnswer?: (text: string, id: string) => Promise<boolean>;
}) {
  const waiting = openAsks(task);
  if (!waiting.length) return null;
  return (
    <ul className="space-y-2" aria-label="Unanswered Peer questions">
      {waiting.map((asked) => <PeerQuestion key={asked.id} asked={asked} task={task} now={now} refs={refs} onAnswer={onAnswer} />)}
    </ul>
  );
}

function PeerQuestion({ asked, task, now, refs, onAnswer }: {
  asked: TaskAsk; task: BoardTask; now: Date; refs: (text: string) => React.ReactNode; onAnswer?: (text: string, id: string) => Promise<boolean>;
}) {
  const [answering, setAnswering] = useState(false);
  const [text, setText] = useState("");
  const owner = asked.to.map((to) => (to === "holder" && task.holder ? `the holder, now ${who(task.holder)}` : to === "holder" ? "the next holder" : to)).join(", ");
  return (
    <li className="rounded-lg border border-border p-2.5 text-sm">
      <p className="flex flex-wrap items-center gap-x-1 text-xs text-muted-foreground">
        <MessageCircleQuestion className="size-3.5 shrink-0" aria-hidden />
        <span className="font-medium text-foreground">{asked.by.kind === "user" ? "You" : who(asked.by)}</span>
        asked {owner}, <Timestamp seconds={asked.at} now={now} />
        {onAnswer && !answering && <Button variant="ghost" size="xs" className="ml-auto" onClick={() => setAnswering(true)}>Answer</Button>}
      </p>
      <p className="mt-1 whitespace-pre-wrap">{refs(asked.text)}</p>
      {onAnswer && answering && (
        <form className="mt-2 grid gap-2" onSubmit={async (e) => { e.preventDefault(); if (await onAnswer(text, asked.id)) setAnswering(false); }}>
          <Textarea aria-label="Answer" value={text} onChange={(e) => setText(e.target.value)} rows={2} autoFocus />
          <div className="flex justify-end gap-1">
            <Button type="button" variant="ghost" size="sm" onClick={() => setAnswering(false)}>Cancel</Button>
            <Button type="submit" size="sm" disabled={!text.trim()}><Send aria-hidden /> Send answer</Button>
          </div>
        </form>
      )}
    </li>
  );
}
