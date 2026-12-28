"use client";

import { Fragment, useRef, useState } from "react";
import Link from "next/link";
import { Check, ChevronRight, CircleAlert, Copy, History, Info, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { copyText } from "@/components/agents/board/links";
import { WorkspaceCopyCard } from "@/components/agents/workspace-copy";
import { Alert, AlertAction, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Markdown } from "@/components/markdown";
import { Timestamp } from "@/components/timestamp";
import type { ChatSummary } from "@/lib/types";
import { cn } from "@/lib/utils";
import { TurnAttachments } from "./attach";
import { QuestionCard } from "./question-card";
import { useSelectedIn } from "./selection";
import { SetupProgress } from "./setup-progress";
import { ActionRow, ToolRun, ToolStepRow } from "./tool-row";
import { groupSteps, toolRunning } from "./tool-runs";
import type { AssistantTurn, MarkTurn, Setup, Turn, UserTurn } from "./types";

export type Answer = (id: string, answer: string) => Promise<void>;

const setupRunning = (setup?: Setup) =>
  !!setup && [setup.download, setup.load].some((step) => step && !step.done);

/** The reply's text, for copying. */
export function replyText(turn: AssistantTurn): string {
  return turn.steps.flatMap((step) => (step.kind === "text" ? [step.text.trim()] : [])).join("\n\n");
}

/** The copies this reply asked the person to approve, once each. */
function askedCopies(turn: AssistantTurn): string[] {
  return [...new Set(turn.steps.flatMap((step) => {
    const asked = step.kind === "tool" && step.name === "workspace_copy" && step.args?.action === "ask" && /^Asked .*?\b(W-[0-9a-f]{12})\b/.exec(step.result ?? "");
    return asked ? [asked[1]] : [];
  }))];
}

function ThinkingIndicator() {
  return (
    <div className="flex items-center gap-1.5 py-1" role="status" aria-label="Thinking">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="block size-1.5 rounded-full bg-muted-foreground"
          style={{ animation: "thinking-dot 1.4s ease-in-out infinite", animationDelay: `${i * 0.2}s` }}
        />
      ))}
    </div>
  );
}

function CopyButton({ text, what, className }: { text: string; what: "reply" | "message"; className?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            variant="ghost"
            size="icon-xs"
            // A full touch target that takes the room of its line: the gaps around it carry the rest.
            className={cn("pointer-coarse:-my-2.5 pointer-coarse:size-11", className)}
            aria-label={copied ? "Copied" : `Copy ${what}`}
            onClick={() => {
              copyText(text).then(() => {
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }, () => toast.error(`Could not copy the ${what}`, { description: "Select it and copy it instead." }));
            }}
          />
        }
      >
        {copied ? <Check /> : <Copy />}
      </TooltipTrigger>
      <TooltipContent>{copied ? "Copied" : "Copy"}</TooltipContent>
    </Tooltip>
  );
}

/** Some of a reply's words. While part of them is selected they stay as they are, and what is written meanwhile waits
 * until the selection goes: React writes a text that grows whole, which would drop the selection. Other words in
 * their place, such as another chat's, show at once. */
