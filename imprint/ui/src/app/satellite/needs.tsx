// Needs you in the phone and tablet app (T-qh2jr): the desktop's Needs-you
// list on Home, the tablet Board and its own page, read from the phone's views through the
// data seam (ADR 0556). Board requests and Questions come from read/needs, the
// phone's synced Board, and are answered or dismissed through change/*, also
// offline; agents waiting for an answer come from read/live, each paired
// device's live report, and their prompts are answered through Android's own
// confirmation, sent to that device over the live link (ADR 0252).
import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { ConnectorChangeState, NeedsYouRow, WorkspaceCopy } from "@/lib/api";
import type { Api, LocalApi } from "@/lib/data-source";
import { revalidateCached } from "@/lib/use-cached";
import { NeedsYou, type NeedsYouEntry } from "@/components/home/needs-you";
import { NeedsYouView } from "@/components/agents/needs-you-view";
import { clientName } from "@/components/agents/format";
import { agentTitle, confirmed, nativeAction, type Peer } from "./agents";
import { PhoneSource, readView } from "./local";
import { SatellitePage } from "./frame";
import { useWidth } from "./shell";
import { Detail, NEEDS_WRITES, readBoardNeeds } from "./work";
import type { Activity, OpenSessionAt, OpenTask } from "./home";

const NEEDS = "What waits for you on the Board and your paired devices, one entry per Task.";

export type NeedsKind = NeedsYouRow["kind"];

/** A Needs-you row as the phone lists it. An agent's row names the device and
 * the agent that wait, and the prompt they ask, so the row opens its session. */
export type PhoneNeedsRow = NeedsYouRow & { asker?: { fingerprint: string; agent: string; prompt?: string } };

/** Agents' rows this phone put away: each until its agent asks again (a new
 * `since` in its id), or until Ranyar locks. The laptop's dismissals stay
 * there, and an agent's row never reaches the phone's Board. */
const putAway = new Set<string>();
const AGENT_ROW = "answer:";

const allowHere = (peer: Peer) => `On ${peer.name}, allow this device to answer agents in Devices and sync.`;

/** The agents on every online device that wait for the person's answer, one
 * row each as the laptop lists its own (needs_you._answers): what it asks, on
 * which device, and its client's first prompt where that device lets this one
 * answer its agents in the agent's workspace. They belong to the phone's one
 * workspace, so each is answered here. */
function agentRows(peers: Peer[]): PhoneNeedsRow[] {
  return peers.filter(peer => peer.online).flatMap(peer => (peer.report?.agents ?? [])
    .filter(agent => agent.state === "needs_answer")
    .map(agent => {
      const since = agent.since ?? agent.activity?.since ?? null;
      const asks = agent.question || agent.activity?.question || "It is waiting for your answer.";
      const allowed = !!peer.answer_workspaces?.includes(agent.workspace ?? "");
      const prompt = agent.prompts?.[0];
      const refused = allowed ? "" : ` ${allowHere(peer)}`;
      const row: PhoneNeedsRow = {
        kind: "answer", id: `${AGENT_ROW}${peer.fingerprint}:${agent.id}:${since ?? 0}`, task: agent.task?.id ?? null,
        title: agentTitle(agent), reason: `${agent.name || clientName(agent.client)} on ${peer.name} asks: ${asks}${refused}`,
        since, workspace: "default", project: agent.project || null,
        asker: { fingerprint: peer.fingerprint, agent: agent.id, prompt: prompt?.id },
      };
      if (prompt && allowed) row.prompt = prompt;
      return row;
    }))
    .filter(row => !putAway.has(row.id));
}

/** What Needs you lists on the phone: the waiting agents of `peers` (read/live)
 * and the Board's requests and Questions (read/needs). An older host may answer
 * a view it lacks with an object: nothing then. The shell counts the same rows
 * (home.tsx `useActivity`). */
export function phoneNeedsRows(peers: unknown, board: unknown): PhoneNeedsRow[] {
  const devices: Peer[] = Array.isArray(peers) ? peers : [];
  const rows = [...agentRows(devices), ...(Array.isArray(board) ? board as NeedsYouRow[] : [])];
  const seen = new Set(rows.map(row => row.id));
  for (const peer of devices) {
    if (!peer.online || !Array.isArray(peer.report?.needs_you)) continue;
    const device = { fingerprint: peer.fingerprint, name: peer.name };
    for (const row of peer.report.needs_you) {
      if (!row?.id || seen.has(row.id) || !["workspace", "copy", "change", "symptom", "digest"].includes(row.kind)) continue;
      seen.add(row.id);
      // As with an agent's prompt: where that device does not let this one answer, the row says how to allow it.
      const refused = row.copy && !peer.answer_workspaces?.includes(row.workspace);
      rows.push({ ...row, workspace: "default", remote: true, device,
        ...(refused && { copy: undefined, reason: `${row.reason} ${allowHere(peer)}` }) });
    }
  }
  return rows;
}

