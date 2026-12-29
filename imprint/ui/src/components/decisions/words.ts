import { clientName } from "@/components/agents/format";
import type { Decision, DecisionQuestion } from "@/lib/api";

/** What the person did, in two parts: the verb, and what it was about. `code`: that is a command. `over`: what they did not take. */
export type Sentence = { verb: string; what: string; code?: boolean; over?: string; asked?: string };

const labels = (question: DecisionQuestion, places: number[]) => places.map((i) => question.options[i]?.label).filter(Boolean).join(", ");
const quoted = (text: string) => `“${text}”`;
const SHORT = 60;

const REQUEST: Partial<Record<Decision["outcome"], string>> = {
  allow: "Allowed", allow_session: "Allowed for the session:", allow_always: "Always allowed", deny: "Denied",
};
const MEND: Partial<Record<Decision["outcome"], string>> = {
  undo: "Undid what Mend had decided on", take: "Took back from Mend", follow_up: "Changed what Mend had decided on",
};

/** A request's command when it fits the sentence, else the agent's words for it, else its first line. */
function call(d: Decision): Pick<Sentence, "what" | "code"> {
  const [line] = d.command.split("\n");
  if (d.command && line === d.command && line.length <= SHORT) return { what: line, code: true };
  return d.asked ? { what: d.asked } : line ? { what: line, code: true } : { what: d.tool };
}

function answer(d: Decision, question: DecisionQuestion): Sentence {
  const asked = question.question;
  if (d.outcome === "deny") return { verb: "Declined to answer", what: asked };
  if (d.outcome === "skip") return { verb: "Skipped", what: asked };
  if (!question.chose.length) return { verb: "Answered", what: quoted(question.said), asked };
  const what = labels(question, question.chose) + (question.said ? `, and said ${quoted(question.said)}` : "");
  if (question.recommended.length && !question.recommended.some((i) => question.chose.includes(i))) {
    return { verb: "Chose", what, over: `instead of the recommended ${labels(question, question.recommended)}`, asked };
  }
  const mends = question.mend !== null && !question.chose.includes(question.mend);
  return { verb: "Chose", what, over: mends ? `instead of Mend’s ${labels(question, [question.mend!])}` : undefined, asked };
}

/** A decision as sentences: one, or one for each question an answer was for. */
export function sentences(d: Decision): Sentence[] {
  if (d.source === "request") return [{ verb: REQUEST[d.outcome] ?? "Answered", ...call(d) }];
  if (d.source === "mend") return [{ verb: MEND[d.outcome] ?? "Changed", what: d.task?.title ?? "" }];
  return d.questions.map((question) => answer(d, question));
}

/** Who asked. The Board's Questions come from whichever agent held the Task. */
export const asker = (d: Decision) => (d.source === "mend" ? "Mend" : d.client ? clientName(d.client) : "An agent");

/** Where the person answered; empty for what they decided on the Board. */
export function answeredWhere(d: Decision): string {
  if (d.answered_in === "terminal") return "answered in the terminal";
  if (d.answered_from) return `answered from ${d.answered_from}`;
  return d.answered_in ? "answered in Istaryo" : "";
}

/** What was learned from it, before its text. */
export const LEARNED = { active: "Guideline", proposed: "Proposed guideline", recorded: "Recorded" } as const;
/** The tab of the Core memories page that lists it. */
export const LEARNED_TAB = { active: "guidelines", proposed: "proposed", recorded: "recorded" } as const;