function Words({ text, writing }: { text: string; writing: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [held, setHeld] = useState(text);
  const holds = useSelectedIn(box) && text.startsWith(held);
  if (!holds && held !== text) setHeld(text);
  const shown = holds ? held : text;
  return (
    <>
      {/* The cursor follows the last words while they are written. */}
      <div ref={box} data-cursor={writing ? "" : undefined}>
        <Markdown text={shown} className="leading-relaxed break-words" />
      </div>
      {shown !== text && (
        <p role="status" className="mt-1 text-xs text-muted-foreground">More was written. It shows once nothing here is selected.</p>
      )}
    </>
  );
}

/** A reply as plain text, like a document: Markdown, its tool calls as quiet
 * rows between the paragraphs (a long run of them folded into one), a question
 * as a card, a cursor while it is written. */
function Reply({ turn, last, now, onRetry, onAnswer }: {
  turn: AssistantTurn; last: boolean; now?: Date; onRetry?: () => void; onAnswer?: Answer;
}) {
  const lastStep = turn.steps[turn.steps.length - 1];
  // Between tool calls, and once a question is answered, the model is still
  // working, with nothing on screen.
  const thinking = turn.streaming && !turn.error && !setupRunning(turn.setup)
    && (!lastStep || (lastStep.kind === "tool" && !toolRunning(lastStep))
      || (lastStep.kind === "action" && lastStep.state !== "running")
      || (lastStep.kind === "question" && lastStep.answer !== undefined));
  const text = replyText(turn);
  const Shell = turn.label === null ? "div" : "article";
  // What the reply shows, top to bottom. Tool calls in a row sit close
  // together; text, cards and notes get room.
  const blocks: { row?: boolean; key: string | number; node: React.ReactNode }[] = [];
  if (turn.source) blocks.push({ key: "source", node: <p className="text-xs text-muted-foreground">{turn.source}</p> });
  if (turn.setup) blocks.push({ key: "setup", node: <SetupProgress setup={turn.setup} /> });
  if (turn.notice) {
    blocks.push({ key: "notice", node: (
      <Alert role="status">
        <Info />
        <AlertTitle>{turn.noticeTitle ?? "Chatting without tools"}</AlertTitle>
        <AlertDescription>
          {turn.notice} <Link href="/settings/#settings-chat" className="underline underline-offset-2">Open chat settings</Link>
        </AlertDescription>
      </Alert>
    ) });
  }
  // Three or more tool calls in a row fold into one row; while the reply may
  // still grow, the newest call shows under it.
  groupSteps(turn.steps, { live: turn.streaming || last }).forEach((part) => {
    if (part.kind === "run") {
      blocks.push({ key: part.key, row: true, node: <ToolRun run={part} now={now} /> });
      return;
    }
    const { step, index: i } = part;
    if (step.kind === "text") {
      blocks.push({ key: i, node: <Words text={step.text} writing={turn.streaming && step === lastStep} /> });
    } else if (step.kind === "question") {
      blocks.push({ key: step.id, node: <QuestionCard step={step} live={turn.streaming && last} onAnswer={onAnswer} /> });
    } else if (step.kind === "action") {
      blocks.push({ key: step.id ?? i, row: true, node: <ActionRow step={step} now={now} /> });
    } else {
      blocks.push({ key: i, row: true, node: <ToolStepRow step={step} /> });
    }
  });
  // A copy to another workspace the reply asked for is decided under it (ADR 0678).
  for (const id of askedCopies(turn)) blocks.push({ key: id, node: <WorkspaceCopyCard id={id} /> });
  if (turn.streaming && turn.analysis) blocks.push({ key: "analysis", node: <p role="status" className="text-xs text-muted-foreground">{turn.analysis}</p> });
  if (thinking && !turn.analysis) blocks.push({ key: "thinking", node: <ThinkingIndicator /> });
  if (turn.stopped) blocks.push({ key: "stopped", node: <p className="text-xs text-muted-foreground">Stopped</p> });
  if (turn.note) {
    blocks.push({ key: "note", node: (
      <p role="note" className="flex items-start gap-1.5 text-xs text-muted-foreground"><Info className="mt-px size-3.5 shrink-0" aria-hidden />{turn.note}</p>
    ) });
  }
  if (turn.error) {
    blocks.push({ key: "error", node: (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>The reply failed</AlertTitle>
        <AlertDescription className="font-mono text-xs whitespace-pre-wrap">{turn.error}</AlertDescription>
        {last && onRetry && (
          <AlertAction>
            <Button variant="outline" size="xs" className="pointer-coarse:h-11 pointer-coarse:px-3" onClick={onRetry}><RotateCcw /> Retry</Button>
          </AlertAction>
        )}
      </Alert>
    ) });
  }
  const copy = turn.copy !== false && !!text;
  if (!turn.streaming && (copy || (turn.at && now))) {
    blocks.push({ key: "actions", node: (
      <div className={cn("flex items-center gap-1 transition-opacity",
        !last && copy && "opacity-0 focus-within:opacity-100 group-hover/reply:opacity-100 pointer-coarse:opacity-100")}>
        {copy && <CopyButton text={text} what="reply" className="pointer-coarse:-ml-3.5" />}
        {turn.at && now && <Timestamp seconds={turn.at} now={now} className="text-[11px] text-muted-foreground" />}
      </div>
    ) });
  }
  return (
    <Shell aria-label={turn.label === null ? undefined : turn.label ?? "Istaryo's reply"} className="group/reply min-w-0 text-sm">
      {blocks.map((block, i) => (
        <div key={block.key} className={i === 0 ? undefined : block.row && blocks[i - 1].row ? "mt-1" : "mt-3"}>{block.node}</div>
      ))}
    </Shell>
  );
}

/** The person's words: a bubble on the right, the files sent with them above
 * it, and how far it got beneath. */
function UserBubble({ turn, now }: { turn: UserTurn; now?: Date }) {
  const Shell = turn.label ? "article" : "div";
  const meta = (turn.meta || (turn.at && now)) && (
    <p className="max-w-[85%] px-2 text-right text-[11px] text-muted-foreground">
      {turn.meta}
      {turn.meta && turn.at && now && " · "}
      {turn.at && now && <Timestamp seconds={turn.at} now={now} />}
    </p>
  );
  return (
    <Shell aria-label={turn.label} className="flex min-w-0 flex-col items-end gap-1">
      {!!turn.attachments?.length && <TurnAttachments attachments={turn.attachments} />}
      {(turn.text || !turn.attachments?.length) && (
        <div className="max-w-[85%] rounded-3xl bg-muted px-4 py-2.5 text-sm whitespace-pre-wrap break-words">{turn.text}</div>
      )}
      {turn.copy && turn.text ? <div className="flex max-w-full items-center">{meta}<CopyButton text={turn.text} what="message" /></div> : meta}
    </Shell>
  );
}

function Mark({ turn, now }: { turn: MarkTurn; now?: Date }) {
  const when = turn.at && now ? <Timestamp seconds={turn.at} now={now} className="text-[11px] text-muted-foreground" /> : null;
  if (turn.kind === "divider") {
    return (
      <div role="separator" aria-label={turn.text}
        className={cn("flex items-center gap-2 text-[11px] text-muted-foreground", turn.tone === "error" && "text-destructive")}>
        <span className="h-px flex-1 bg-border" aria-hidden />
        <span className="flex shrink-0 items-center gap-1">
          {turn.tone === "error" && <CircleAlert className="size-3" aria-hidden />}{turn.text} {when}
        </span>
        <span className="h-px flex-1 bg-border" aria-hidden />
      </div>
    );
  }
  if (turn.kind === "event") {
    return (
      <p className={cn("flex min-w-0 items-center gap-1.5 text-[11px] text-muted-foreground",
        turn.tone === "warning" && "text-amber-700 dark:text-amber-300")}>
        <span className="shrink-0">{turn.text}</span>
        {turn.detail && <span className="min-w-0 truncate font-mono">{turn.detail}</span>}
        {when && <span className="ml-auto shrink-0">{when}</span>}
      </p>
    );
  }
  return (
    <p role={turn.tone === "error" ? "alert" : undefined} className={cn("flex items-start gap-1.5 rounded-xl bg-muted/60 px-3 py-2 text-xs",
      turn.tone === "error" && "bg-destructive/10 text-destructive")}>
      {turn.tone === "error" && <CircleAlert className="mt-0.5 size-3 shrink-0" aria-hidden />}
      <span className="min-w-0 break-words whitespace-pre-wrap">{turn.text}</span>
    </p>
  );
}

/** Where the summarized part of a chat ends: a quiet rule whose label opens
 * the summary Imprint now reads in place of the exchanges above (ADR 0141). */
function SummaryDivider({ summary }: { summary: ChatSummary }) {
  const above = summary.exchanges === 1
    ? "the exchange above, which no longer fits"
    : `the ${summary.exchanges} exchanges above, which no longer fit`;
  return (
    <Collapsible>
      <div className="flex items-center gap-3 text-xs text-muted-foreground">
        <span className="h-px flex-1 bg-border" aria-hidden />
        <CollapsibleTrigger className="group/summary flex items-center gap-1.5 rounded-md outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 pointer-coarse:min-h-11">
          <History className="size-3.5 shrink-0" aria-hidden />
          <span>Summary of earlier conversation</span>
          <ChevronRight className="size-3.5 shrink-0 transition-transform group-data-[panel-open]/summary:rotate-90" aria-hidden />
        </CollapsibleTrigger>
        <span className="h-px flex-1 bg-border" aria-hidden />
      </div>
      <CollapsibleContent>
        <section aria-label="Summary of earlier conversation" className="mt-3 rounded-xl border border-border bg-muted/40 p-3 text-xs">
          <p className="mb-2 text-muted-foreground">
            Istaryo reads this summary in place of {above} the model&apos;s context. It can still look up what
            was said there.
          </p>
          <Markdown text={summary.text} className="leading-relaxed break-words" />
        </section>
      </CollapsibleContent>
    </Collapsible>
  );
}

/** Room above a turn: more where the speaker changes, less between an agent's replies and tool calls. */
function gapBefore(turn: Turn, previous: Turn | undefined): string {
  if (!previous) return "";
  if (turn.role === "mark" || previous.role === "mark") return "mt-4";
  return turn.role === previous.role && turn.role === "assistant" ? "mt-3" : "mt-6";
}

/** The turns of a conversation laid out like a document: the user's words as
 * bubbles on the right, replies as plain text with their tool calls inline,
 * marks between them. A summary sits after the last exchange it covers. */
export function Conversation({ turns, summary, now, onRetry, onAnswer }: {
  turns: Turn[];
  summary?: ChatSummary | null;
  /** Shows the times turns carry, relative to now. */
  now?: Date;
  onRetry?: () => void;
  /** Answer a question the reply asks (ADR 0159). */
  onAnswer?: Answer;
}) {
  // The user turn right after the summarized exchanges.
  const users = turns.flatMap((turn, i) => (turn.role === "user" ? [i] : []));
  const boundary = summary?.text && summary.exchanges > 0 ? users[summary.exchanges] : undefined;
  return (
    <div className="flex min-w-0 flex-col">
      {turns.map((turn, i) => (
        <Fragment key={turn.id ?? i}>
          {i === boundary && summary && <div className="mt-6"><SummaryDivider summary={summary} /></div>}
          <div className={gapBefore(turn, turns[i - 1])}>
            {turn.role === "user" ? <UserBubble turn={turn} now={now} />
              : turn.role === "mark" ? <Mark turn={turn} now={now} />
                : <Reply turn={turn} last={i === turns.length - 1} now={now} onRetry={onRetry} onAnswer={onAnswer} />}
          </div>
        </Fragment>
      ))}
    </div>
  );
}
