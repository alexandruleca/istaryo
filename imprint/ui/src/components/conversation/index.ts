/**
 * The one conversation view, in ChatGPT's look (T-hh9tz, layout B of
 * Artifact A-m44zz): desktop Chat, Live's conversation panel, hosted
 * sessions and the phone and tablet app (/satellite) render it.
 *
 *   <ConversationView
 *     turns={turns}            // Turn[]: user bubbles, assistant replies, marks
 *     now={now}                // shows the times turns carry
 *     label="Conversation with …"  // a live log (role="log") for agent trails
 *     onRetry onAnswer summary loading
 *     before={<LoadEarlier/>}  // above the turns
 *     after={<Queued/>}        // after the last turn, in the log
 *     prompt={<PromptAnswer/>} // the permission or question card, pinned above the composer
 *     composer={<Composer onSend onStop running … />}
 *     scroll="own" | "page"    // scrolls itself, or sticks the composer to the page's bottom
 *     scrollKey={chatId}       // a new value goes to the latest turn
 *     ref={view}               // view.current.follow(): back to the latest turn after an answer
 *   />
 *
 * Scrolling: the view stays at the latest turn while the reader is there and
 * leaves them where they scrolled otherwise. Only the person's own send (any
 * Composer inside the view calls follow) or a new scrollKey takes them back;
 * Load earlier and an agent's next prompt do not.
 *
 * Turns (./types): a UserTurn is a bubble on the right, with an optional
 * accessible name and a meta line (how far a message got). An AssistantTurn
 * is plain Markdown with its steps in order: text, Istaryo's memory tools
 * (ToolStep; with `remote`, a call whose result stays on the laptop that ran
 * it, as Ranyar's Ask shows it), an agent's tool calls with diff counts (ActionStep, see
 * agentTurns for Live's trail) and questions (QuestionStep); `streaming`
 * shows a cursor after the last words and thinking dots between steps.
 * Three or more tool steps in a row fold into one summary row (groupSteps):
 * the count, the count per kind and the lines changed, opening to each row;
 * a failed step, and the newest one while the reply may still grow, stay in
 * view under it.
 * A MarkTurn is a turn's end, a notice or a quiet event line.
 *
 * Composer: the pill box. Enter sends, Shift+Enter adds a line (on a touch
 * screen, coarsePointer, Enter adds a line and only Send sends); while
 * `running`, Stop takes Send's place, or sits beside it with
 * `sendWhileRunning` or `answering`. `actions` fill the + menu, `voice`
 * replaces Dictate, `footnote` says where answers come from. Every button
 * is 44 px on a touch screen. `attach` (desktop Chat and Ranyar's Ask) adds
 * the paperclip: files and images wait as chips above the text, an image made
 * at most 1568 px on its long side, and onSend gets them ready to post
 * ({name, mime, data}); AttachDropZone around the view takes dropped files.
 * A page that empties the box only once a send succeeded keeps the files
 * itself (useDraftFiles) and passes them as `files`, as an agent's message
 * box does; `attach.refusal` says why a box takes none.
 * A UserTurn's `attachments` show above its bubble (TurnAttachments).
 */
export { ConversationView, type ConversationViewHandle, type ConversationViewProps } from "./view";
export { useFollowLatest } from "./follow";
export { Conversation, replyText, type Answer } from "./conversation";
export { Composer, coarsePointer, useCoarsePointer, type ComposerAction, type ComposerProps } from "./composer";
export { AttachDropZone, TurnAttachments, useDraftFiles, type AttachOptions, type DraftFiles } from "./attach";
export {
  DEFAULT_LIMITS, limitsFromStatus, MAX_IMAGE_SIDE, type AttachLimits, type AttachmentKind, type OutgoingAttachment,
} from "./attachments";
export { ActionRow, ToolRow, ToolRun, ToolStepRow, agentToolIcon } from "./tool-row";
export {
  RUN_FOLDS_AT, agentToolKind, groupSteps, stepKind, summarize, toolRunning, type Run, type RunSummary, type StepPart,
} from "./tool-runs";
export { QuestionCard } from "./question-card";
export { agentTurns, diffCounts, sentFiles, type FileAddress, type TrailRow } from "./agent-turns";
export type {
  ActionStep, AssistantTurn, Attachment, MarkTurn, QuestionStep, RemoteCall, Setup, Step, TextStep, ToolStep, Turn, UserTurn,
} from "./types";
