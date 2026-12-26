"use client";

import { useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { ChatSummary } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Conversation, type Answer } from "./conversation";
import { FollowLatest } from "./follow";
import { onSelection, selectedIn } from "./selection";
import type { Turn } from "./types";

/** How near the end still counts as reading the latest. */
const NEAR_END = 48;

/** The nearest ancestor that scrolls, for a page that scrolls itself. */
function scrollParent(node: HTMLElement | null): HTMLElement | null {
  for (let el = node?.parentElement; el; el = el.parentElement) {
    const { overflowY } = getComputedStyle(el);
    if (overflowY === "auto" || overflowY === "scroll") return el;
  }
  return null;
}

function LoadingTurns() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading chat">
      <Skeleton className="ml-auto h-10 w-2/5 rounded-3xl" />
      <div className="space-y-2"><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-4/5" /><Skeleton className="h-4 w-3/5" /></div>
      <Skeleton className="ml-auto h-10 w-1/3 rounded-3xl" />
      <div className="space-y-2"><Skeleton className="h-4 w-11/12" /><Skeleton className="h-4 w-2/3" /></div>
    </div>
  );
}

export type ConversationViewProps = {
  turns: Turn[];
  /** Times on turns read relative to this. */
  now?: Date;
  /** Names the conversation as a live log (role="log"), for a trail that grows while it is read. */
  label?: string;
  summary?: ChatSummary | null;
  onRetry?: () => void;
  onAnswer?: Answer;
  /** Skeleton turns while the conversation loads. */
  loading?: boolean;
  /** Above the turns: Load earlier, offline notices. */
  before?: React.ReactNode;
  /** After the last turn, in the log: messages waiting to be sent. */
  after?: React.ReactNode;
  /** Pinned above the composer, outside what scrolls, so it stays in view:
   * Live's permission or question card (PromptAnswer) that the agent waits on. */
  prompt?: React.ReactNode;
  /** Pinned under the conversation, usually a Composer. */
  composer?: React.ReactNode;
  /** "own": the conversation scrolls inside the view, which fills its parent.
   * "page": the page around it scrolls, and the composer sticks to its bottom;
   * in a flex column that fills the page, a short conversation leaves the
   * composer at the bottom too. */
  scroll?: "own" | "page";
  /** Goes to the latest turn when it changes, such as the open chat. */
  scrollKey?: string | null;
  className?: string;
  ref?: React.Ref<ConversationViewHandle>;
};

export type ConversationViewHandle = {
  /** Back to the latest turn, staying there while what follows is written: for
   * a send that does not go through the view's Composer, such as an answer. */
  follow: () => void;
};

/** A conversation in ChatGPT's frame: one centred column that stays at the
 * latest turn while the reader is there and leaves them where they scrolled
 * otherwise (and still, while they have some of its text selected), a Jump
 * to latest button when they scrolled up, and the prompt
 * that waits on them and the composer pinned at the bottom. Only the person's
 * own send (a Composer inside the view, or the handle's follow) and a new
 * scrollKey take them back to the latest turn: older history loading, or an
 * agent's next prompt, leaves them where they read. */
export function ConversationView({
  turns, now, label, summary, onRetry, onAnswer, loading = false, before, after, prompt, composer, scroll = "own", scrollKey,
  className, ref,
}: ConversationViewProps) {
  const root = useRef<HTMLDivElement>(null);
  const own = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLElement | null>(null);
  const content = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  // Something was written while the person had text selected, so the view did not follow it.
  const behind = useRef(false);
  const [atEnd, setAtEnd] = useState(true);

  const toEnd = useCallback(() => {
    const box = scroller.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, []);
  const follow = useCallback(() => {
    pinned.current = true;
    setAtEnd(true);
    toEnd();
  }, [toEnd]);
  useImperativeHandle(ref, () => ({ follow }), [follow]);
  const stay = useCallback(() => {
    if (!pinned.current) return;
    behind.current = selectedIn(content.current);
    if (!behind.current) toEnd();
  }, [toEnd]);
  useEffect(() => onSelection(() => { if (behind.current) stay(); }), [stay]);

  // Follow what the reader scrolls: the view's own box, or the page's.
  useLayoutEffect(() => {
    const box = scroll === "own" ? own.current : scrollParent(root.current);
    scroller.current = box;
    if (!box) return;
    const read = () => {
      const near = box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_END;
      pinned.current = near;
      setAtEnd(near);
    };
    box.addEventListener("scroll", read, { passive: true });
    return () => box.removeEventListener("scroll", read);
  }, [scroll]);

  // A new chat goes to its latest turn; scrolling there tells the button it
  // is no longer needed.
  useLayoutEffect(() => {
    pinned.current = true;
  }, [scrollKey]);

  // While the reader is at the end, what is written next stays in view.
  useLayoutEffect(stay);

  // So does what grows without a render, such as an image that loads in a turn.
  useLayoutEffect(() => {
    const column = content.current;
    if (!column || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(stay);
    observer.observe(column);
    return () => observer.disconnect();
  }, [stay]);

  const jump = (
    <Button variant="outline" size="icon-sm" aria-label="Jump to latest"
      className="absolute -top-12 left-1/2 -translate-x-1/2 rounded-full bg-card shadow-sm pointer-coarse:size-11"
      onClick={follow}>
      <ArrowDown />
    </Button>
  );
  const column = (
    <div ref={content} className={cn("mx-auto w-full max-w-3xl", scroll === "own" ? "px-4 py-6" : "py-2")}>
      {before && <div className="mb-6 flex flex-col gap-3 empty:hidden">{before}</div>}
      {loading ? <LoadingTurns /> : <Conversation turns={turns} summary={summary} now={now} onRetry={onRetry} onAnswer={onAnswer} />}
      {after && <div className="mt-6">{after}</div>}
    </div>
  );
  const bottom = (
    <div className={cn("relative mx-auto w-full max-w-3xl", scroll === "own" ? "px-4 pb-4" : "pb-2", composer && "pt-1",
      scroll === "page" && "sticky bottom-0 bg-gradient-to-t from-background from-80% to-transparent pt-4")}>
      {!atEnd && jump}
      {prompt && <div className={cn("max-h-[50vh] overflow-y-auto", composer && "mb-3", scroll === "own" && "pt-3")}>{prompt}</div>}
      {composer}
    </div>
  );

  if (scroll === "page") {
    return (
      <FollowLatest value={follow}>
        <div ref={root} className={cn("flex min-w-0 flex-1 flex-col", className)}>
          <div className="flex-1" role={label ? "log" : undefined} aria-label={label}>{column}</div>
          {bottom}
        </div>
      </FollowLatest>
    );
  }
  return (
    <FollowLatest value={follow}>
      <div ref={root} className={cn("flex min-h-0 min-w-0 flex-1 flex-col", className)}>
        <div ref={own} className="min-h-0 flex-1 overflow-y-auto" role={label ? "log" : undefined} aria-label={label}>
          {column}
        </div>
        {bottom}
      </div>
    </FollowLatest>
  );
}