/** Answer a prompt on the device whose agent asks it, through Android's
 * confirmation; never over a laptop's /api. */
const answerAgentPrompt: Api["answerAgentPrompt"] = async (id, answer) => {
  const peers = await readView<Peer[]>("live");
  for (const peer of Array.isArray(peers) ? peers : []) {
    const agent = peer.online ? peer.report?.agents.find(a => a.prompts?.some(p => p.id === id)) : undefined;
    if (!agent) continue;
    if (!peer.answer_workspaces?.includes(agent.workspace ?? "")) {
      throw Error(allowHere(peer));
    }
    return confirmed(peer, agent, "answer", { prompt: id, answer });
  }
  throw Error("It no longer waits: it was answered elsewhere, or its device is not reachable.");
};

/** Decide on a copy to another workspace that an agent of a laptop prepared
 * (ADR 0678), through Android's confirmation and only where that laptop lets
 * this phone answer its agents. */
async function decideCopy(id: string, decision: { approve: boolean; seal?: string; leave_out?: number[] }): Promise<WorkspaceCopy> {
  const peers = await readView<Peer[]>("live");
  for (const peer of Array.isArray(peers) ? peers : []) {
    const row = peer.online ? peer.report?.needs_you?.find(r => r.copy?.id === id) : undefined;
    if (!row?.copy) continue;
    if (!peer.answer_workspaces?.includes(row.workspace)) {
      throw Error(allowHere(peer));
    }
    const { state } = await nativeAction(peer.fingerprint, "copy", { copy: id, ...decision }) as Pick<WorkspaceCopy, "state">;
    return { ...row.copy, state };
  }
  throw Error("It no longer waits: it was decided elsewhere, or its device is not reachable.");
}
const approveWorkspaceCopy: Api["approveWorkspaceCopy"] = (id, seal, leaveOut) => decideCopy(id, { approve: true, seal, leave_out: leaveOut });
const declineWorkspaceCopy: Api["declineWorkspaceCopy"] = id => decideCopy(id, { approve: false });

/** Decide on a change an agent of a laptop asks to make in a connector (ADR
 * 0702), through Android's confirmation. A laptop shows one only to a phone it lets decide. */
async function decideChange(id: string, decision: { approve: boolean; seal?: string }): Promise<ConnectorChangeState> {
  const peers = await readView<Peer[]>("live");
  const peer = Array.isArray(peers) ? peers.find(one => one.online && one.report?.needs_you?.some(row => row.change?.id === id)) : undefined;
  if (!peer) throw Error("It no longer waits: it was decided elsewhere, or its device is not reachable.");
  return await nativeAction(peer.fingerprint, "connector_change", { change: id, ...decision }) as ConnectorChangeState;
}
const approveConnectorChange: Api["approveConnectorChange"] = (id, seal) => decideChange(id, { approve: true, seal });
const declineConnectorChange: Api["declineConnectorChange"] = id => decideChange(id, { approve: false });

/** The list: the agents of read/live, then the Board's requests of read/needs. */
const getNeedsYou: Api["getNeedsYou"] = async () => {
  const [board, peers] = await Promise.all([readBoardNeeds(), readView<Peer[]>("live")]);
  return { ...board, rows: phoneNeedsRows(peers, board.rows) };
};

/** A Board request goes away through change/dismiss, as the Board's strip
 * dismisses it; an agent's row on this phone alone. */
const dismissNeedsYou: Api["dismissNeedsYou"] = async row => {
  if (!row.id.startsWith(AGENT_ROW)) return NEEDS_WRITES.dismissNeedsYou(row);
  putAway.add(row.id);
  return { dismissed: true };
};
const dismissNeedsYouRows: Api["dismissNeedsYouRows"] = async rows => {
  const board = rows.filter(row => !row.id.startsWith(AGENT_ROW));
  rows.forEach(row => { if (row.id.startsWith(AGENT_ROW)) putAway.add(row.id); });
  if (board.length) await NEEDS_WRITES.dismissNeedsYouRows(board);
  return { dismissed: rows.length };
};

