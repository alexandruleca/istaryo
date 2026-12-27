// The words for what this device's agents used by Task (ADR 0661), the same in a Task's drawer and in Tokens.
import type { MissingUsage, UsageReason, UsageRole } from "@/lib/api";
import { clientName, plural } from "@/components/agents/format";

export const ROLE_NAMES: Record<UsageRole, string> = {
  refine: "Refining", work: "Work", rework: "Rework", review: "Review", landing: "Landing", mend: "Mending",
};
export const ROLE_HINTS: Partial<Record<UsageRole, string>> = {
  rework: "Work after the Task came back from Review", landing: "Sessions that merged it", mend: "Sessions that looked for why it was stuck",
};
export const REASONS: Record<UsageReason, string> = {
  no_task: "No Task held at the time", several_tasks: "Several Tasks held at once",
  shared_session: "One server for several conversations", unknown_parent: "Started by an unknown session", not_yet: "Not looked at yet",
};

/** Why the use of some work is not known, a sentence each. */
export function missingText({ client, why, count }: MissingUsage): string {
  const who = `${plural(count, "session")} of ${clientName(client)}`;
  if (why === "not_reported") return `${who} without token numbers, which ${clientName(client)} does not report`;
  if (why === "running") return `${who} running, not counted yet`;
  return `${who} whose transcript was not found`;
}
