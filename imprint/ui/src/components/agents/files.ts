"use client";

import { useState } from "react";
import { DEFAULT_LIMITS, limitsFromStatus, useDraftFiles, type AttachOptions, type OutgoingAttachment } from "@/components/conversation";
import type { DraftFile } from "@/components/conversation/attach";
import { acceptedKinds } from "@/components/conversation/attachments";
import type { HostedSession, LiveAgent } from "@/lib/api";
import { isHosted } from "./format";

// Images and files with a message to a coding agent (T-nxm5g): what each
// message box takes, why one takes none, and a draft that keeps them until
// they went. Hosted sessions take them as ACP blocks (ADR 0596), sessions
// started in a terminal as paths (ADR 0601), a paired device's agents through
// that device when its release takes them.

/** A box that takes no files, and why: its Attach button, paste and drop say so. */
const none = (refusal: string): AttachOptions => ({ limits: DEFAULT_LIMITS, refusal });

/** What a hosted session's message box takes: what the session says (images off while it starts or where its client
 * takes none, with why), and nothing once it stops. */
export function hostedAttach(session: HostedSession): AttachOptions {
  const limits = limitsFromStatus(session.attachments);
  if (limits) return { limits };
  return none(session.state === "stopping" ? "This session is stopping, so it takes no more files." : "This session takes no files.");
}

/** A paired device as a message to its agent needs it: whether its release takes files (its live hello, ADR 0596). */
export type FilesDevice = { name: string; files?: boolean };

/** What the message box of an agent's conversation takes: what the agent's card says, on its device's terms when it
 * runs on a paired one. The card does not say why an agent takes none, so this names the cases ADR 0601 refuses. */
export function agentAttach(agent: LiveAgent, name: string, device?: FilesDevice): AttachOptions {
  if (device && !device.files) {
    return none(`${device.name} runs an earlier Istaryo, which takes no files with a message. Update it to send them.`);
  }
  const limits = limitsFromStatus(agent.attachments);
  if (limits) return { limits };
  const where = device ? ` on ${device.name}` : "";
  if (isHosted(agent)) return none(`${name}${where} is stopping, so it takes no more files.`);
  return none(`${name}${where} can't open files sent from here, so send it text only. `
    + "A session started before Istaryo was updated takes them once it is restarted; one in a container or in Istaryo's sandbox, "
    + "and a Cursor conversation that has not called Istaryo yet, take none.");
}

/** Why the draft's files cannot go to the agent now, or null. Checked again at Send: what an agent takes can change
 * while files wait in the box, and a message never goes without the files the person attached. */
function refused(files: DraftFile[], attach: AttachOptions): string | null {
  if (!files.length) return null;
  if (attach.refusal) return attach.refusal;
  const { limits } = attach;
  if (!limits.images && files.some((file) => file.kind === "image")) return limits.note ?? "It takes no images now: remove them to send the rest.";
  if (!limits.documents && files.some((file) => file.kind === "document")) return acceptedKinds(limits);
  if (files.length > limits.maxFiles) return `A message takes up to ${limits.maxFiles} files.`;
  return null;
}

/** What a send takes from the draft, or why it cannot go. */
export type Taken = { refusal: string } | { refusal?: undefined; text: string; attachments: OutgoingAttachment[]; sent: () => void };

/** A message box's text and files. Both stay until a send of them succeeded; then only what that send took goes, so
 * text edited and files added while it was on its way stay in the box. */
export function useMessageDraft(attach: AttachOptions) {
  const [draft, setDraft] = useState({ text: "" });
  const files = useDraftFiles(attach);
  const empty = !draft.text.trim() && !files.files.length;
  return {
    text: draft.text,
    // Each edit is a new draft, even one that restores the same text.
    setText: (text: string) => setDraft({ text }),
    files,
    /** Something to send, and no file still being read or made smaller. */
    ready: !empty && !files.preparing,
    /** The draft as a send takes it; `sent()` empties the box of exactly that once the send succeeded. */
    take(): Taken {
      const refusal = refused(files.files, attach);
      if (refusal) return { refusal };
      const taken = draft;
      const ids = files.files.map((file) => file.id);
      return {
        text: draft.text.trim(), attachments: files.outgoing(),
        sent: () => {
          setDraft((current) => (current === taken ? { text: "" } : current));
          ids.forEach(files.remove);
        },
      };
    },
  };
}
