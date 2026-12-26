import { promptRemoteAgent, sendAgentMessage, type AgentMessage, type HostedPrompt, type LiveAgent, type Upload } from "@/lib/api";
import { isHosted, messageState } from "./format";

/** What the message box sent: a prompt to a session a linked device hosts, a message to any other (ADR 0530). */
export type Written = { kind: "prompt"; prompt: HostedPrompt } | { kind: "message"; message: AgentMessage };

/** Whether the message box writes to this agent as a prompt: a linked device's hosted session takes the text as the
 * person's next turn, and every other session as a message it reads as its client allows (ADR 0245). */
export const promptsTo = (agent: LiveAgent, remote: boolean) => remote && isHosted(agent);

/** Whether the agent takes what the person sends from this phone under Ranyar's PIN as their own words, an approval
 * too (ADR 0629): where the device's switch is on, a hosted session, and a Claude Code one in a terminal. */
export const ownWords = (agent: LiveAgent, workspaces: string[] | undefined) => !!agent.workspace
  && !!workspaces?.includes(agent.workspace) && (isHosted(agent) || agent.client === "claude-code");

/** How the text will arrive, said under the message box before it is sent. */
export function arrives(agent: LiveAgent, remote: boolean, own = false): string {
  if (own) return "Sent under your PIN, it counts as your own words: it starts its next turn now, or when the current one ends.";
  if (promptsTo(agent, remote)) return "Goes as a prompt: it starts its next turn now, or when the current one ends.";
  return "Goes as a message: it hears it after its next tool call.";
}

/** Send the message box's text, and its files (ADRs 0596, 0601), the way the session takes them. */
export async function write(agent: LiveAgent, text: string, fingerprint?: string, attachments: Upload[] = []): Promise<Written> {
  if (fingerprint && promptsTo(agent, true)) {
    return { kind: "prompt", prompt: (await promptRemoteAgent(fingerprint, agent.id, text, attachments)).prompt };
  }
  return { kind: "message", message: (await sendAgentMessage(agent.id, text, fingerprint, attachments)).message };
}

/** The toast that says which was sent, and where it got to. */
export function sent(written: Written, name: string): { title: string; description: string } {
  if (written.kind === "prompt") {
    return { title: `Sent to ${name} as a prompt`,
      description: written.prompt.state === "sent" ? "It started a turn with it." : "It goes when the current turn ends." };
  }
  const { message } = written;
  return { title: `Sent to ${name} as a message`,
    description: message.task ? `Also on ${message.task}. ${messageState(message)}.` : `${messageState(message)}.` };
}

/** What Stop does for an agent: stops a Dispatched run, or the running turn of a linked device's hosted session
 * (ADR 0530); nothing for the rest, whose Stop is not shown. */
export function stops(agent: LiveAgent, remote: boolean): "run" | "turn" | null {
  if (agent.dispatched) return "run";
  return promptsTo(agent, remote) ? "turn" : null;
}

/** Why a hosted session's Stop is off although the device lets this one act: no turn runs to stop. */
export function noTurn(agent: LiveAgent): string | undefined {
  return agent.state === "working" || agent.state === "needs_answer" ? undefined : "No turn is running now";
}