/** The desktop list's cache key (components/home/needs-you.tsx `useNeedsYou`). */
const LIST_KEY = "tasks-needs-you";

/** The desktop's Needs you below, on the phone's views. A write there reads
 * the shell's counts again at once, and whenever the shell's reads change what
 * waits the list is read again, so the list and the counts agree. */
export function NeedsSource({ activity, children }: { activity: Activity; children: ReactNode }) {
  const { reload } = activity;
  // The desktop Needs you's readers and writers, each answered by the phone's
  // own views in the desktop function's shape (ADR 0556).
  const api = useMemo<LocalApi>(() => {
    const counted = <A extends unknown[], R>(write: (...args: A) => Promise<R>) =>
      (...args: A) => write(...args).finally(reload);
    return {
      getNeedsYou, answerQuestion: counted(NEEDS_WRITES.answerQuestion), dismissNeedsYou: counted(dismissNeedsYou),
      dismissNeedsYouRows: counted(dismissNeedsYouRows), answerAgentPrompt: counted(answerAgentPrompt),
      approveWorkspaceCopy: counted(approveWorkspaceCopy), declineWorkspaceCopy: counted(declineWorkspaceCopy),
      approveConnectorChange: counted(approveConnectorChange), declineConnectorChange: counted(declineConnectorChange),
    };
  }, [reload]);
  const waits = activity.rows.map(row => `${row.id}:${row.prompt?.id ?? ""}`).join("|");
  useEffect(() => { void revalidateCached(LIST_KEY); }, [waits]);
  return <PhoneSource api={api}>{children}</PhoneSource>;
}

/** Where the phone opens an entry: the session of an agent that waits, at its
 * prompt, as the shell's Running list does; else its Task. */
export function needsOpener(openTask: OpenTask, openSession: OpenSessionAt) {
  return (entry: NeedsYouEntry) => {
    const asker = (entry.rows as PhoneNeedsRow[]).find(row => row.asker)?.asker;
    if (asker) openSession(asker);
    else if (entry.task) openTask(entry.task);
  };
}

/** Home's Needs you: the desktop Home's list, its first entries and See all. */
export function HomeNeeds({ activity, openTask, openSession, seeAll }: {
  activity: Activity; openTask: OpenTask; openSession: OpenSessionAt; seeAll: (kind?: NeedsKind) => void;
}) {
  // A phone's column is too narrow for an entry on one line: its title and reason wrap there.
  const phone = useWidth(768) === false;
  return <section aria-labelledby="needs-you-title" className="grid min-w-0">
    <NeedsSource activity={activity}>
      <NeedsYou onOpenEntry={needsOpener(openTask, openSession)} onSeeAll={seeAll} dense={!phone} />
    </NeedsSource>
  </section>;
}

/** Opens Needs you on one reason, or on all of them: the desktop list reads
 * it from the address (`?needs=`), and Ranyar's page takes it out on leaving. */
export function linkReason(kind?: NeedsKind) {
  const url = new URL(window.location.href);
  url.searchParams.delete("show");
  if (kind) url.searchParams.set("needs", kind);
  else url.searchParams.delete("needs");
  window.history.replaceState(window.history.state, "", url);
}

/** Needs you: the desktop's whole list, with its reasons, search and pages.
 * A tablet opens a Task on the Board, in the desktop's drawer; a phone keeps
 * today's Task page here, whose Back returns to the list. */
export function Needs({ activity, openTask, openSession }: { activity: Activity; openTask: OpenTask; openSession: OpenSessionAt }) {
  const tablet = useWidth(768) === true;
  const [open, setOpen] = useState("");
  // Each visit starts on every reason, as the desktop's navigation does.
  useEffect(() => () => linkReason(), []);
  return <SatellitePage title="Needs you" description={NEEDS} width="medium">
    {open ? <Detail id={open} close={() => { setOpen(""); activity.reload(); }} />
      : <NeedsSource activity={activity}>
        {/* The desktop list pads its own rows to the page's edge. */}
        <div className="-mx-4 text-sm md:-mx-8">
          <NeedsYouView onOpenEntry={needsOpener(tablet ? openTask : setOpen, openSession)} />
        </div>
      </NeedsSource>}
  </SatellitePage>;
}
