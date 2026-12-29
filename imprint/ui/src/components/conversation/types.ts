// The turn model the conversation component renders (see ./index.ts).

export type TextStep = { kind: "text"; text: string };
/** One of Istaryo's own memory tools, by name; the row says what it did. */
export type ToolStep = {
  kind: "tool"; name: string; args: Record<string, unknown>; result?: string;
  /** With a result: the call did not do what it is named for. */
  failed?: boolean;
  /** Set for a call that ran on another device, which keeps its result (Ranyar's Ask, ADR 0548). */
  remote?: RemoteCall;
};
/** What a device says of a call it ran and keeps the result of: what it looked
 * at, how it ended ("running" until then; undefined when it ended without
 * saying) and the lines an edit changed. Its row does not open. */
export type RemoteCall = { summary?: string; state?: "running" | "done" | "error"; added?: number; removed?: number };
/** A question the reply asked the user (ADR 0159). `answer` is undefined while
 * it waits, the user's answer once given, and null when none came in time. */
export type QuestionStep = {
  kind: "question"; id: string; question: string; options: string[]; allowOther: boolean; answer?: string | null;
};
/** An agent's tool call, or context its client added, already described:
 * Read, Edit, Bash, Search… with what it touched and the lines it changed. */
export type ActionStep = {
  kind: "action";
  id?: string;
  /** The client's tool name (Read, Edit, Bash…), which picks the icon and heads the input. */
  tool?: string;
  label: string;
  detail?: string;
  added?: number;
  removed?: number;
  /** Running until its result arrives; undefined when no result ever comes. */
  state?: "running" | "done" | "error";
  input?: string;
  result?: string;
  /** Said inside the row when it opens, such as why it has no result. */
  note?: string;
  at?: number | null;
};
export type Step = TextStep | ToolStep | QuestionStep | ActionStep;

/** First-use setup of the local model, shown above the reply it unblocks. */
export type Setup = {
  download?: { done: boolean; file: string; downloaded: number; total: number };
  load?: { done: boolean };
};

/** A file sent with the person's message, as their turn shows it. */
export type Attachment = {
  name: string;
  kind: "image" | "text" | "document";
  mime?: string;
  size?: number;
  width?: number;
  height?: number;
  /** Where the laptop serves it: an image shows from it, another file downloads from it. */
  url?: string;
  /** An image just sent from this page, shown from its own data until the laptop serves it. */
  src?: string;
};

export type UserTurn = {
  role: "user";
  /** A stable key, where turns can be added before others (Load earlier). */
  id?: string;
  text: string;
  /** Files sent with it, shown above the words; without a url or src, by name. */
  attachments?: Attachment[];
  /** The bubble's accessible name, such as "Prompt" or "Your message". */
  label?: string;
  /** A line under the bubble: how far a message got, where it came from. */
  meta?: React.ReactNode;
  /** Offer Copy under the bubble (default false). */
  copy?: boolean;
  at?: number | null;
};

export type AssistantTurn = {
  role: "assistant";
  id?: string;
  steps: Step[];
  /** Still being written: the reply shows a cursor, and thinking dots between steps. */
  streaming: boolean;
  /** The reply's accessible name; "Istaryo's reply" when left out, none when null
   * (a run of tool calls between an agent's replies). */
  label?: string | null;
  /** Where the answer comes from, such as "From Laptop". */
  source?: string;
  setup?: Setup;
  /** Why this reply runs differently, e.g. a local model without tools. */
  notice?: string;
  noticeTitle?: string;
  /** Which model stood in for the chosen one, and why (ADR 0503). */
  note?: string;
  /** What the model does now, shown while nothing else is on screen. */
  analysis?: string;
  error?: string;
  stopped?: boolean;
  /** Offer Copy once the reply is complete (default true). */
  copy?: boolean;
  at?: number | null;
};

/** Something that happened between turns: the end of a turn (divider), a
 * notice in a box, or a quiet line such as the answer a request got (event). */
export type MarkTurn = {
  role: "mark";
  id?: string;
  kind: "divider" | "notice" | "event";
  text: string;
  detail?: string;
  tone?: "error" | "warning";
  at?: number | null;
};

export type Turn = UserTurn | AssistantTurn | MarkTurn;
