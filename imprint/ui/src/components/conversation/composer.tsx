"use client";

import { useImperativeHandle, useRef, useState, useSyncExternalStore } from "react";
import { ArrowUp, Plus, Square } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Dictate } from "@/components/dictate";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { useFollowLatest } from "./follow";

/** One entry of the composer's + menu. */
export type ComposerAction = { label: string; icon?: LucideIcon; onSelect: () => void; disabled?: boolean };

export type ComposerProps = {
  /** Called with the trimmed text. The box empties at once unless the text is controlled. */
  onSend: (text: string) => void;
  /** Stops the turn that runs; while one runs, Stop takes Send's place. */
  onStop?: () => void;
  /** A turn runs (a reply streams, an agent works). */
  running?: boolean;
  /** What is sent while a turn runs reaches it (a message to a working agent), so Send stays beside Stop. */
  sendWhileRunning?: boolean;
  /** The reply waits for an answer in the user's own words: sending answers it (ADR 0159). */
  answering?: boolean;
  /** The text, when the page keeps it (to empty it only once a send succeeded). */
  value?: string;
  onValueChange?: (text: string) => void;
  label?: string;
  placeholder?: string;
  sendLabel?: string;
  stopLabel?: string;
  /** The model that answers, as a quiet chip beside the + menu. */
  model?: string;
  /** The + menu; without entries there is no + button. */
  actions?: ComposerAction[];
  /** The microphone: Dictate by default, the page's own control, or false for none. */
  voice?: React.ReactNode | false;
  /** Starts dictation afresh when it changes, such as the open chat. */
  resetKey?: string | null;
  disabled?: boolean;
  /** A send is on its way. */
  busy?: boolean;
  maxLength?: number;
  /** A line under the box: where answers come from, why it is off, how a message arrives. */
  footnote?: React.ReactNode;
  autoFocus?: boolean;
  className?: string;
  /** The guided tour's anchor (data-tour). */
  tour?: string;
  ref?: React.Ref<HTMLTextAreaElement>;
};

/** The touch-sized round buttons of the composer: 36 px with a mouse, 44 px on a touch screen. */
const ROUND = "size-9 rounded-full pointer-coarse:size-11";

const COARSE = "(pointer: coarse)";

/** A touch screen: its keyboard has no Shift+Enter, so Enter adds a line
 * there and only Send sends, as ChatGPT does on phones. */
export function coarsePointer() {
  return typeof matchMedia === "function" && matchMedia(COARSE).matches;
}

/** coarsePointer, kept current for what a page shows (such as how Enter works). */
export function useCoarsePointer() {
  return useSyncExternalStore((notify) => {
    if (typeof matchMedia !== "function") return () => {};
    const query = matchMedia(COARSE);
    query.addEventListener("change", notify);
    return () => query.removeEventListener("change", notify);
  }, coarsePointer, () => false);
}

/** Enter that sends: not Shift+Enter, not the Enter that confirms an input
 * method's word (WebKit reports that one with isComposing false and keyCode
 * 229), and not on a touch screen. */
function entersSend(event: React.KeyboardEvent) {
  return event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229 && !coarsePointer();
}

/** ChatGPT's composer: a rounded box pinned under the conversation, the +
 * menu and the model on the left, the microphone and a round Send on the
 * right. Enter sends and Shift+Enter adds a line (on a touch screen Enter
 * adds a line and Send sends); while a turn runs, Stop takes Send's place
 * (beside it when a message can still go, or an answer). Sending takes the
 * ConversationView around it back to the latest turn. */
export function Composer({
  onSend, onStop, running = false, sendWhileRunning = false, answering = false, value, onValueChange,
  label = "Message", placeholder, sendLabel = "Send message", stopLabel = "Stop reply", model, actions = [], voice,
  resetKey, disabled = false, busy = false, maxLength, footnote, autoFocus, className, tour, ref,
}: ComposerProps) {
  const [own, setOwn] = useState("");
  const controlled = value !== undefined;
  const text = controlled ? value : own;
  const setText = (next: string) => (controlled ? onValueChange?.(next) : setOwn(next));
  const field = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => field.current!, []);
  const [dictating, setDictating] = useState(false);
  const follow = useFollowLatest();
  const stops = running && !!onStop;
  const sends = !stops || sendWhileRunning || answering;
  const canSend = !disabled && !busy && !dictating && (!running || sendWhileRunning || answering) && text.trim().length > 0;

  function send() {
    if (!canSend) return;
    follow?.();
    onSend(text.trim());
    if (!controlled) setOwn("");
  }

  return (
    <form className={cn("w-full", className)} data-tour={tour} onSubmit={(event) => { event.preventDefault(); send(); }}>
      <div className={cn("rounded-[28px] border border-input bg-card p-2 shadow-sm transition-[border-color,box-shadow]",
        "focus-within:border-ring/60 focus-within:shadow-md", disabled && "bg-muted/40")}>
        <Textarea
          ref={field}
          value={text}
          autoFocus={autoFocus}
          disabled={disabled}
          maxLength={maxLength}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (entersSend(event)) {
              event.preventDefault();
              send();
            }
          }}
          rows={1}
          placeholder={placeholder ?? (answering ? "Answer Istaryo's question…" : "Ask Istaryo anything…")}
          aria-label={label}
          className="max-h-52 min-h-11 resize-none border-0 bg-transparent px-3 pt-2 pb-1 shadow-none focus-visible:ring-0 disabled:bg-transparent dark:bg-transparent dark:disabled:bg-transparent md:text-[15px]"
        />
        <div className="flex min-w-0 items-center gap-1">
          {actions.length > 0 && (
            <DropdownMenu>
              <DropdownMenuTrigger render={<Button type="button" variant="ghost" className={ROUND} aria-label="Add" disabled={disabled} />}>
                <Plus className="size-5" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" side="top" className="w-56">
                {actions.map(({ label: name, icon: Icon, onSelect, disabled: off }) => (
                  <DropdownMenuItem key={name} disabled={off} onClick={onSelect} className="pointer-coarse:min-h-11">
                    {Icon && <Icon />} {name}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          {model && <span className="min-w-0 truncate px-2 text-xs text-muted-foreground" title={model}>{model}</span>}
          <span className="flex-1" />
          {voice === undefined
            ? <Dictate key={resetKey ?? undefined} field={field} compact onActive={setDictating} buttonClassName={ROUND} />
            : voice}
          {sends && (
            <Button type="submit" className={ROUND} disabled={!canSend} aria-label={answering ? "Send answer" : sendLabel}>
              <ArrowUp className="size-5" />
            </Button>
          )}
          {stops && (
            <Button type="button" variant={sends ? "outline" : "default"} className={ROUND} onClick={onStop} aria-label={stopLabel}>
              <Square className="size-3.5 fill-current" />
            </Button>
          )}
        </div>
      </div>
      {footnote && <div className="mt-2 px-3 text-center text-xs text-muted-foreground">{footnote}</div>}
    </form>
  );
}
