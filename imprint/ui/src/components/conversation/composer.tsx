"use client";

import { useImperativeHandle, useRef, useState, useSyncExternalStore } from "react";
import { ArrowUp, Paperclip, Plus, Square } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Dictate, type DictateProps } from "@/components/dictate";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { useFollowLatest } from "./follow";
import { DraftChips, refuseFiles, useDraftFiles, useDropTarget, type AttachOptions, type DraftFiles } from "./attach";
import { acceptList, type OutgoingAttachment } from "./attachments";
import type { Attachment } from "./types";

/** One entry of the composer's + menu. */
export type ComposerAction = { label: string; icon?: LucideIcon; onSelect: () => void; disabled?: boolean };

export type ComposerProps = {
  /** Called with the trimmed text, and with `attach` the files ready to post and
   * the same files as the sent turn shows them. The box empties at once, its
   * files too, unless the text is controlled. */
  onSend: (text: string, attachments: OutgoingAttachment[], shown: Attachment[]) => void;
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
  /** Files and images go with a message (desktop Chat, Ranyar's Ask, an agent's message box): what the
   * laptop takes. Without it there is no Attach button, paste or drop. */
  attach?: AttachOptions;
  /** The draft's files, when the page keeps them (from useDraftFiles, given the same `attach`), to remove only
   * those a send took once it succeeded; the Composer then leaves them in the box after Send. */
  files?: DraftFiles;
  /** The microphone that writes in the box: Dictate, or the phone's own. */
  dictation?: React.ComponentType<DictateProps>;
  /** The page's own control before it, as Ask's Talk. */
  voice?: React.ReactNode;
  /** Starts dictation afresh when it changes, such as the open chat. */
  resetKey?: string | null;
  /** Empties the typed text when it changes: for a page that sends without Send, as Ask's Talk does (T-w81en).
   * Attached files stay in the box and go with the next Send. */
  clearKey?: number;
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
 * ConversationView around it back to the latest turn. With `attach`, a
 * paperclip beside the + menu adds files and images as chips above the text,
 * as do a pasted picture and files dropped on an AttachDropZone around it
 * (with a mouse); a message may then be files alone. */
export function Composer({
  onSend, onStop, running = false, sendWhileRunning = false, answering = false, value, onValueChange,
  label = "Message", placeholder, sendLabel = "Send message", stopLabel = "Stop reply", model, actions = [], attach, files: kept,
  dictation: Dictation = Dictate, voice, resetKey, clearKey, disabled = false, busy = false, maxLength, footnote, autoFocus, className, tour, ref,
}: ComposerProps) {
  const [own, setOwn] = useState("");
  const controlled = value !== undefined;
  // A new clearKey empties the text during this render, so no stale draft shows for a frame.
  const [clearedFor, setClearedFor] = useState(clearKey);
  if (clearKey !== clearedFor) {
    setClearedFor(clearKey);
    if (!controlled) setOwn("");
  }
  const text = controlled ? value : own;
  const setText = (next: string) => (controlled ? onValueChange?.(next) : setOwn(next));
  const field = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => field.current!, []);
  const [dictating, setDictating] = useState(false);
  const follow = useFollowLatest();
  const ownFiles = useDraftFiles(kept ? undefined : attach);
  const files = kept ?? ownFiles;
  const picker = useRef<HTMLInputElement>(null);
  // A box that is off takes no files either: they would wait where nothing can send them.
  useDropTarget(attach && !disabled ? files.add : null);
  const stops = running && !!onStop;
  const sends = !stops || sendWhileRunning || answering;
  // Files go with a new message, not with an answer to the running reply's question; a box that sends while a turn
  // runs (Ranyar's, ADR 0530) sends them with that message.
  const withFiles = !!attach && files.files.length > 0 && (!running || (sendWhileRunning && !answering));
  const canSend = !disabled && !busy && !dictating && (!running || sendWhileRunning || answering)
    && (text.trim().length > 0 || withFiles) && !(withFiles && files.preparing);

  function send() {
    if (!canSend) return;
    follow?.();
    onSend(text.trim(), withFiles ? files.outgoing() : [], withFiles ? files.shown() : []);
    if (!controlled) setOwn("");
    if (withFiles && !kept) files.clear();
  }

  return (
    <form className={cn("w-full", className)} data-tour={tour} onSubmit={(event) => { event.preventDefault(); send(); }}>
      <div className={cn("rounded-[28px] border border-input bg-card p-2 shadow-sm transition-[border-color,box-shadow]",
        "focus-within:border-ring/60 focus-within:shadow-md", disabled && "bg-muted/40")}>
        {attach && <DraftChips files={files.files} onRemove={files.remove} />}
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
          // A pasted picture is attached; copied text (a spreadsheet's cells come with a picture of them too) pastes as text.
          onPaste={attach ? (event) => {
            const pasted = [...event.clipboardData.files];
            if (!pasted.length || coarsePointer() || event.clipboardData.types.includes("text/plain")) return;
            event.preventDefault();
            files.add(pasted);
          } : undefined}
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
          {attach && (
            <>
              <Button type="button" variant="ghost" className={ROUND} aria-label="Attach files" title={attach.refusal ?? "Attach files and images"}
                disabled={disabled} onClick={() => (attach.refusal ? refuseFiles(attach.refusal) : picker.current?.click())}>
                <Paperclip className="size-5" />
              </Button>
              <input ref={picker} type="file" multiple hidden tabIndex={-1} accept={acceptList(attach.limits)}
                onChange={(event) => {
                  files.add([...(event.target.files ?? [])]);
                  event.target.value = "";
                }} />
            </>
          )}
          {model && <span className="min-w-0 truncate px-2 text-xs text-muted-foreground" title={model}>{model}</span>}
          <span className="flex-1" />
          {voice}
          <Dictation key={resetKey ?? undefined} field={field} compact onActive={setDictating} buttonClassName={ROUND} />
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
