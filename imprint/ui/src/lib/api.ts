import { API_BASE } from "./api-base";
import { requestRootApproval, type RootRequest } from "./root-approval";
import type { PinSpot } from "./pin-protocol";
import type { DemoBatch, DemoUsage } from "./demo-recording";

export type WorkspaceScope = {
  workspace: string; roots: string[];
  exclusions: { kind: "path" | "source"; path: string; recursive: boolean }[];
};
export type PurgePreview = {
  workspace: string; target: string; kind: "path" | "source"; recursive: boolean;
  chunks: number; sources: number; facts: number; applied: boolean;
  sample: { project: string; source: string }[];
};
export function getWorkspaceScope(workspace: string) {
  return fetchAPI<WorkspaceScope>(`/api/workspace/roots?workspace=${encodeURIComponent(workspace)}`);
}
export function changeWorkspaceRoot(body: { workspace: string; path: string; action: "add" | "remove" | "restore"; allow_overlap?: boolean; kind?: "path" | "source" }) {
  return fetchAPI<WorkspaceScope>("/api/workspace/roots", { method: "POST", body: JSON.stringify(body) });
}
export function purgeSources(body: { workspace: string; target: string; kind: "path" | "source"; recursive: boolean; apply?: boolean }) {
  return fetchAPI<PurgePreview>("/api/sources/purge", { method: "POST", body: JSON.stringify(body) });
}
/** What moving a project, or some of its sources, to another project changes (ADR 0036). */
export type ProjectMove = {
  workspace: string; project: string; target: string;
  /** The whole project moves: a merge when the target exists. */
  whole: boolean;
  chunks: number; sources: number; target_exists: boolean;
  sample: string[]; applied: boolean;
};
/** Preview a move; apply it with the workspace the preview returned. Without `sources` the whole project moves. */
export function moveProject(body: { project: string; target: string; sources?: string[]; workspace?: string; apply?: boolean }) {
  return fetchAPI<ProjectMove>("/api/projects/move", { method: "POST", body: JSON.stringify(body) });
}

export type ProjectAssociation = {
  source: string; project: string; origin: string; target: string;
  status: "suggested" | "accepted" | "rejected"; method: string; manual: boolean; stale: boolean;
  evidence: { start: number; end: number; text: string; method: string }[];
};
export type AssociationReview = {
  workspace: string; associations: ProjectAssociation[]; projects: string[];
  sources: { source: string; project: string; title: string }[];
};
export function getProjectAssociations(source?: string, project?: string) {
  const qs = new URLSearchParams({ limit: "1000" });
  if (source !== undefined) qs.set("source", source);
  if (project !== undefined) qs.set("project", project);
  return fetchAPI<AssociationReview>(`/api/projects/associations?${qs}`);
}
export function decideProjectAssociation(body: { workspace: string; source: string; project: string; target: string; status: "accepted" | "rejected" }) {
  return fetchAPI<AssociationReview>("/api/projects/associations", { method: "POST", body: JSON.stringify(body) });
}

const DASHBOARD_FRAGMENT = "dashboard";

/** Removes the `dashboard=` part from the address's fragment and returns its
 * value. Every other part, such as a tab (`#board`), stays exactly as written:
 * rebuilding the fragment with URLSearchParams would turn `board` into `board=`,
 * which names no tab. */
function takeSecretFromLocation(): string | null {
  if (typeof window === "undefined") return null;
  const parts = window.location.hash.replace(/^#/, "").split("&");
  const found = parts.find((part) => part.startsWith(`${DASHBOARD_FRAGMENT}=`));
  if (found === undefined) return null;
  const rest = parts.filter((part) => part !== found).join("&");
  window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}${rest ? `#${rest}` : ""}`);
  return new URLSearchParams(found).get(DASHBOARD_FRAGMENT) || null;
}

/** Per-launch secret for routes that act for the person (ADR 0320), from the
 * URL fragment the desktop app / ``imprint ui open`` set; never fetched over
 * HTTP. ``null`` when the page was opened without one. */
let dashboardSecret: string | null | undefined;

/** Server detail when a person-acting write lacks the launch secret (ADR 0320). */
const PERSON_ACTING_REFUSED = "Only the person's dashboard may do this";

/** What the page shows instead of that bare 403 (ADR 0330). */
export const PERSON_ACTING_CLOSED =
  "This page can only read. Reopen the dashboard from the desktop app or run istaryo ui open.";

function ensureDashboardSecret() {
  if (dashboardSecret !== undefined || typeof window === "undefined") return;
  // The layout's head script has usually moved it out of the address already.
  const early = window as Window & { __imprintDashboard?: string };
  const moved = early.__imprintDashboard;
  delete early.__imprintDashboard;
  dashboardSecret = moved !== undefined ? moved || null : takeSecretFromLocation();
  if (!dashboardSecret) refreshDesktopSecret();
}

/** The trusted desktop frame can ask again after a reload without a fragment
 * or when Try again started a replacement service (ADR 0368). */
export function refreshDesktopSecret(): boolean {
  try {
    const seeded = window.electronAPI?.personActingSecret?.();
    if (typeof seeded !== "string" || !seeded) return false;
    dashboardSecret = seeded;
    return true;
  } catch {
    return false; // Preload absent or IPC refused.
  }
}

/** The launch secret's header, for a request made outside ``fetchAPI``. */
export function personHeaders(): Record<string, string> {
  ensureDashboardSecret();
  return dashboardSecret ? { "X-Imprint-Dashboard": dashboardSecret } : {};
}

/** What a refused request says: the read-only notice when it lacked the launch secret. */
export function refusalMessage(status: number, body: Record<string, unknown>, fallback: string): string {
  const message = typeof body.detail === "string"
    ? body.detail
    : (typeof body.error === "string" ? body.error : fallback);
  return status === 403 && message === PERSON_ACTING_REFUSED ? PERSON_ACTING_CLOSED : message;
}

/** True when this page holds the launch secret and can act for the person. */
export function canActForPerson(): boolean {
  ensureDashboardSecret();
  return !!dashboardSecret;
}

async function fetchAPI<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...personHeaders(),
      ...init?.headers,
    },
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({})) as Record<string, unknown>;
    throw new ApiError(refusalMessage(res.status, detail, `Request failed (${res.status})`), detail, res.status);
  }
  return res.json();
}

/** A refused request, with the JSON body the server explained it in. */
export class ApiError extends Error {
  readonly body: Record<string, unknown>;
  /** The HTTP status; 0 where it was not kept. */
  readonly status: number;
  constructor(message: string, body: Record<string, unknown>, status = 0) {
    super(message);
    this.body = body;
    this.status = status;
  }
}

/** True when a decision was refused because what it was about changed
 * after the page showed it (ADR 0382): the page reads it again and asks. */
export function changedSinceShown(error: unknown): boolean {
  return error instanceof ApiError && error.body.code === "changed";
}

// ── Data endpoints ─────────────────────────────────────────────

import type {
  OverviewData,
  ProjectList,
  TopicOverviewData,
  TopicDetailData,
  TopicSort,
  SourceEntry,
  SourceLineage,
  SourcesData,
  SourceSummary,
  StatsData,
  ConfigSetting,
  ChatSession,
  ChatMessage,
  ChatAttachment,
  ChatStatus,
  ChatSummary,
  ChatEvent,
  IngestionJob,
  BackgroundTagging,
  QueueJob,
  QueueResponse,
  QueueHistory,
  GraphLens,
  GraphScopeData,
} from "./types";

export async function getOverview(filters?: Record<string, string[]>): Promise<OverviewData> {
  const params = new URLSearchParams();
  if (filters) {
    for (const [key, vals] of Object.entries(filters)) {
      vals.forEach((v) => params.append(key, v));
    }
  }
  const qs = params.toString();
  return fetchAPI(`/api/overview${qs ? `?${qs}` : ""}`);
}

/** Every project with its memory count and colour, largest first (GET /api/projects). */
export async function getProjects(): Promise<ProjectList> {
  const list = await fetchAPI<Partial<ProjectList>>("/api/projects");
  return { projects: Array.isArray(list?.projects) ? list.projects : [], total: list?.total ?? 0 };
}

export async function getProjectDetail(name: string) {
  return fetchAPI(`/api/project/${encodeURIComponent(name)}`);
}

export async function getNodes(params: {
  project?: string;
  type?: string;
  domain?: string;
  lang?: string;
  limit?: number;
  offset?: string;
}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") qs.set(k, String(v));
  });
  return fetchAPI(`/api/nodes?${qs}`);
}

export async function searchMemories(q: string, options: {
  limit?: number; project?: string; type?: string; mode?: "hybrid" | "semantic"; workspace?: string; signal?: AbortSignal;
} = {}) {
  const { signal, ...filters } = options;
  const params = new URLSearchParams({ q, limit: "30" });
  for (const [key, value] of Object.entries(filters)) if (value !== undefined && value !== "") params.set(key, String(value));
  return fetchAPI<{ nodes: import("./types").MemoryNode[] }>(`/api/search?${params}`, { signal });
}

export async function getNeighbors(id: string, k = 10) {
  return fetchAPI(`/api/neighbors?id=${encodeURIComponent(id)}&k=${k}`);
}

export async function getStats(): Promise<StatsData> {
  return fetchAPI("/api/stats");
}

export async function getVersion(): Promise<{ version: string }> {
  return fetchAPI("/api/version");
}

// ── Updates ─────────────────────────────────────────────────────

/** How this installation updates; see ADR 0023. */
export type UpdateMethod = "archive" | "windows-setup" | "macos-pkg";

export interface UpdateInfo {
  current?: string;
  latest?: string;
  name?: string;
  url?: string;
  published_at?: string;
  update_available?: boolean;
  method?: UpdateMethod;
  /** The update.channel setting the release was resolved on (ADR 0108). */
  channel?: "stable" | "dev";
  /** The release is a dev build. */
  prerelease?: boolean;
  /** Why this installation cannot update itself (container, source checkout). */
  unsupported?: string;
  /** An update started by this server is still running. */
  running: boolean;
  /** That update exited with an error. A successful exit hands over to the
   * installer or the server restart; the new version then serves. */
  failed: boolean;
  /** The Windows installer the updater handed over to, from its log: it
   * provisions the release and restarts this server, then closes its log. */
  installer?: "running" | "succeeded" | "failed";
  log: string[];
  error?: string;
  /** New releases install by themselves when nothing would be interrupted
   * (the update.auto setting, ADR 0175). */
  auto?: boolean;
  /** What the last automatic look found: what it waits for, or that it is installing. */
  auto_state?: string;
}

export function getUpdate(refresh = false) {
  return fetchAPI<UpdateInfo>(`/api/update${refresh ? "?refresh=true" : ""}`);
}

export function startUpdate() {
  return fetchAPI<{ started: boolean; target: string }>("/api/update", { method: "POST" });
}

// ── Recordings (ADR 0131) ───────────────────────────────────────

export type RecordingStatus = "recording" | "stopped" | "transcribing" | "ready" | "failed";
export interface Recording {
  id: string;
  title: string;
  project: string;
  /** The computer's audio was asked for, besides the microphone. */
  others: boolean;
  status: RecordingStatus;
  started_at: number;
  stopped_at: number | null;
  duration: number;
  error: string;
  memories: number;
  transcribed_at: number | null;
  audio_bytes: number;
  transcript: boolean;
}

export function getRecordings() {
  return fetchAPI<{ recordings: Recording[]; default_project: string }>("/api/recordings");
}

export function startRecording(body: { title: string; project: string; others: boolean; consent: boolean; workspace?: string }) {
  return fetchAPI<Recording>("/api/recordings", { method: "POST", body: JSON.stringify(body) });
}

/** The next piece of a recording's audio. */
export function sendRecordingAudio(id: string, data: Blob) {
  return fetchAPI<{ audio_bytes: number }>(`/api/recordings/${id}/audio`, {
    method: "POST", body: data, headers: { "Content-Type": "application/octet-stream" },
  });
}

export function stopRecording(id: string, duration?: number) {
  return fetchAPI<Recording & { job: QueuedJob | null }>(`/api/recordings/${id}/stop`, {
    method: "POST", body: JSON.stringify(duration === undefined ? {} : { duration }),
  });
}

export function transcribeRecording(id: string) {
  return fetchAPI<{ job: QueuedJob }>(`/api/recordings/${id}/transcribe`, { method: "POST" });
}

export function getRecordingTranscript(id: string) {
  return fetchAPI<{ text: string; speakers?: Record<string, string> }>(`/api/recordings/${id}/transcript`);
}

/** Rename a recording's speakers by key; the transcript and its memories follow (ADR 0180). */
export function renameRecordingSpeakers(id: string, speakers: Record<string, string>) {
  return fetchAPI<Recording & { speakers: Record<string, string> }>(`/api/recordings/${id}/speakers`, {
    method: "PATCH", body: JSON.stringify({ speakers }),
  });
}

export function recordingAudioUrl(id: string, download = false) {
  return `${API_BASE}/api/recordings/${id}/audio${download ? "?download=1" : ""}`;
}

export function deleteRecordingAudio(id: string) {
  return fetchAPI<Recording>(`/api/recordings/${id}/audio`, { method: "DELETE" });
}

export function deleteRecording(id: string) {
  return fetchAPI<{ deleted: boolean }>(`/api/recordings/${id}`, { method: "DELETE" });
}

// ── Organize (ADR 0130, 0132, 0133) ─────────────────────────────

export interface OrganizeProposal {
  workspace: string;
  /** The project the source came from; "" for memories stored without one. */
  origin: string;
  source: string;
  target: string;
  /** How the target was found: a registered folder path, the project's name, or the local model's quote. */
  method: "path" | "name" | "local-model";
  /** "strong" evidence moves by itself while organize.auto_move is on (ADR 0133). */
  strength: "strong" | "weak" | "";
  evidence: { quote: string }[];
  preview: string;
  /** A conversation's first question; "" for other sources. */
  title?: string;
  chunks: number;
  /** "auto": Organize moved it by itself; it can be undone. */
  status: "pending" | "accepted" | "rejected" | "auto";
  created_at: number;
  decided_at: number | null;
  updated_at?: number;
}
export interface OrganizeReview {
  workspace: string;
  proposals: OrganizeProposal[];
  profiles: { project: string; text: string; updated: number }[];
  last_run: { finished_at: number; summary: string } | null;
  /** organize.background and organize.auto_move, and when the last background pass finished. */
  background?: { enabled: boolean; auto_move: boolean; last_pass: number | null };
}

export function getOrganize() {
  return fetchAPI<OrganizeReview>("/api/organize");
}

/** A proposal by its key; `updated_at`, the version the page showed, makes
 * a decision apply only to that version (ADR 0382). */
export type OrganizeItem = { origin: string; source: string; updated_at?: number };
/** `code` is "changed" when the proposal changed after it was shown. */
export type OrganizeFailure = OrganizeItem & { error: string; code?: string };

/** `keepalive` lets a write leave while the page unloads. */
export function decideOrganize(workspace: string, items: OrganizeItem[], accept: boolean, init?: { keepalive?: boolean }) {
  return fetchAPI<{ decided: number; failed: OrganizeFailure[] }>(
    "/api/organize/decide", { method: "POST", body: JSON.stringify({ workspace, items, accept }), ...init });
}

/** Move sources Organize moved by itself back, and keep them there. */
export function undoOrganize(workspace: string, items: OrganizeItem[], init?: { keepalive?: boolean }) {
  return fetchAPI<{ undone: number; failed: OrganizeFailure[] }>(
    "/api/organize/undo", { method: "POST", body: JSON.stringify({ workspace, items }), ...init });
}

/** Return moved or kept proposals to review; a move is taken back first (ADR 0136). */
export function reopenOrganize(workspace: string, items: OrganizeItem[], init?: { keepalive?: boolean }) {
  return fetchAPI<{ reopened: number; failed: OrganizeFailure[] }>(
    "/api/organize/reopen", { method: "POST", body: JSON.stringify({ workspace, items }), ...init });
}

// ── Core memories (ADR 0129, 0143) ──────────────────────────────

export type CoreKind = "preference" | "instruction" | "fact";
export type CoreState = "proposed" | "active" | "retired";
/** "guideline": sent to every agent session while active; "record": a
 * specific statement kept for reference and search, never sent (ADR 0143). */
export type CoreTier = "guideline" | "record";
/** How a conflict was settled: the newer kept (the older retired), the older
 * kept (the newer retired) or both kept. */
export type CoreKeep = "newer" | "older" | "both";
/** An older core memory the newer one contradicts, and the model's reason. */
export interface CoreConflict {
  id: string;
  reason: string;
  /** "" while open. */
  resolution: "" | CoreKeep;
}
/** Where a core memory came from. One made from what the person decided when
 * an agent asked them names that decision: what was `asked` and `recommended`
 * is the agent's, `chose` and the `quote` are theirs (ADR 0696). */
export interface CoreEvidence {
  memory_id?: string; source?: string; project?: string; quote?: string;
  decision?: string; at?: string; asked?: string; recommended?: string; chose?: string;
}

export interface CoreMemory {
  id: string;
  text: string;
  kind: CoreKind;
  /** "*" for every project, else a project name. */
  scope: string;
  /** Records are only "active" (kept) or "retired"; guidelines are also "proposed". */
  state: CoreState;
  tier: CoreTier;
  /** A proposed guideline's: the id of the active guideline it would
   * replace; approving it retires that one. "" otherwise. */
  amends: string;
  /** A guideline's: the ids of the records it generalises; [] for records. */
  covers: string[];
  /** On the newer core memory: the older ones it contradicts. A record's
   * entry is open while its resolution is ""; a proposed rewrite's (its id is
   * the guideline it amends) while the proposal is still proposed. */
  conflicts: CoreConflict[];
  evidence: CoreEvidence[];
  /** "user", "agent" or "organize". */
  origin: string;
  created_at: number;
  updated_at: number;
  approved_at: number | null;
  /** The device it was recorded or written on. */
  device: string;
}
export interface CoreMemories {
  memories: CoreMemory[];
  /** Ranyar supplies scope choices from its synced Board and core memories. */
  projects?: string[];
  /** Tokens of guidelines each session receives. */
  budget: number;
  /** Tokens the active guidelines for every project take of it. */
  used: number;
  kinds: CoreKind[];
  max_text: number;
}

export function getCoreMemories() {
  return fetchAPI<CoreMemories>("/api/core");
}

/** Write a guideline, active at once; `covers` names the records it
 * generalises ("Make a guideline" from recorded core memories). */
export function addCoreMemory(text: string, kind: CoreKind, scope: string, covers?: string[]) {
  return fetchAPI<CoreMemory>("/api/core", {
    method: "POST", body: JSON.stringify({ text, kind, scope, ...(covers?.length ? { covers } : {}) }),
  });
}

/** Settle a record's open conflicts with the older records it contradicts:
 * keep the newer (the older ones retire), the older (this one retires) or
 * both. "open" undoes a settlement: what it retired comes back. */
export function resolveCoreConflict(id: string, keep: CoreKeep | "open", init?: { keepalive?: boolean }) {
  return fetchAPI<{ changed: CoreMemory[] }>(`/api/core/${encodeURIComponent(id)}/resolve`,
                                             { method: "POST", body: JSON.stringify({ keep }), ...init });
}

/** Edit, approve, retire or restore one; `state: "proposed"` returns a
 * proposal Organize made to the proposals (an undo, ADR 0136). Approving an
 * amendment retires the guideline it amends, and returning it to the
 * proposals restores that one, on the server. `updated_at`, the version the
 * page showed, makes the change apply only to that version: once it has
 * changed, the request fails with `changedSinceShown` true (ADR 0382). */
export function changeCoreMemory(id: string, change: Partial<Pick<CoreMemory, "text" | "kind" | "scope" | "state" | "updated_at">>,
                                 init?: { keepalive?: boolean }) {
  return fetchAPI<CoreMemory>(`/api/core/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(change), ...init });
}

// ── Skills and personas (ADRs 0168, 0169), built-in skills (ADR 0213) ──

export type SkillKind = "skill" | "persona";
export type SkillState = "active" | "disabled" | "retired";
export interface SkillItem {
  id: string;
  kind: SkillKind;
  name: string;
  description: string;
  hash: string;
  state: SkillState;
  /** user: written in Imprint; adopted: from a client's folder; client: first seen as an edit there;
   * builtin: ships with this release, read-only and never synced. */
  origin: "user" | "adopted" | "client" | "agent" | "builtin";
  device: string;
  created_at: number;
  updated_at: number;
  paths: string[];
  size: number;
  /** Another item of this kind and name holds it (two devices made it before they synced, or a fork replaces a built-in). */
  shadowed?: boolean;
  /** On a fork: the hash of the built-in it was made from. */
  forked_from?: string;
  /** On a fork: the id of the built-in it replaces. */
  fork_of?: string;
  /** On a built-in: the id of the fork that replaces it. */
  fork?: string;
  /** On a fork: this release changed the built-in since it was forked. */
  builtin_changed?: boolean;
  /** Only on a single item: its files by path. */
  files?: Record<string, string>;
}
export interface SkillVersion {
  hash: string;
  state: SkillState;
  device: string;
  updated_at: number;
  replaced_at: number;
  paths: string[];
}
export interface SkillFolder { kind: SkillKind; folder: string; clients: string[]; distribution?: string }
export interface SkillProblem { path: string; problem: string }
/** A folder in a WSL distribution that is not running: written once it runs (ADR 0301). */
export interface SkillWaiting { kind: SkillKind; folder: string; distribution: string }
/** What the last write into the clients' folders did. */
export interface SkillReport {
  folders: SkillFolder[];
  written: string[];
  removed: string[];
  taken: string[];
  kept: string[];
  problems: SkillProblem[];
  /** An older API omits it. */
  waiting?: SkillWaiting[];
  at: number;
  error?: string;
}
/** A skill or persona in a connected client's folder that Imprint does not keep. */
export interface FoundSkill {
  kind: SkillKind;
  name: string;
  path: string;
  folder: string;
  clients: string[];
  description: string;
  problem: string;
}
export interface Skills {
  items: SkillItem[];
  report: SkillReport | null;
  kinds: SkillKind[];
  main: Record<SkillKind, string>;
  max_name: number;
  max_description: number;
  max_file: number;
  max_total: number;
}

export function getSkills() {
  return fetchAPI<Skills>("/api/skills");
}

/** Write into the clients' folders now, take back edits made there, and list what they hold that Imprint does not. */
export function applySkills() {
  return fetchAPI<{ items: SkillItem[]; report: SkillReport; found: FoundSkill[] }>("/api/skills/apply", { method: "POST" });
}

/** One item with its files and history; a fork with its unified diff from the built-in (`difference`). */
export function getSkill(id: string) {
  return fetchAPI<SkillItem & { files: Record<string, string>; history: SkillVersion[]; difference: string }>(
    `/api/skills/${encodeURIComponent(id)}`);
}

/** Fork a built-in skill: the user's own copy, which replaces it everywhere. Returns the fork. */
export function forkSkill(id: string) {
  return fetchAPI<SkillItem & { report: SkillReport }>(`/api/skills/${encodeURIComponent(id)}/fork`, { method: "POST" });
}

/** Reset to built-in: remove the fork (given the fork's or the built-in's id). Returns the built-in. */
export function resetSkill(id: string) {
  return fetchAPI<SkillItem & { report: SkillReport }>(`/api/skills/${encodeURIComponent(id)}/reset`, { method: "POST" });
}

export function addSkill(body: { kind: SkillKind; name: string; description: string; instructions: string }) {
  return fetchAPI<SkillItem & { report: SkillReport }>("/api/skills", { method: "POST", body: JSON.stringify(body) });
}

/** Edit its files, change its state, or restore a version from this device's history.
 * `hash`, the version the page showed, is for a device that refuses an edit
 * to any other version (Ranyar's change/save-skill); this server takes the
 * edit as it comes, and the desktop page never sends it. */
export function changeSkill(id: string, change: { files?: Record<string, string>; state?: SkillState; restore?: string; hash?: string }) {
  return fetchAPI<SkillItem & { report: SkillReport }>(`/api/skills/${encodeURIComponent(id)}`,
    { method: "PATCH", body: JSON.stringify(change) });
}

export function adoptSkill(path: string, kind: SkillKind) {
  return fetchAPI<SkillItem>("/api/skills/adopt", { method: "POST", body: JSON.stringify({ path, kind }) });
}

/** Restart the dashboard server into the installed code (ADR 0050). */
export function restartServer() {
  return fetchAPI<{ restarting: boolean }>("/api/restart", { method: "POST" });
}

export async function getJobs(): Promise<{ jobs: IngestionJob[] }> {
  return fetchAPI("/api/jobs");
}

export async function getMemory(id: string, signal?: AbortSignal, workspace?: string) {
  const scope = workspace ? `?workspace=${encodeURIComponent(workspace)}` : "";
  return fetchAPI<import("./types").MemoryNode>(`/api/memory/${encodeURIComponent(id)}${scope}`, { signal });
}

export async function getTimeline(project = "", limit = 500) {
  const params = new URLSearchParams();
  if (project) params.set("project", project);
  params.set("limit", String(limit));
  return fetchAPI(`/api/timeline?${params}`);
}

// ── Topics ─────────────────────────────────────────────────────

/** One page of topics, searched by name and sorted on the server (ADR 0150). */
export async function getTopics(
  page: { q?: string; sort?: TopicSort; offset?: number; limit?: number } = {},
  filters?: Record<string, string[]>,
  signal?: AbortSignal,
): Promise<TopicOverviewData> {
  const params = new URLSearchParams();
  if (filters) {
    for (const [key, vals] of Object.entries(filters)) {
      vals.forEach((v) => params.append(key, v));
    }
  }
  if (page.q) params.set("q", page.q);
  if (page.sort) params.set("sort", page.sort);
  if (page.offset) params.set("offset", String(page.offset));
  if (page.limit) params.set("limit", String(page.limit));
  const qs = params.toString();
  return fetchAPI(`/api/topics${qs ? `?${qs}` : ""}`, { signal });
}

/** A topic's memories grouped by source; `project` limits them to one project.
 * With `limit` only that page of sources comes, optionally searched by `q`. */
export async function getTopicDetail(
  name: string, project?: string | null,
  page?: { offset?: number; limit?: number; q?: string }, signal?: AbortSignal,
): Promise<TopicDetailData> {
  const params = new URLSearchParams();
  if (project != null) params.set("project", project);
  if (page?.limit) params.set("limit", String(page.limit));
  if (page?.offset) params.set("offset", String(page.offset));
  if (page?.q) params.set("q", page.q);
  const qs = params.toString();
  return fetchAPI(`/api/topic/${encodeURIComponent(name)}${qs ? `?${qs}` : ""}`, { signal });
}

export type MigrateMode = "project" | "topic" | "source";
export type MigratePreview = {
  from: string; to: string; mode: MigrateMode;
  /** False when the target is a new workspace the run would create. */
  target_exists: boolean;
  /** Memories selected, each counted once. */
  total: number;
  /** Of those, how many the target already holds (rewritten, not duplicated). */
  existing: number;
  sources: number;
  projects: [string, number][];
  items: { value: string; memories: number; sources: number }[];
};
/** Count what copying or moving `values` between workspaces would take; changes nothing. */
export function previewMigrate(body: { from: string; to: string; mode: MigrateMode; values: string[] }, signal?: AbortSignal) {
  return fetchAPI<MigratePreview>("/api/migrate/preview", { method: "POST", body: JSON.stringify(body), signal });
}

/** A source's full snapshot in readable blocks, marked where `topic` applies. */
export async function readSource(params: { source: string; project?: string | null; topic?: string; workspace?: string }, signal?: AbortSignal) {
  const q = new URLSearchParams({ source: params.source });
  if (params.project != null) q.set("project", params.project);
  if (params.topic) q.set("topic", params.topic);
  if (params.workspace) q.set("workspace", params.workspace);
  return fetchAPI<import("./types").SourceRead>(`/api/sources/read?${q}`, { signal });
}

export async function getGraphScope(scope: string = "root", depth = 1, lens?: GraphLens): Promise<GraphScopeData> {
  const qs = new URLSearchParams({ scope, depth: String(depth) });
  if (lens) qs.set("lens", lens);
  return fetchAPI(`/api/graph?${qs}`);
}

// ── Sources ────────────────────────────────────────────────────

export async function listSources(params?: {
  project?: string;
  lang?: string;
  layer?: string;
  limit?: number;
}): Promise<SourcesData> {
  const qs = new URLSearchParams();
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
  }
  const q = qs.toString();
  return fetchAPI(`/api/sources${q ? `?${q}` : ""}`);
}

/** The most sources one listing asks for; the dashboard lists them all and
 * pages, filters and sorts in the browser (ADR 0139). */
export const SOURCE_LIMIT = 100_000;

/** A listed source with its snapshot's kind ("conversation", "text",
 * "extracted", "url", "inline"; "" without a snapshot) and time (0 without). */
export type SourceRow = SourceEntry & { kind?: string; updated?: number };

/** Every source of the workspace, or of one project with its linked sources. */
export async function listAllSources(project?: string): Promise<{ sources: SourceRow[]; total: number }> {
  const data = await listSources({ project, limit: SOURCE_LIMIT });
  const sources = Array.isArray(data?.sources) ? data.sources : [];
  return { sources, total: sources.length };
}

export async function getSourceSummary(sourceKey: string, project = ""): Promise<SourceSummary> {
  const params = new URLSearchParams();
  if (project) params.set("project", project);
  const q = params.toString();
  return fetchAPI(`/api/sources/summary/${encodeURIComponent(sourceKey)}${q ? `?${q}` : ""}`);
}

export async function getSourceLineage(sourceKey: string): Promise<SourceLineage> {
  return fetchAPI(`/api/source/${encodeURIComponent(sourceKey)}`);
}

// ── Knowledge graph ─────────────────────────────────────────────

export async function getKG(subject = "", limit = 200) {
  const params = new URLSearchParams();
  if (subject) params.set("subject", subject);
  params.set("limit", String(limit));
  return fetchAPI(`/api/kg?${params}`);
}

// ── Workspaces ──────────────────────────────────────────────────

export async function getWorkspaces() {
  return fetchAPI<{ active: string; workspaces: string[] }>("/api/workspaces");
}

export async function switchWorkspace(name: string) {
  return fetchAPI("/api/workspace/switch", {
    method: "POST",
    body: JSON.stringify({ workspace: name }),
  });
}

export async function createWorkspace(name: string) {
  return fetchAPI<{
    ok: boolean;
    created: boolean;
    active: string;
    workspaces: string[];
  }>("/api/workspace/create", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function deleteWorkspace(
  name: string,
  onEvent: (ev: Record<string, unknown>) => void,
): AbortController {
  return streamCommand("workspace", { action: "delete", name, force: true }, onEvent);
}

/** What deleting a workspace takes and no wipe does. `chats` is null when they
 * cannot be counted; `running` says why it cannot be deleted now. */
export type WorkspaceHeld = { workspace: string; chats: number | null; sessions: number; running: string | null };

export async function getWorkspaceHeld(name: string) {
  return fetchAPI<WorkspaceHeld>(`/api/workspace/held?workspace=${encodeURIComponent(name)}`);
}

export function wipeWorkspace(
  name: string,
  all: boolean,
  onEvent: (ev: Record<string, unknown>) => void,
): AbortController {
  const body: Record<string, unknown> = { force: true };
  if (all) body.all = true;
  else body.workspace = name;
  return streamCommand("wipe", body, onEvent);
}

export function migrateContent(
  params: {
    from: string;
    to: string;
    project?: string;
    topic?: string;
    source?: string;
    /** Copy instead of move: the source workspace keeps its memories. */
    copy?: boolean;
    dryRun?: boolean;
  },
  onEvent: (ev: Record<string, unknown>) => void,
): ReturnType<typeof streamCommand> {
  return streamCommand(
    "migrate",
    {
      from: params.from,
      to: params.to,
      project: params.project,
      topic: params.topic,
      source: params.source,
      copy: params.copy,
      dry_run: params.dryRun,
    },
    onEvent,
  );
}

export function retagMemories(
  params: { project?: string; all?: boolean; dryRun?: boolean },
  onEvent: (ev: Record<string, unknown>) => void,
): AbortController {
  return streamCommand(
    "retag",
    {
      project: params.project,
      all: params.all,
      dry_run: params.dryRun,
    },
    onEvent,
  );
}

// ── Chat ────────────────────────────────────────────────────────

export async function getChatStatus() {
  return fetchAPI<ChatStatus>("/api/chat/status");
}

export async function getChatSessions() {
  return fetchAPI<{ sessions: ChatSession[] }>("/api/chat/sessions");
}

export async function createChatSession() {
  return fetchAPI<ChatSession>("/api/chat/sessions", { method: "POST" });
}

export async function getChatSession(id: string) {
  return fetchAPI<ChatSession & { messages: ChatMessage[]; summary?: ChatSummary | null }>(
    `/api/chat/sessions/${encodeURIComponent(id)}`);
}

export async function deleteChatSession(id: string) {
  return fetchAPI(`/api/chat/sessions/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

export async function renameChatSession(id: string, title: string) {
  return fetchAPI(`/api/chat/sessions/${encodeURIComponent(id)}/rename`, {
    method: "POST",
    body: JSON.stringify({ title }),
  });
}

/** Stream one reply; resolves when the server closes the stream. Aborting
 * `signal` stops the reply (the server keeps what was already streamed) and
 * rejects with an AbortError. */
/** Ask in a chat and watch the reply. Aborting `signal` only stops watching:
 * the reply goes on in the API until it is answered or stopped (ADR 0145).
 * Files go with the message as {name, mime, data} (base64); a refused one
 * rejects with the API's reason. */
export async function streamChat(
  sessionId: string,
  message: string,
  onEvent: (ev: ChatEvent) => void,
  signal: AbortSignal,
  attachments: { name: string; mime: string; data: string }[] = [],
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, message, ...(attachments.length ? { attachments } : {}) }),
    signal,
  });
  await readChatEvents(res, onEvent);
}

/** Watch the reply being written in a chat, from its first event. */
export async function followChat(sessionId: string, onEvent: (ev: ChatEvent) => void, signal: AbortSignal): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat/sessions/${encodeURIComponent(sessionId)}/reply`, { signal });
  await readChatEvents(res, onEvent);
}

/** The user's stop: the one thing that cancels a chat reply. */
export async function stopChat(sessionId: string): Promise<void> {
  await fetch(`${API_BASE}/api/chat/sessions/${encodeURIComponent(sessionId)}/stop`, { method: "POST" }).catch(() => {});
}

/** Answer the question the chat's reply waits on (ADR 0159). Throws with the API's reason when it is refused. */
export async function answerChat(sessionId: string, id: string, answer: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat/sessions/${encodeURIComponent(sessionId)}/answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id, answer }),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.error || `Request failed (${res.status})`);
  }
}

async function readChatEvents(res: Response, onEvent: (ev: ChatEvent) => void) {
  if (!res.ok || !res.body) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(detail.error || `Request failed (${res.status})`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";
    for (const line of lines) {
      if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)) as ChatEvent);
    }
  }
}

// ── Config ──────────────────────────────────────────────────────

/** The dashboard's mode and whether tutorials start by themselves (ADRs 0182, 0183).
 * The person-acting secret arrives out-of-band in the URL fragment (ADR 0320). */
export async function getUiState() {
  return fetchAPI<{ mode?: string; tutorials?: boolean; board?: boolean }>("/api/ui");
}

/** The simple dashboard's settings (ADR 0182): plain choices over the same keys. */
export type SimpleItem = { id: string; title: string; desc: string; desktop: boolean } & (
  | { kind: "switch"; on: boolean; locked: string; keys: string[] }
  | { kind: "choice"; selected: number | null; locked: string; keys: string[];
      options: { label: string; detail: string; unavailable: string; working?: boolean }[] }
  | { kind: "link"; href: string; label: string }
  | { kind: "theme" }
  | { kind: "connections" }
  | { kind: "report"; ok: boolean; lines: string[]; note: string }
);
export type SimpleGroup = { id: string; title: string; desc: string; advanced: { id: string; title: string }[]; items: SimpleItem[] };
export async function getSimpleSettings() {
  return fetchAPI<{ groups: SimpleGroup[] }>("/api/settings/simple");
}
export async function applySimpleSetting(id: string, choice: { on: boolean } | { option: number }) {
  return fetchAPI<{ ok: boolean; keys: string[]; groups: SimpleGroup[] }>(`/api/settings/simple/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify(choice),
  });
}

/** A model server or company API the person added (imprint/connections.py). Its key is never sent here:
 * `key_in` says where it is kept ("" without one), `key_from_env` which variable stands in for it. */
export type ModelConnection = {
  id: string; name: string; kind: string; kind_title: string; url: string; host: string; model: string;
  context: number; max_tokens: number; key_in: "" | "keychain" | "file"; key_from_env: string;
  used_by: ("chat" | "recaps")[]; exposed: boolean;
};
export type ModelConnections = {
  connections: ModelConnection[];
  kinds: { id: string; title: string; url: string }[];
  defaults: { context: number; max_tokens: number };
};
/** What the form sends. Leaving `key` out keeps the saved one; "" removes it. */
export type ModelConnectionFields = {
  kind: string; name: string; url?: string; key?: string; model: string; context?: number; max_tokens?: number; use?: string[];
};
export type ModelConnectionTest = { ok: boolean; text: string; models: { id: string; context: number | null }[] };
export async function getConnections() {
  return fetchAPI<ModelConnections>("/api/connections");
}
export async function saveConnection(fields: ModelConnectionFields, id?: string) {
  return fetchAPI<ModelConnections & { id: string }>(id ? `/api/connections/${encodeURIComponent(id)}` : "/api/connections", {
    method: id ? "PUT" : "POST",
    body: JSON.stringify(fields),
  });
}
export async function testConnection(fields: Partial<ModelConnectionFields>, id?: string) {
  return fetchAPI<ModelConnectionTest>("/api/connections/test", { method: "POST", body: JSON.stringify({ ...fields, id }) });
}
export async function removeConnection(id: string) {
  return fetchAPI<ModelConnections & { stopped: string[] }>(`/api/connections/${encodeURIComponent(id)}`, { method: "DELETE" });
}

/** A service agents read through Istaryo (imprint/connectors). What signs in is never sent here. `offered` is
 * what a server says can be asked for, `scopes` what the next sign-in asks, `granted` what the last one gave. */
export type Connector = {
  id: string; name: string; kind: string; url: string; reads: string;
  /** Agents of every workspace use it, not only those of the open one. */
  shared: boolean;
  /** The person's own Google client it signs in with. */
  google_client: string;
  scopes: string[]; offered: string[]; granted: string[];
  /** It needs no sign-in. */
  open: boolean;
  /** Agents can read it. */
  ready: boolean;
  /** Agents may ask the person to change things in it (ADR 0702), and what that could be. */
  writes: boolean; changes: string;
  /** What to suggest asking the service for so that they can, and what the sign-in there is allows beyond reading. */
  adds: string[]; wider: string[];
  /** Whose sign-in it is, where the service said so. */
  account: string;
  kept_in: "" | "keychain" | "file"; signed_in_at: number | null;
  /** Why it must be signed in to again. */
  problem: string;
  /** A sign-in waits for the browser; `error` is what went wrong with the last one. */
  waiting: boolean; error: string;
  /** That sign-in is one that lets agents ask to change things. */
  asks_changes: boolean;
};
export type Connectors = {
  /** The open workspace, and how many there are. */
  workspace: string; workspaces: number;
  /** Those of the open workspace and the shared ones. */
  connectors: Connector[];
  /** Those of the other workspaces, whose names are taken as well. */
  elsewhere: { name: string; workspace: string }[];
  /** Those the open workspace's agents read through a paired device that signed in, and whether it is linked now. */
  paired: { id: string; name: string; kind: string; ready: boolean; device: string; online: boolean }[];
  /** The paired devices whose agents may read `connectors` through this one. */
  lent_to: string[];
  services: { id: string; title: string; reads: string }[];
  /** One for each Google account; `used_by` has the names of its connectors, in any workspace. */
  google_clients: { id: string; used_by: string[] }[];
};
export async function getConnectors() {
  return fetchAPI<Connectors>("/api/connectors");
}
/** `google` names the client a Google service signs in with; its secret only when Istaryo does not have it yet. */
export async function addConnector(fields: {
  kind: string; name: string; workspace: string; url?: string; google?: { client_id: string; client_secret?: string };
}) {
  return fetchAPI<Connectors & { id: string }>("/api/connectors", { method: "POST", body: JSON.stringify(fields) });
}
/** Another client ID ends the sign-ins of the connectors that used `id`. */
export async function changeGoogleClient(id: string, client_id: string, client_secret: string) {
  return fetchAPI<Connectors>(`/api/connectors/google/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ client_id, client_secret }) });
}
/** For the agents of every workspace, or only for those of `workspace`. */
export async function shareConnector(id: string, shared: boolean, workspace: string) {
  return fetchAPI<Connectors>(`/api/connectors/${encodeURIComponent(id)}/shared`, { method: "PUT", body: JSON.stringify({ shared, workspace }) });
}
/** Begins a sign-in; `url` is the service's page for it. */
export async function startSignIn(id: string, scopes?: string[]) {
  return fetchAPI<{ url: string }>(`/api/connectors/${encodeURIComponent(id)}/sign-in`, { method: "POST", body: JSON.stringify({ scopes }) });
}
/** Whether agents may ask to change things in it. `url` is the page of the sign-in that takes, "" when it is done. */
export async function letConnectorChange(id: string, on: boolean, scopes?: string[]) {
  return fetchAPI<Connectors & { url: string }>(`/api/connectors/${encodeURIComponent(id)}/changes`, { method: "PUT", body: JSON.stringify({ on, scopes }) });
}
export async function cancelSignIn(id: string) {
  return fetchAPI<Connectors>(`/api/connectors/${encodeURIComponent(id)}/sign-in`, { method: "DELETE" });
}
/** `confirmed`: the service said it forgot the sign-in too. */
export async function signOutConnector(id: string) {
  return fetchAPI<Connectors & { confirmed: boolean }>(`/api/connectors/${encodeURIComponent(id)}/sign-out`, { method: "POST" });
}
export async function removeConnector(id: string) {
  return fetchAPI<Connectors & { confirmed: boolean }>(`/api/connectors/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function getConfig() {
  return fetchAPI<{ settings: ConfigSetting[] }>("/api/config");
}

export async function setConfigValue(
  key: string,
  value: unknown,
  stopgap?: { until_tasks?: string; until_date?: string; until_commits?: string },
) {
  return fetchAPI<{ ok: boolean; value: unknown; stopgap?: unknown }>(`/api/config/${encodeURIComponent(key)}`, {
    method: "PUT",
    body: JSON.stringify({ value, ...stopgap }),
  });
}

/** Remove the config.json override so the env var or default applies. */
export async function resetConfigValue(key: string) {
  return fetchAPI<{ ok: boolean; removed: boolean }>(`/api/config/${encodeURIComponent(key)}`, { method: "DELETE" });
}

// ── Queue / Commands ───────────────────────────────────────────

/** A field of a command in the catalog; `key` is the body key the API maps
 * to the command's CLI arguments. */
export type CommandField =
  | { key: string; label: string; kind: "path"; browse: "dir" | "any"; required?: boolean }
  | { key: string; label: string; kind: "text"; placeholder?: string; required?: boolean; suggest_projects?: boolean }
  | { key: string; label: string; kind: "switch"; hint: string }
  | { key: string; label: string; kind: "project" }
  /** One of the catalog's clients, or "all". */
  | { key: string; label: string; kind: "client" };

/** A command the Commands page offers (imprint/commands.py). */
export type CatalogCommand = {
  name: string;
  label: string;
  description: string;
  group: string;
  fields: CommandField[];
  /** Sent with every run: the CLI subcommand this entry stands for. */
  fixed?: Record<string, string>;
  /** What running it removes; the page asks before it runs. */
  confirm?: string;
};

/** A WSL profile a client is registered in, such as "WSL Ubuntu-26.04 (bob)".
 * A `custom` one is for another user or home than the distribution's default,
 * which only `istaryo wsl setup` can enroll. In an `unfinished` one setup
 * failed: the client is not connected there, and disconnecting it removes
 * what setup left. */
export type WslPlace = { name: string; custom?: boolean; unfinished?: boolean };

/** An AI client the CLI connects to (`imprint clients --json`). `connected`
 * is this device's own profile; `wsl_places` are the WSL profiles this
 * installation registered it in;
 * `shared_with` names the clients that register through the same files, so
 * disconnecting one also disconnects them (ChatGPT Desktop shares Codex's
 * profile). */
export type ClientTarget = { name: string; label: string; connected: boolean; error?: string; wsl_places?: WslPlace[]; shared_with?: string[] };

export type CommandCatalog = { commands: CatalogCommand[]; clients: ClientTarget[] };

export async function getCommandCatalog() {
  return fetchAPI<CommandCatalog>("/api/commands");
}

/** One distribution's default-user profile: each WSL target's directory
 * there ("" when the client has none) and whether it is enrolled. */
export type WslDistribution = {
  distribution: string;
  home?: string;
  /** The probe failed, for example because the distribution cannot start. */
  error?: string;
  clients: { name: string; profile: string; enrolled: boolean }[];
};

/** POST /api/wsl: `imprint wsl list --json` on a Windows runtime. */
export type WslListing =
  | { supported: false; platform: string }
  | { supported: true; targets: { name: string; label: string }[]; distributions: WslDistribution[]; error?: string };

/** Probes every WSL distribution, which can start stopped ones: a POST, which no GET reaches (ADR 0367). */
export async function probeWslProfiles() {
  return fetchAPI<WslListing>("/api/wsl", { method: "POST" });
}

/** What queueing a command returns. `merged`: an identical job was already
 * waiting, and this is its ID; nothing new was queued (ADR 0068). */
export type QueuedJob = { job_id: string; position: number; merged?: boolean };

/** Queue a CLI command. An ingest or refresh outside the workspace's roots
 * asks the user to approve the root first and is then submitted again; it
 * fails with the server's refusal when the user declines. */
export async function enqueueCommand(
  command: string,
  body: Record<string, unknown>,
): Promise<QueuedJob> {
  try {
    return await fetchAPI(`/api/commands/${command}`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  } catch (error) {
    if (!(error instanceof ApiError) || error.body.code !== "root_not_approved") throw error;
    if (!(await requestRootApproval(error.body as RootRequest))) throw error;
    return enqueueCommand(command, body);
  }
}

/** Queue a finished job again: same command, arguments and workspace
 * (POST /api/jobs/{id}/retry). Like enqueueCommand it joins an identical
 * waiting job, and asks to approve a root the workspace no longer has. */
export async function retryJob(jobId: string): Promise<QueuedJob & { retry_of: string }> {
  try {
    return await fetchAPI(`/api/jobs/${encodeURIComponent(jobId)}/retry`, { method: "POST", body: JSON.stringify({}) });
  } catch (error) {
    if (!(error instanceof ApiError) || error.body.code !== "root_not_approved") throw error;
    if (!(await requestRootApproval(error.body as RootRequest))) throw error;
    return retryJob(jobId);
  }
}

export async function cancelJob(
  jobId: string,
): Promise<{ ok: boolean; was_running?: boolean; error?: string }> {
  return fetchAPI(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function getQueue(recentLimit = 20): Promise<QueueResponse> {
  return fetchAPI(`/api/queue?recent_limit=${recentLimit}`);
}

/** One page of finished jobs, newest first. `before` is the previous
 * page's `next`; `status` keeps one outcome; `bounds` (period starts in epoch seconds, newest first)
 * adds `counts` per period and for everything older. */
export async function getQueueHistory({ limit = 25, before, bounds, status }: {
  limit?: number; before?: string | null; bounds?: number[]; status?: "done" | "failed" | "cancelled";
} = {}): Promise<QueueHistory> {
  const query = new URLSearchParams({ limit: String(limit) });
  if (status) query.set("status", status);
  if (before) query.set("before", before);
  if (bounds?.length) query.set("bounds", bounds.map((b) => Math.floor(b)).join(","));
  return fetchAPI(`/api/queue/history?${query}`);
}

/** Start background tagging again after a cancel or a failure. */
export async function resumeBackgroundTagging(): Promise<BackgroundTagging> {
  return fetchAPI("/api/queue/background/resume", { method: "POST", body: JSON.stringify({}) });
}

export async function getJobDetail(jobId: string): Promise<QueueJob> {
  return fetchAPI(`/api/jobs/${encodeURIComponent(jobId)}`);
}

/** Attach an SSE stream for a job's live output.
 *
 * Returns an AbortController whose abort() closes the stream **without**
 * cancelling the job itself. To cancel, call cancelJob(jobId) instead.
 *
 * Events come as the job emits them, with a final `end` when the stream
 * closes and the request was not aborted. A `done` comes first unless the
 * connection dropped, as when the dashboard restarts, so a caller that needs
 * the outcome asks getJobDetail after an `end` without one.
 */
export function tailJobStream(
  jobId: string,
  onEvent: (ev: Record<string, unknown>) => void,
): AbortController {
  const ctrl = new AbortController();
  const ended = () => { if (!ctrl.signal.aborted) onEvent({ type: "end" }); };
  fetch(`${API_BASE}/api/jobs/${encodeURIComponent(jobId)}/stream`, {
    signal: ctrl.signal,
  })
    .then(async (res) => {
      const reader = res.body?.getReader();
      if (!reader) {
        ended();
        return;
      }
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          if (line.startsWith("data: ")) {
            try {
              onEvent(JSON.parse(line.slice(6)));
            } catch {}
          }
        }
      }
      ended();
    })
    .catch(() => {
      // An aborted stream belongs to a caller that has gone; one that
      // dropped on its own says so here, since its last event may not have
      // been the job's done.
      ended();
    });
  return ctrl;
}

/** Legacy helper — enqueues a command, streams its output, and returns an
 *  AbortController whose abort() **cancels the job** (SIGTERM→SIGKILL the
 *  whole process group, so any in-flight LLM tagger call dies with it).
 *  Set cancelOnAbort=false to detach on navigation; cancel() still cancels.
 *  Once the submission is accepted it emits a `queued` event naming the
 *  job; when the submission joined an identical waiting job, a `merged`
 *  event comes too and cancelling then cancels that shared job.
 */
export function streamCommand(
  command: string,
  body: Record<string, unknown>,
  onEvent: (ev: Record<string, unknown>) => void,
  cancelOnAbort = true,
): AbortController & { cancel: () => void } {
  const ctrl = Object.assign(new AbortController(), { cancel: () => {} });
  let cancelled = false;
  let jobId: string | null = null;
  let tail: AbortController | null = null;

  enqueueCommand(command, body)
    .then(({ job_id, position, merged }) => {
      jobId = job_id;
      if (ctrl.signal.aborted) {
        if (cancelled) cancelJob(job_id).catch(() => {});
        return;
      }
      onEvent({ type: "queued", job_id, position, merged: Boolean(merged) });
      if (merged) onEvent({ type: "merged", job_id, position });
      tail = tailJobStream(job_id, onEvent);
    })
    .catch((err) => {
      if (!ctrl.signal.aborted) onEvent({ type: "error", error: String(err) });
    });

  ctrl.cancel = () => {
    if (cancelled) return;
    cancelled = true;
    ctrl.abort();
    if (jobId) cancelJob(jobId).catch(() => {});
  };
  ctrl.signal.addEventListener("abort", () => {
    tail?.abort();
    if (cancelOnAbort && !cancelled) ctrl.cancel();
  });
  return ctrl;
}

// ── Sync ────────────────────────────────────────────────────────

export async function syncExport(workspace?: string, output?: string) {
  return fetchAPI("/api/sync/export", {
    method: "POST",
    body: JSON.stringify({ workspace, output }),
  });
}

export async function syncImport(path: string, workspace?: string) {
  return fetchAPI("/api/sync/import", {
    method: "POST",
    body: JSON.stringify({ path, workspace }),
  });
}

// ── Filesystem browser ─────────────────────────────────────────

export type FsEntry = {
  name: string;
  is_dir: boolean;
  abs_path: string;
};

/** A named place in the server's filesystem: a root or a breadcrumb. */
export type FsLocation = { label: string; path: string };

export type FsListing = {
  path: string;
  parent: string | null;
  is_file: boolean;
  entries: FsEntry[];
  /** From the filesystem root down to `path`, in the server's path syntax. */
  crumbs: FsLocation[];
  error?: string;
};

export async function getFsRoots(): Promise<{
  roots: FsLocation[];
  platform: string;
  wsl: boolean;
}> {
  return fetchAPI("/api/fs/roots");
}

export async function listFs(
  path: string,
  showHidden = false,
): Promise<FsListing> {
  const params = new URLSearchParams();
  if (path) params.set("path", path);
  if (showHidden) params.set("show_hidden", "true");
  const res = await fetch(`${API_BASE}/api/fs/list?${params}`);
  const data = (await res.json().catch(() => ({ error: res.statusText }))) as
    | FsListing
    | { error: string };
  if (!res.ok) {
    return {
      path,
      parent: null,
      is_file: false,
      entries: [],
      crumbs: [],
      error: (data as { error: string }).error || res.statusText,
    };
  }
  return data as FsListing;
}

// ── SSE stream ──────────────────────────────────────────────────

export function connectSSE(onUpdate: (version: number) => void): EventSource {
  const es = new EventSource(`${API_BASE}/api/stream`);
  es.addEventListener("update", (e) => {
    try {
      const data = JSON.parse((e as MessageEvent).data);
      onUpdate(data.version);
    } catch {}
  });
  return es;
}

// ── Agents (ADR 0117) ──────────────────────────────────────────

/** One MCP server process: the session of one client. */
/** Who started a session, as its client reports it (ADR 0661). `known` names the parent's conversation, and its session
 * where this device lists it; `unknown`: its client says another session started it, not which; `unreported`: its client
 * never says; `person`: no other session. Null until its transcript was read. It gives no control over the session. */
export type SessionParent = {
  state: "person" | "known" | "unknown" | "unreported" | "dispatcher"; relation?: "child" | "fork" | null;
  conversation?: string; session?: string; name?: string | null; run?: string;
};
/** The sub-agents a session started, and theirs: the last ones used, first (ADR 0661). Null where that is not known. */
export type SessionChildren = {
  count: number; tokens: number; last_at: number | null;
  recent: { id: string; label: string | null; last_at: number | null; tokens: number; session: string | null }[];
};
export type AgentSession = {
  id: string; pid: number; client: string | null; client_version: string | null;
  directory: string | null; workspace: string | null;
  started_at: number; last_seen: number; ended_at: number | null; connected: boolean;
  calls: number; errors: number; last_tool: string | null;
  /** The session on the Board and the name its agent chose (ADR 0216), once it used the Board. */
  board_session?: string | null; agent_name?: string | null;
  /** What Live knows of it (ADR 0233): its project, the Tasks it claimed, a Dispatched run's outcome, its model and
   * tokens (read once from a finished session's transcript), and its conversation in Imprint once learned. */
  project?: string; tasks?: string[]; outcome?: string | null; dispatched_role?: string | null; model?: string | null;
  tokens?: { new_input: number; cached_input: number; output: number } | null;
  conversation?: { source: string; project: string } | null;
  parent?: SessionParent | null; children?: SessionChildren | null;
  /** What it and its sub-agents used, with an estimate at API prices (ADRs 0661, 0662); null where nothing was recorded. */
  usage?: UsageFigures | null;
  /** A Cursor session Imprint hosted: History opens its record and can reopen it (ADR 0283). */
  hosted?: boolean; reopenable?: boolean;
  /** An ended terminal Claude Code conversation that can go on as a hosted session (ADR 0530). */
  continuable?: boolean;
};
export type AgentClient = { client: string; sessions: number; connected: number; calls: number; errors: number; last_seen: number };
export type AgentCall = {
  id: number; session_id: string; tool: string; started_at: number; duration_ms: number;
  ok: number; error: string | null; arguments: string | null; result_chars: number | null;
};

/** One page of agent sessions (ADR 0151): `running` (connected, first page
 * only), `sessions` (the rest by last activity), `next` (pass as `before`
 * for the page after), `total` (matching history) and `clients` (totals of
 * every session). */
export type AgentsPage = { running: AgentSession[]; sessions: AgentSession[]; next: string | null; total: number; clients: AgentClient[];
  /** What History's project and agent filters offer. */
  options?: { projects: string[]; agents: string[] } };
/** What a running agent is doing, by rule from its transcript (ADR 0233). */
export type LiveActivity = {
  kind: "editing" | "building" | "testing" | "running" | "reading" | "web" | "imprint" | "board" | "delegating" | "asking"
    | "thinking" | "waiting" | "idle" | "other";
  label: string; detail: string; since: number;
  /** A call without a result for a minute: it may be waiting for approval. */
  long: boolean;
  /** When it needs the person's answer (ADR 0246): by which rule, what it asks, its choices and where to answer.
   * `subagent`: one in the background, which only the terminal can answer now (ADR 0692). */
  rule?: "choice" | "permission" | "question" | "subagent"; question?: string | null; options?: string[]; hint?: string;
  /** The prompt its client shows, which the dashboard can answer (ADR 0249). */
  prompt?: AgentPrompt;
};
/**
 * A permission prompt or question Claude Code shows, recorded by Imprint's PermissionRequest hook (ADR 0249),
 * a Cursor CLI shell or MCP call about to be asked in its terminal (`client: "cursor"`, ADR 0277), a Codex
 * approval request about to be asked in its terminal, Allow or Deny only (`client: "codex"`, ADR 0533), or the
 * request or question of a session this device hosts (`hosted`, ADR 0281).
 */
export type AgentPrompt = {
  id: string; tool: string; kind: "permission" | "question"; description: string | null; preview: string;
  questions: { question: string; header: string; multi: boolean; options: { label: string; description: string }[] }[];
  /** What "Allow always" adds, in words: Claude Code's own suggestions, or for a hosted session Cursor's allowlist entry. */
  suggestions: string[]; created_at: number;
  /** When it stops waiting; none for a hosted session's, which waits as long as its turn. */
  expires_at: number | null; answered?: boolean;
  session?: string; cwd?: string | null;
  /** Cursor's: Deny here, Allow only in its terminal, whose prompt shows once this closes (`expires_at`).
   * Codex's: Allow or Deny here until it closes, then its terminal asks.
   * `terminal_waits`: so does Claude Code's for a subagent in the background (ADR 0692), and `remote_control`:
   * it waits here for long, because remote control was turned on for its session. */
  client?: "codex" | "cursor" | "grok" | "opencode" | null; terminal_allow?: boolean | null; terminal_waits?: boolean | null; remote_control?: boolean | null; answered_from?: string | null;
  /** The hosted session it belongs to (ADR 0281): answered with its client's own choices, a question with Skip. */
  hosted?: string | null; project?: string | null;
  /** The entries Cursor adds to its allowlist when Allow always is chosen, as it names them (`Shell(echo)`). */
  allowlist?: string[] | null;
  /** An "always" that ends with the session, as its client words it (Grok, OpenCode). */
  always?: string | null;
  /** Its client's own choices, by name and kind (`allow_once`, `allow_always`, `reject_once`). */
  options?: { name: string; kind: string }[] | null;
};
export type PromptAnswer = (
  | { decision: "allow" | "allow_always" }
  | { decision: "deny"; message?: string }
  | { decision: "answer"; answers: { options: number[]; text?: string }[] }
  /** Cursor's: let its own prompt ask in the terminal at once. */
  | { decision: "terminal" }
  /** A hosted session's question, left unanswered: its client goes on without the answers. */
  | { decision: "skip" }
) & {
  /** Why, kept with the decision on this device (ADR 0705). The agent reads it only when it is refused. */
  why?: string;
};
/** Claude Code's prompts, Cursor's calls about to be asked and hosted sessions' requests, waiting on this device. */
export const getAgentPrompts = () => fetchAPI<{ prompts: AgentPrompt[] }>("/api/agents/prompts");
/** Answer one; its hook gives it to Claude Code (`delivered`), or will on its next look (`sent`). 409 when another answer already won or the terminal answered first. */
export function answerAgentPrompt(id: string, answer: PromptAnswer, remote?: { fingerprint: string; agent: string }) {
  if (remote) return remoteAgentAction<{ state: "delivered" | "sent" }>(remote.fingerprint, remote.agent, "answer", { prompt: id, answer });
  return fetchAPI<{ state: "delivered" | "sent" }>(`/api/agents/prompts/${encodeURIComponent(id)}/answer`, {
    method: "POST", body: JSON.stringify(answer),
  });
}

/** A question as a decision holds it: its options and, by their place, the recommended ones, those the person chose
 * and the one Mend had chosen; `said` is what they typed. */
export type DecisionQuestion = {
  question: string; options: { label: string; detail: string }[]; recommended: number[]; chose: number[]; said: string; mend: number | null;
};
/** What the person decided (ADR 0705): an agent's request or question, a Question on the Board, or a change to what Mend decided. */
export type Decision = {
  id: string; at: number; source: "request" | "question" | "board" | "mend";
  outcome: "allow" | "allow_session" | "allow_always" | "deny" | "answer" | "skip" | "undo" | "take" | "follow_up";
  client: string; project: string; workspace: string; task: { id: string; title: string } | null;
  /** What the agent said of its request, or what Mend had decided; `command` is the call itself. */
  asked: string; command: string; tool: string; questions: DecisionQuestion[];
  /** What they wanted instead of what Mend had decided. */
  said: string;
  /** Their reason; `why_at` is when they gave or changed it afterwards, null when they said it with the decision. */
  why: string; why_at: number | null;
  /** They chose something else than what was recommended, or than Mend. */
  against: boolean;
  /** An allow that says nothing about the person. */
  routine: boolean;
  answered_in: "istaryo" | "terminal" | ""; answered_from: string;
  /** The guideline, or else the recorded core memory, made from it; `times`: how many decisions that record is of. */
  learned: { state: "active" | "proposed" | "recorded"; id: string; text: string; times: number } | null;
};
export type DecisionKind = "against" | "why" | "learned";
export type DecisionPage = {
  entries: Decision[]; counts: Record<"all" | DecisionKind, number>; total: number; projects: string[]; next: string | null;
};
/** The person's decisions kept on this device, newest first; `before` is the `next` of an earlier page. */
export function getDecisions(filters: { before?: string; q?: string; project?: string; show?: DecisionKind | "" } = {}) {
  const qs = new URLSearchParams(Object.entries(filters).filter((entry): entry is [string, string] => !!entry[1]));
  return fetchAPI<DecisionPage>(`/api/agents/decisions${qs.size ? `?${qs}` : ""}`);
}
/** Give, change or, with "", take away the reason for a decision. Answers with the reason as it is kept, redacted. */
export function explainDecision(id: string, why: string) {
  return fetchAPI<{ id: string; why: string; why_at: number | null }>(`/api/agents/decisions/${encodeURIComponent(id)}/why`, {
    method: "PUT", body: JSON.stringify({ why }),
  });
}
export function deleteDecision(id: string) {
  return fetchAPI<{ deleted: string }>(`/api/agents/decisions/${encodeURIComponent(id)}`, { method: "DELETE" });
}
export type LiveAction = { kind: LiveActivity["kind"]; label: string; detail: string; at: number | null; running: boolean };
export type LiveTokens = {
  context: number; window: number | null; new_input: number; cached_input: number; output: number; thinking: number;
  cache_share: number | null; partial: boolean;
  rate_limit: { used_percent: number; window_minutes: number | null; resets_at: number | null } | null;
};
/** A local session's switch (ADR 0527). Its id follows the conversation, which can change on an OpenCode card. */
export type RemoteControl = {
  id: string; on: boolean; by: "person" | "agent" | "setting" | null; at: number | null;
};
export type LiveAgent = {
  id: string; board_session: string | null; name: string | null; client: string; client_version: string | null;
  model: string | null; directory: string | null; project: string; workspace: string | null; pid: number;
  started_at: number; last_seen: number; state: "needs_answer" | "working" | "waiting" | "idle"; activity: LiveActivity;
  /** What it asks the person, while it needs their answer (ADR 0246). */
  question?: string | null; since?: number | null;
  task: { id: string; title: string; status: TaskStatus; role: "working" | "reviewing" | "taking-over" | "refining";
    stalling: boolean; next: string | null; checkpoint_at: number | null } | null;
  /** Its Dispatched run, with the sub-agents that end with it (null: not known; undefined from a device on an earlier release). */
  dispatched: { run: string; role: string | null; children?: RunChild[] | null } | null;
  /** Who started it, and the sub-agents it started (ADR 0661). */
  parent?: SessionParent | null; children?: SessionChildren | null;
  /** What it announced that it plans to change in its checkout, and the other sessions that announced the same (ADR 0666). */
  editing?: { files: string[]; until: number | null;
    overlaps: { name: string | null; client: string | null; task: string | null; first: boolean; files: string[] }[] } | null;
  actions: LiveAction[]; tokens: LiveTokens | null; transcript: boolean; last_call_at: number | null;
  /** The person's last messages to it, oldest first (ADR 0245). */
  messages?: AgentMessage[];
  /** Null when unavailable, omitted on paired devices. */
  remote_control?: RemoteControl | null;
  /** Prompts its client shows, which the dashboard can answer (ADR 0249). */
  prompts?: AgentPrompt[];
  /** A Cursor session Imprint hosts over ACP: panel reads Imprint's record (ADR 0283). */
  hosted?: boolean; title?: string | null;
  /** One of several OpenCode conversations open in a folder before any has called Istaryo: the session whose server they share (ADR 0478). */
  served_by?: string;
  /** What a message to it may carry, in the shape of Chat's status; null when it takes no files (ADRs 0596, 0601).
   * A paired device's agent has it as that device reported it, and lacks it where that device's release takes none. */
  attachments?: AgentFiles | null;
};
/** What a message to an agent may carry: Chat's kinds and limits, `images` false with a `note` saying why (ADR 0596). */
export type AgentFiles = NonNullable<ChatStatus["attachments"]>;
/** A file sent with a message to an agent, as views name it: never its content, nor where the agent got it (ADRs 0596, 0601). */
export type SentFile = Omit<ChatAttachment, "url">;
/** A file ready to post with a message, as POST /api/chat takes it: `data` is base64 without a `data:` prefix. */
export type Upload = { name: string; mime: string; data: string };
/** The message's text and, when there are any, its files. */
const withFiles = (text: string, attachments: Upload[]) => ({ text, ...(attachments.length ? { attachments } : {}) });
/** One of the person's messages to an agent session, and how far it got (ADR 0245). */
export type AgentMessage = {
  id: string; text: string; sent_at: number; state: "waiting" | "delivered" | "held" | "refused" | "failed";
  /** How it was told: on an Imprint tool reply, after a tool call, on a prompt, through Claude Code's inbox, or as the
   * person's own words (ADR 0629). */
  via: "reply" | "tool" | "prompt" | "inbox" | "person" | null; delivered_at: number | null; note: string | null; task: string | null;
  seen_at?: number | null;
  /** The files sent with it (ADR 0601); served at `/api/agents/{id}/attachments/{file id}` on the agent's own device. */
  attachments?: SentFile[];
};
/** Send the person's message to a running agent session on this device, or through a linked device to one there;
 * with `attachments`, Chat's kinds of files, and the text may then be empty (ADRs 0596, 0601). */
export function sendAgentMessage(sessionId: string, text: string, fingerprint?: string, attachments: Upload[] = []) {
  const body = withFiles(text, attachments);
  if (fingerprint) return remoteAgentAction<{ message: AgentMessage }>(fingerprint, sessionId, "message", body);
  return fetchAPI<{ message: AgentMessage }>(`/api/agents/${encodeURIComponent(sessionId)}/messages`, { method: "POST", body: JSON.stringify(body) });
}
export function getAgentMessages(sessionId: string) {
  return fetchAPI<{ messages: AgentMessage[] }>(`/api/agents/${encodeURIComponent(sessionId)}/messages`);
}
/** One part of a session's conversation, read from its transcript (ADR 0244). A Cursor tool call has
 * `no_result` (Cursor records none), and `turn` is the end of a Cursor turn with its `status` (ADR 0276).
 * A hosted session's record (ADR 0278) adds `permission` (the person's answer to a request or a question, its
 * `decision`; ADR 0281), `notice` (what Imprint says: a failed start, a stop) and `open` on a reply still being written. */
export type ConversationEntry = {
  kind: "prompt" | "reply" | "tool" | "result" | "context" | "turn" | "permission" | "notice"; id: string; at: number | null;
  text?: string; call?: string | null; tool?: string; label?: string; detail?: string; input?: string; error?: boolean; origin?: string | null;
  no_result?: boolean; status?: string | null; open?: boolean;
  /** A hosted record's order and version (ADR 0278); a transcript's entries have neither. */
  n?: number; v?: number;
  decision?: "allowed" | "rejected" | "unanswered" | "answered" | "skipped";
  /** The files a hosted session's prompt was sent with (ADR 0596). */
  attachments?: SentFile[];
};
export type ConversationPart = {
  client: "claude" | "codex" | "cursor" | "grok" | "opencode" | null; entries: ConversationEntry[]; start: number; next: number; size: number; more_before: boolean;
  messages: AgentMessage[]; transcript: boolean;
  /** Grok's and OpenCode's own id of the conversation the session has open, which can change while it runs (ADR 0478). */
  conversation?: string;
  /** Over the live link: how many of the oldest messages were left out to fit a frame (ADR 0251). */
  messages_left_out?: number;
  remote_actions?: ConversationEntry[];
};

function remoteAgentAction<T>(fingerprint: string, agent: string, action: "answer" | "message" | "stop" | "prompt" | "cancel", body: object) {
  return fetchAPI<T>(`/api/agents/remote/${encodeURIComponent(fingerprint)}/${encodeURIComponent(agent)}/actions/${action}`, {
    method: "POST", body: JSON.stringify(body),
  });
}

export function stopRemoteAgent(fingerprint: string, agent: string, run: string) {
  return remoteAgentAction<{ stopped: boolean; outcome?: StopOutcome }>(fingerprint, agent, "stop", { run });
}
/** A prompt to a linked device's hosted session (ADR 0530): `sent` when it started a turn, `waiting` for the one that runs. */
export type HostedPrompt = { id: string; text: string; sent_at: number; state: "sent" | "waiting" };
/** The person's next turn in a session a linked device hosts; it names this device in the conversation.
 * `attachments` go with it as with a message (ADR 0596). */
export function promptRemoteAgent(fingerprint: string, agent: string, text: string, attachments: Upload[] = []) {
  return remoteAgentAction<{ prompt: HostedPrompt }>(fingerprint, agent, "prompt", withFiles(text, attachments));
}
/** Stop the running turn of a session a linked device hosts, as Stop and send now does; `cancelled` is false when none ran. */
export function cancelRemoteTurn(fingerprint: string, agent: string) {
  return remoteAgentAction<{ cancelled: boolean }>(fingerprint, agent, "cancel", {});
}
/** A running session's conversation: its end, an earlier part (`before`), or what was written since `after`. */
export function getConversation(sessionId: string, at: { after?: number; before?: number } = {}) {
  const qs = new URLSearchParams();
  if (at.after !== undefined) qs.set("after", String(at.after));
  if (at.before !== undefined) qs.set("before", String(at.before));
  return fetchAPI<ConversationPart>(`/api/agents/${encodeURIComponent(sessionId)}/conversation${qs.size ? `?${qs}` : ""}`);
}
/** A linked device's agent's conversation through the live link (ADR 0251): read and redacted on that device. */
export function getRemoteConversation(fingerprint: string, sessionId: string, at: { after?: number; before?: number } = {}) {
  const qs = new URLSearchParams();
  if (at.after !== undefined) qs.set("after", String(at.after));
  if (at.before !== undefined) qs.set("before", String(at.before));
  return fetchAPI<ConversationPart>(
    `/api/agents/remote/${encodeURIComponent(fingerprint)}/${encodeURIComponent(sessionId)}/conversation${qs.size ? `?${qs}` : ""}`);
}
export type LiveOther = { name: string | null; client: string | null; device: string | null; task: string; title: string;
  project: string; status: TaskStatus; next: string | null; progress_at: number | null; stalling: boolean };
/** A device this one keeps a live link with (ADR 0251): online or not, and its agents in Live's own shape as its
 * last report carried them, while the Agents page watches. None while it is offline or before its first report. */
export type LiveDevice = {
  fingerprint: string; name: string; online: boolean; since: number | null; seen_at: number | null;
  answer_workspaces?: string[];
  /** Where that device lets this one turn on its automode (ADR 0554); absent from an older release. */
  automode_workspaces?: string[];
  /** Its workspaces where it takes what the person sends from here under Ranyar's PIN as their own words (ADR 0629). */
  words_workspaces?: string[];
  /** It takes files with a message to its agents (ADR 0596); false for an earlier release, which would drop them. */
  attachments?: boolean;
  /** Whether the person may start a session there from here, and why not (ADR 0698); null for a phone. `keys`: a start
   * sent to it again under its key starts nothing twice. */
  start?: { state: "ready" | "refused" | "offline"; why: string | null; keys: boolean } | null;
  /** When its report came; null until one has. */
  report_at: number | null; agents: LiveAgent[];
  counts: { needs_answer: number; waiting: number; working: number; idle: number };
  /** Agents its report left out to fit a frame. */
  truncated: number; error: string | null;
};
export type LiveReport = {
  now: number; device: string; agents: LiveAgent[]; others: LiveOther[];
  /** Board holders shown as a linked device's agents are not in `others`; `counts.others` counts both. */
  counts: { needs_answer?: number; working: number; waiting: number; idle: number; others: number };
  today: { client: string; new_input: number; cached_input: number; output: number }[];
  /** Linked devices (ADR 0251); absent from an older server. */
  devices?: LiveDevice[];
  /** Paired phones that have this device allow its agents' permission requests now (ADR 0554). */
  automode?: Automode[];
};

/** A paired phone's automode on this device: until when, and in which workspaces (ADR 0554). */
export type Automode = { fingerprint: string; device: string; since: number; until: number; workspaces: string[] };

/** End the automode one paired phone turned on here, or every one. */
export function endAutomode(fingerprint?: string) {
  return fetchAPI<{ automode: Automode[] }>("/api/agents/automode/off", {
    method: "POST", body: JSON.stringify(fingerprint ? { fingerprint } : {}),
  });
}

/** What a device lets another one start on it, as its `start_options` gives it (imprint/remote_start.py). */
export type StartOptions = {
  workspaces: string[];
  projects: { workspace: string; project: string; place: string; available: boolean; reason: string | null }[];
  /** By place: "" for that device itself, else a WSL distribution there. */
  clients: Record<string, { client: string; label: string; modes: string[]; available: boolean; reason: string | null }[]>;
  ideas: { dir: string; place: string; reason?: string };
  max: number; running: number;
};
/** A start as the device that runs it checks it: a project or an idea, and the first message. */
export type StartRequest = {
  workspace: string; project: string; idea: string; client: string; model: string; mode: string; text: string;
};
const startThere = (fingerprint: string) => `/api/agents/remote/${encodeURIComponent(fingerprint)}`;
/** Ask a linked device what the person may start on it from here (ADR 0698). It takes the launch secret, as a start does. */
export function getStartOptions(fingerprint: string) {
  return fetchAPI<StartOptions>(`${startThere(fingerprint)}/start-options`);
}
/** Start a session on it; the answer may take 90 seconds. An ApiError whose body says `unanswered` leaves open whether it
 * started. `key` is this start's own: sent again, a device whose `start.keys` is true answers with the first one. */
export function startOnDevice(fingerprint: string, request: StartRequest, key: string) {
  return fetchAPI<{ session: HostedSession }>(`${startThere(fingerprint)}/start`, {
    method: "POST", body: JSON.stringify({ request, key }),
  });
}

/** This device's running agents and what each is doing (ADR 0233), with linked devices' (ADR 0251). */
export function getLive() {
  return fetchAPI<LiveReport>("/api/agents/live");
}

// ── Token use (T-xdpj8) ────────────────────────────────────────

/** Tokens of one kind of use: input sent new, input read from the cache, and output. */
export type TokenCounts = { new_input: number; cached_input: number; output: number };
/** Output tokens per second over a device's working agents: now, how many agents, and one point a minute
 * for up to the last 15 minutes as `[epoch seconds, output per second]`. */
export type TokenRate = { output_per_s: number; agents: number; series: [number, number][] };
/** What one device's agents used: per local date (`YYYY-MM-DD`) and client, per model over the last
 * 7 days including today, and the rate now. A paired device's live report carries it as `tokens` (ADR 0569). */
export type TokenUse = { days: Record<string, Record<string, TokenCounts>>; models: Record<string, TokenCounts>; rate: TokenRate };
export type TokenDevice = TokenUse & {
  /** null for this device. */
  fingerprint: string | null; name: string; here: boolean; online: boolean;
  /** When its last report came; now for this device, null for a linked device that has sent none. */
  report_at: number | null;
  /** Its release sends no token numbers yet: the server sets it for an online linked device whose report has no `tokens`, and Ranyar for a paired one. */
  unreported?: boolean;
};
/** Token use on every device (ADR 0569): the last 30 local dates (oldest first), this device and then each
 * linked one, and the totals. A device is online while its report is fresh; an offline one keeps its last
 * known days and adds nothing to the rate. */
export type TokensReport = {
  now: number; days: string[]; devices: TokenDevice[];
  totals: { today: TokenCounts; week: TokenCounts; rate: { output_per_s: number; agents: number } };
};

/** Token use by day, client and model on this device and its linked devices, and the output rate now. */
export function getTokens() {
  return fetchAPI<TokensReport>("/api/agents/tokens");
}

export type UsageRole = "refine" | "work" | "rework" | "review" | "landing" | "mend";
export type UsageReason = "no_task" | "several_tasks" | "shared_session" | "unknown_parent" | "not_yet";
/** Input, cache reads and writes, and output, added up and apart (ADR 0661). `cache_write`: writes whose kind the client does not say. */
export type UsageFigures = {
  tokens: number; estimate: UsageEstimate;
  counts: Record<"input" | "cache_read" | "cache_write_5m" | "cache_write_1h" | "cache_write" | "output" | "thinking", number>;
};
/** What tokens cost at the API prices of the day `checked` (ADR 0662), never a bill. `usd` is null when none of them has a
 * price, and `coverage` is the share that has one. */
export type UsageEstimate = {
  usd: number | null; coverage: number | null; checked: string;
  unpriced: { model: string | null; why: "model" | "tier" | "size" | "cache_write" | "thinking"; tokens: number }[];
};
/** A subscription a client reports for this use. */
export type UsagePlan = { client: string; plan: string };
/** Work whose use is not known: the client reports none, its transcript was not found, or it still runs. */
export type MissingUsage = { role: UsageRole; client: string; why: "not_reported" | "not_found" | "running"; count: number };
type UsageCounted = { counted_at: number | null; stale: boolean };
type MaybeFigures = UsageFigures | { tokens: null; counts: null; estimate: null };
/** What the person lets a Task use on this device (ADR 0663). `used` and `share` are null when nothing it can count was recorded. */
export type TaskBudget = {
  unit: "tokens" | "usd"; amount: number; pause: boolean; warned_at: number | null;
  used: number | null; share: number | null; reached: boolean; warn_percent: number;
};
/** What a Task, or a Feature with its Tasks, used on this device. Null tokens: nothing was recorded, which is not zero. */
export type TaskUsage = MaybeFigures & UsageCounted & {
  task: string; workspace: string;
  roles: (MaybeFigures & { role: UsageRole; failed: number; missing: MissingUsage[] })[];
  missing: MissingUsage[]; elsewhere: number; plans: UsagePlan[]; tasks: (MaybeFigures & { id: string; title: string })[];
  /** Null while it has none; left out for a Feature. */
  budget?: TaskBudget | null;
};
/** A workspace's last days on this device: `assigned` and `unassigned` add up to the total. */
export type WorkspaceUsage = UsageFigures & UsageCounted & {
  workspace: string; days: number; plans: UsagePlan[]; assigned: UsageFigures;
  tasks: (UsageFigures & { id: string | null; title: string | null })[]; more_tasks: number;
  unassigned: (UsageFigures & { why: UsageReason })[]; models: (UsageFigures & { model: string | null })[]; unplaced: number;
};
/** What a Task used on this device, by role (ADR 0661). */
export function getTaskUsage(id: string) {
  return fetchAPI<TaskUsage>(`/api/tasks/${encodeURIComponent(id)}/usage`);
}
export function setTaskBudget(id: string, budget: Pick<TaskBudget, "unit" | "amount" | "pause">) {
  return fetchAPI<TaskUsage>(`/api/tasks/${encodeURIComponent(id)}/budget`, { method: "PUT", body: JSON.stringify(budget) });
}
export function removeTaskBudget(id: string) {
  return fetchAPI<TaskUsage>(`/api/tasks/${encodeURIComponent(id)}/budget`, { method: "DELETE" });
}
/** The last 7 days of the workspace on show on this device, by Task (ADR 0661). */
export function getWorkspaceUsage() {
  return fetchAPI<WorkspaceUsage>("/api/agents/usage");
}

export function setRemoteControl(folder: string, id: string, on: boolean) {
  return fetchAPI<{ session: RemoteControl }>("/api/agents/remote-control", {
    method: "POST", body: JSON.stringify({ folder, action: on ? "on" : "off", id }),
  });
}

// ── Hosted sessions (ADR 0278) ─────────────────────────────────

export type HostedState = "starting" | "working" | "waiting" | "idle" | "stopping" | "ended";
/** An agent session Istaryo hosts over ACP: started, talked to and stopped from the dashboard. */
export type HostedSession = {
  id: string; client: string; label: string; project: string; workspace: string; folder: string | null; distro: string | null;
  model: string | null; mode: "agent" | "plan" | "ask"; title: string | null;
  /** The Task it was started to work on (ADR 0297); an older server omits it. */
  task?: { id: string; title: string } | null;
  state: HostedState; turn_at: number | null;
  started_at: number; ended_at: number | null; outcome: string | null; detail: string | null; last_at: number | null;
  active_at?: number | null; sandbox: boolean; notice: string; hosted?: boolean; reopenable?: boolean;
  /** What a message to it may carry (ADR 0596): `images` false with a `note` while it starts or when its client takes none;
   * null once it stops. */
  attachments?: AgentFiles | null;
  /** Messages waiting for the turn to end, with the files sent with each. */
  queue: { id: string; text: string; sent_at: number; attachments?: SentFile[] }[];
  /** Its permission requests and questions, as Live and Needs you show them, answered with `answerAgentPrompt` (ADR 0281). */
  prompts: AgentPrompt[];
};
export type HostedEntry = ConversationEntry & { n: number; v?: number };
export type HostedList = { sessions: HostedSession[]; max: number; running: number; notice: string };
export type HostedProject = { project: string; path: string | null; distro: string | null; cwd: string | null; available: boolean; reason: string | null };
export type HostedOptions = {
  client: string; label: string; workspace: string; projects: HostedProject[]; modes: string[]; max: number; running: number; notice: string;
};
/** A client where a project's session would run: `missing` when it was not found there, else whether it can be started
 * there and what confines it. */
export type HostedClient = {
  client: string; label: string; modes: string[]; notice: string; sandbox: boolean; available: boolean; missing: boolean;
  reason: string | null;
};
export type HostedModel = { id: string; name: string; current: boolean };
/** `choice`: no model is its default, so one has to be chosen; `reason`: why it cannot start there at all. */
export type HostedOffer = { models: HostedModel[]; choice?: boolean; reason?: string | null };
export type HostedConversation = { session: HostedSession; entries: HostedEntry[]; version: number };

export function getHostedSessions() {
  return fetchAPI<HostedList>("/api/agents/hosted");
}
/** What the start form offers: the projects with a folder here, the modes and the cap; `project` (a Task's) is
 * among them, unavailable with its reason when it cannot run here. */
export function getHostedOptions(project?: string) {
  return fetchAPI<HostedOptions>(`/api/agents/hosted/options${project ? `?${new URLSearchParams({ project })}` : ""}`);
}
/** The clients where the project's session would run. */
export function getHostedClients(project: string) {
  return fetchAPI<{ clients: HostedClient[] }>(`/api/agents/hosted/clients?${new URLSearchParams({ project })}`);
}
/** A client's models where the project's session would run. */
export function getHostedModels(project: string, client: string) {
  return fetchAPI<HostedOffer>(`/api/agents/hosted/models?${new URLSearchParams({ project, client })}`);
}
/** A session in `project` with `text` first; or, with `task`, one on that Task in its project, `text` a note after it. */
export function startHosted(body: ({ project: string; task?: never; remote_control?: boolean } | { task: string; project?: never }) & {
  text: string; client?: string; model?: string | null; mode?: string;
}) {
  return fetchAPI<{ session: HostedSession }>("/api/agents/hosted", { method: "POST", body: JSON.stringify(body) });
}
/** What `istaryo rc start` asked for (ADR 0530): New session to show filled in; or, with `continue`, `istaryo rc take`:
 * Continue on that ended terminal conversation (ADR 0697). It starts nothing and carries no message. */
export type HostedStartRequest = {
  id: string; client: string; project: string; cwd: string | null; remote_control: boolean; at: number;
  /** The agent session it continues. */
  continue?: { id: string; agent_name: string | null; started_at: number; ended_at: number | null };
};
export function getHostedStartRequest() {
  return fetchAPI<{ request: HostedStartRequest | null }>("/api/agents/hosted/request");
}
/** The person started the session or closed the form: the request stops waiting. */
export function endHostedStartRequest(id: string) {
  return fetchAPI<{ request: null }>(`/api/agents/hosted/request/${encodeURIComponent(id)}`, { method: "DELETE" });
}
/** The session and the entries of its record changed after `after` (0: all of it). */
export function getHostedConversation(id: string, after = 0) {
  return fetchAPI<HostedConversation>(`/api/agents/hosted/${encodeURIComponent(id)}/conversation?after=${after}`);
}
/** Sent at once when no turn runs, else when it ends; `now` cancels the running turn and sends it next. */
/** The person's message to a hosted session; `now` cancels the running turn and sends it next. With `attachments`,
 * Chat's kinds of files, and the text may then be empty (ADR 0596). */
export function sendHostedMessage(id: string, text: string, now = false, attachments: Upload[] = []) {
  return fetchAPI<{ message: { id: string; text: string; sent_at: number; state: "waiting" | "sent"; attachments?: SentFile[] } }>(
    `/api/agents/hosted/${encodeURIComponent(id)}/messages`, { method: "POST", body: JSON.stringify({ ...withFiles(text, attachments), now }) });
}
export function stopHosted(id: string) {
  return fetchAPI<{ session: HostedSession }>(`/api/agents/hosted/${encodeURIComponent(id)}/stop`, { method: "POST" });
}
/** Reopen an ended hosted session: a new process loads its client's ACP session (ADR 0283). */
export function reopenHosted(id: string) {
  return fetchAPI<{ session: HostedSession }>(`/api/agents/hosted/${encodeURIComponent(id)}/reopen`, { method: "POST" });
}
/** Continue an ended terminal conversation of Claude Code or Codex as a hosted session, `text` its next message
 * (ADRs 0530, 0697). */
export function continueHosted(agentSession: string, text: string, remote = false) {
  return fetchAPI<{ session: HostedSession }>("/api/agents/hosted", {
    method: "POST", body: JSON.stringify({ continue: agentSession, text, ...(remote ? { remote_control: true } : {}) }) });
}

export function getAgents({ limit = 50, before, client, q, project, agent, substantial }: {
  limit?: number; before?: string; client?: string; q?: string; project?: string; agent?: string;
  /** Leave out brief sessions that called nothing. */
  substantial?: boolean;
} = {}) {
  const qs = new URLSearchParams({ limit: String(limit) });
  if (substantial) qs.set("substantial", "true");
  if (before) qs.set("before", before);
  if (client) qs.set("client", client);
  if (q) qs.set("q", q);
  if (project) qs.set("project", project);
  if (agent) qs.set("agent", agent);
  return fetchAPI<AgentsPage>(`/api/agents?${qs}`);
}
/** Sessions of a client and how many searched Imprint first (ADR 0214). */
export type SearchFirstCounts = { sessions: number; search_first: number; share: number | null };
export type SearchFirstClient = {
  client: string; short_since: number; decide_at: number; before: SearchFirstCounts; after: SearchFirstCounts;
  decision: { outcome: "restored" | "kept" | "too_few"; at: number; before: number | null; after: number | null } | null;
};
/** Each client that got the short rules block, compared before and after. */
export type SearchFirst = { clients: SearchFirstClient[]; min_sessions: number; max_drop: number };
export const getSearchFirst = () => fetchAPI<SearchFirst>("/api/agents/search-first");

// ── The Board (ADRs 0208-0216) ─────────────────────────────────

export const TASK_STATUSES = ["backlog", "ready", "in_progress", "review", "done", "cancelled"] as const;
export type TaskStatus = (typeof TASK_STATUSES)[number];
export type TaskPriority = "P0" | "P1" | "P2" | "P3";
/** Who wrote something on the Board: the user, or an agent session with its name and client. */
export type TaskPerson = { kind: "user" | "agent" | "system"; device?: string; session?: string; name?: string | null; client?: string | null };
export type TaskHolder = { session: string; name: string | null; client: string | null; device: string; since: number; progress_at?: number };
export type TaskComment = { id: string; text: string; to: string[]; by: TaskPerson; at: number };
/** A comment that asks another agent something, a Peer question (ADR 0664); `answer` is null until one names it. */
export type TaskAsk = TaskComment & { answer: { id: string; text: string; by: TaskPerson; at: number } | null };
export type TaskCheckpoint = { text: string; next?: string; branch?: string; commit?: string; files?: string[]; by: TaskPerson; at: number };
export type FeatureBranch = {
  branch?: string | null; base?: string; paused?: boolean; landing?: string;
  verification?: { head?: string; base?: string; landed?: string; pull?: string; detail?: string };
};
export type FeatureRepository = {
  project: string; total: number; merged: number; remaining: number; can_opt_out: boolean;
  position?: number;
  stage: "landing" | "queued" | "paused" | "tasks" | "review" | "checks" | "person" | "manual" | "device"
    | "merging" | "dependency" | "conflict" | "failed" | "refresh" | "pull" | "land_off" | "no_changes"
    | "landed" | "cancelled" | "disabled";
};
/** `url` is null for a tracker whose addresses Istaryo does not know. */
export type TaskIssue = { source: string; host?: string; repo: string; issue: string; url: string | null };
export type BoardTask = {
  branches?: Record<string, FeatureBranch>;
  feature_branch?: FeatureBranch;
  branch_warnings?: { project: string; feature: string; files: string[]; tasks: string[] }[];
  landing_commit?: { reviewed?: string; commit?: string };
  id: string; title: string; description: string; project: string; status: TaskStatus; priority: TaskPriority;
  /** A Feature groups Tasks, and its status follows theirs (ADR 0242). */
  kind: "task" | "feature";
  /** On a Feature: the person lets the Dispatcher work its Tasks (ADR 0258); an older API omits it. */
  dispatch?: boolean;
  /** OS (and optional arch) this Task runs on; null or missing means any platform. */
  platform?: string | null;
  platform_board_off?: boolean;
  /** The issue it is for in another tracker, and the other Tasks made apart for the same one (ADR 0667). */
  external?: TaskIssue;
  possible_duplicates?: { id: string; title: string; status: TaskStatus }[];
  position: number | null; acceptance: string[]; tags: string[]; assignees: string[];
  feature: string | null; feature_title: string | null; blockers: string[]; open_blockers: string[]; tasks: string[];
  /** Unix seconds when a ready-to-go Refinement can move to Ready. */
  ready_at?: number;
  /** The Tasks that wait on this one. */
  blocking: string[];
  /** `question`: the id of the Question the mark asks (ADR 0256). */
  blocked: { reason: string; by: TaskPerson; at: number; question?: string } | null;
  holder: TaskHolder | null; previous_holder: TaskHolder | null; stalling: boolean; stale: boolean; worked_by: string | null;
  last_checkpoint: TaskCheckpoint | null; checkpoints: number; comments: TaskComment[]; comment_count: number;
  asks?: TaskAsk[];
  /** On a Done Task: whether its work is on the project's base (ADR 0288). */
  landing?: { landed: boolean; reason?: string | null; label: string; action?: string | null;
    links?: { label: string; url: string }[]; since?: number | null; escalated?: boolean; unknown?: boolean };
  created_at: number; created_by: TaskPerson; updated_at: number; ended_at: number | null; status_at: number;
  /** Ids it had before another device's Task with the same id made it take a new one. */
  former_ids?: string[];
  /** On a Feature: its Done Tasks, and those In progress or in Review, out of all but the Cancelled ones. */
  progress?: { done: number; working?: number; total: number } | null;
  /** In one Task's details: 0 the person's own work, 1 a Dispatched session's follow-up of it, 2 a follow-up of a
   * follow-up, which waits for the person (ADR 0259); the Board's lists and an older API omit it. */
  generation?: number;
};
/** A Task as the Board and the Features tab list it (`tasks.card`, ADR 0677). Its details have the rest. */
export type BoardCard = Omit<BoardTask, "description" | "acceptance" | "comments" | "asks" | "checkpoints" | "created_by" | "worked_by"
  | "last_checkpoint" | "landing_commit" | "feature_branch"> & {
  /** Left out on a Done or Cancelled Task: the search asks the server about them. */
  description?: string; acceptance?: string[];
  /** Only in a Feature's Tasks. */
  last_checkpoint?: { commit?: string } | null; landing_commit?: { commit?: string }; feature_branch?: { landing?: string };
};
/** How far a project or Feature is; `days_left` is null until 3 Tasks were finished in the last 14 days. */
export type ProgressEntry = {
  total: number; done: number; cancelled: number; blocked: number; stale: number;
  counts: Record<"backlog" | "ready" | "in_progress" | "review" | "done", number>;
  finished_recently: number; pace: number; days_left: number | null;
};
export type TaskProgress = {
  projects: (ProgressEntry & { name: string })[];
  features: (ProgressEntry & { id: string; title: string; project: string })[];
};
export type TaskStats = {
  project: string | null;
  projects: string[];
  periods: { days: number; new: number; started: number; review: number; landed: number; unknown: number }[];
  /** Thirty rolling 24-hour intervals per stage, oldest first. */
  daily: Record<"new" | "started" | "review" | "landed" | "unknown", number[]>;
};
export type BoardOptions = { projects: string[]; tags: string[]; assignees: string[]; holders: string[]; features: { id: string; title: string }[] };
export type Autonomy = "off" | "stale" | "ready";
export type BoardData = { workspace: string; columns: Record<TaskStatus, BoardCard[]>; total: number; options: BoardOptions; autonomy: Autonomy };
export type BoardFilters = { project?: string; feature?: string; tag?: string; priority?: string; assignee?: string; holder?: string; text?: string; archived?: boolean };
export type TaskEvent = { id: string; kind: string; data: Record<string, unknown>; hlc: string; device: string; actor: "user" | "agent" | "system";
  session: string | null; agent: string | null; client: string | null; recorded_at: number };
export type TaskHandoff = { previous_holder: TaskHolder | null; last_checkpoint: TaskCheckpoint | null; checkpoints: TaskCheckpoint[];
  branch: string | null; commit: string | null; files: string[]; conversation: string | null };
/** A Task another one links to, as a link shows it. */
export type RelatedTask = { title: string; status: TaskStatus; priority: TaskPriority; project: string; stale: boolean; blocked: boolean };
/** One check: `outcome` in Istaryo's words. `os`, `arch` and `emulated` are what its name says, null when it does not say. */
export type EvidenceCheck = { name: string; outcome: "passed" | "failed" | "running" | "queued" | "skipped" | "neutral" | "missing" | "unknown";
  url: string | null; os: string | null; arch: string | null; emulated: true | null };
/** What a Task's review and checks rest on (ADR 0660), only for reading. Each part names its revision, where it came
 * from (`source`) and when it was seen. A part that could not be read is absent, and `next` says so. */
export type ReviewEvidence = {
  next: { state: string; label: string; advice: string; owner: string; reason: string };
  head?: { commit: string; branch: string | null; source: string; at: number; text: string } | null;
  base?: { branch: string; commit: string | null; source: string; text: string; notes: string[] } | null;
  pull?: { number: number; url: string; state: string; draft: boolean } | null;
  review?: { outcome: string; commit: string | null; at: number; by: string; stale: boolean; source: string; text: string } | null;
  earlier?: { outcome: string; commit: string | null; at: number; by: string }[];
  approval?: { outcome: string; commit: string; stale: boolean | null; source: string; text: string } | null;
  checks?: { commit: string | null; outcome: string; current: boolean; fresh: boolean; source: string; seen_at: number | null;
    text: string; notes: string[]; items: (EvidenceCheck & { workflow: string })[] };
  native?: { covered: string | null; text: string; notes: string[] };
  reported?: (EvidenceCheck & { platform: string | null; source: string; by: string; at: number; commit: string | null; current: boolean })[];
  independence?: { relation: string; provider: string; text: string };
  landed?: { commit: string; reviewed: string | null; source: string; text: string } | null;
  observed_at?: number | null;
};
export type TaskDetails = { task: BoardTask; history: TaskEvent[]; handoff: TaskHandoff;
  /** Absent from an older API and from Ranyar's read/task; null when there is nothing to summarise yet. */
  evidence?: ReviewEvidence | null;
  /** Its Feature, the Feature's Tasks, the Tasks it waits on and those waiting on it, by id. */
  related?: Record<string, RelatedTask>;
  /** The Question the person can answer, as Needs you offers it. Only Ranyar's read/task sends it, and its
   * drawer answers it there; the desktop answers a Question in Needs you, beside the drawer. */
  question?: TaskQuestion | null };
export type NewTask = { title: string; project: string; description?: string; status?: "backlog" | "ready"; priority?: TaskPriority;
  acceptance?: string[]; tags?: string[]; assignees?: string[]; feature?: string; kind?: "task" | "feature";
  /** Omit for any platform; otherwise one of windows / linux / macos (+ optional -x64 / -arm64). */
  platform?: string;
  /** Its issue's URL, or source:repository#issue; `new_work` makes a Task although a closed one is for it. */
  external?: string; new_work?: boolean };
/** A Feature, how far it is, and its Tasks in the order they can be worked in. */
export type FeatureEntry = { feature: BoardCard; summary: ProgressEntry; tasks: BoardCard[]; repositories?: FeatureRepository[] };
export type FeaturesData = { workspace: string; features: FeatureEntry[] };
export type TaskAction = "move" | "edit" | "append" | "comment" | "tags" | "assignees" | "link" | "block" | "unblock" | "release" | "dispatch" | "branch";
/** Comments to the user from every workspace (each names its own), and the Tasks in Review on the workspace on show. */
export type TaskInbox = { workspace?: string; comments: (TaskComment & { task: string; title: string; workspace?: string })[]; review: BoardTask[] };

/** One thing waiting for the person, with its reason (ADR 0241). */
/** A Question an agent asked on a Task (ADR 0256): its options, the recommended one (an index) and its category.
 * `assumed` is what Imprint took once a decision's wait was over; `until`, when a decision will be assumed. */
export type TaskQuestion = {
  id: string; text: string; options: string[]; recommendation: number | null;
  category: "decision" | "security" | "data-loss" | "spending" | "access";
  assumed: string | null; assumed_at: number | null; until: number | null;
  /** Why Mend chose `assumed` (ADR 0491); null for a recommendation taken after the wait. An older API omits it. */
  why?: string | null;
};
export type NeedsYouRow = {
  kind: "comment" | "assigned" | "review" | "fed" | "stale" | "blocker" | "blocker_cycle" | "merge" | "dispatcher" | "answer" | "question" | "landing" | "symptom" | "digest" | "workspace" | "copy" | "change";
  id: string; task: string | null; title: string; reason: string; since: number | null; workspace: string;
  /** The paired device whose agent or device-only row waits here (ADR 0566). */
  device?: { fingerprint: string; name: string };
  remote?: boolean;
  /** Session on that device and whether it offers prompt answers in this workspace. */
  agent?: string;
  answerable?: boolean;
  /** An agent's prompt the row answers (ADR 0249). */
  prompt?: AgentPrompt;
  /** The Question the row answers (ADR 0256). */
  question?: TaskQuestion;
  /** Its Task's project; absent from an older API (ADR 0248). */
  project?: string | null;
  /** Where the person acts on it: a reviewed Task's pull request or compare page (ADR 0270), or a Done Task waiting to land (ADR 0288). */
  links?: { label: string; url: string }[];
  /** What a Waiting-to-land Task's review and checks rest on (ADR 0660). */
  evidence?: ReviewEvidence;
  /** A Waiting-to-land row older than a day, counted on the orb and tray (ADR 0288). */
  escalated?: boolean;
  /** A day's Mend digest (ADR 0315): its first entries, how many more, and the Tasks Mend filed. */
  digest?: MendDigest;
  /** An agent's request to approve a project folder for a workspace, approved or declined here (ADR 0386). */
  approval?: WorkspaceRequest | Pick<WorkspaceRequest, "workspace" | "folder" | "client" | "asked_at">;
  /** A copy to another workspace that an agent prepared, approved or declined here (ADR 0678). */
  copy?: WorkspaceCopy;
  /** A change an agent asks to make in a connector, approved or declined here (ADR 0702). */
  change?: ConnectorChange;
  /** Where Mend stands with it (ADR 0497): `left` with the person or `yours` alone, both with the reason, or
   * `looking`: Mend looks first, so it does not count yet. Absent when Mend has no part in it. */
  mend?: { state: "left" | "yours" | "looking"; why: string | null };
};
/** A decision Mend made for the person (ADRs 0491, 0497): what it changed (`did`), why, and how the person may change it. */
export type MendDecision = {
  id: string; task: string; title: string; project: string | null; status: TaskStatus; decision: string; at: number;
  why: string; did: string;
  changed: { how: string; at: number; follow_up: string | null } | null;
  ways: ("answer" | "undo" | "take" | "follow_up")[];
  /** Why it cannot simply be undone, when that is so. */
  kept: string | null;
  question: { id: string; text: string; options: string[]; picked: number | null } | null;
};
export type MendDecisions = { total: number; offset: number; entries: MendDecision[]; next: number | null };
/** An agent's use_workspace for a folder this device has not approved for that workspace (ADR 0386). */
export type WorkspaceRequest = {
  id: string; workspace: string; folder: string; file: string;
  session: string | null; client: string | null; asked_at: number;
  /** Other workspaces whose roots the folder would share once approved. */
  overlaps: string[];
};
/** One thing a copy to another workspace takes: `passages` are those of a conversation that fit, or all when `whole`. */
export type WorkspaceCopyItem = {
  n: number; kind: "project" | "topic" | "source" | "passages" | "memory" | "note" | "artifact";
  title: string; project: string; memories: number; fits: number; whole: boolean;
};
/** A copy an agent prepared, which only the person approves (ADR 0678). */
export type WorkspaceCopy = {
  id: string;
  /** Names this very list: approving it is refused once the list changed. */
  seal: string;
  state: "draft" | "waiting" | "copying" | "done" | "declined" | "failed";
  subject: string; from: string; to: string; target_exists: boolean;
  /** The paired devices the target workspace syncs with. */
  reaches: string[];
  items: WorkspaceCopyItem[];
  counts: { memories: number; existing: number; sources: number; projects: [string, number][]; facts: number; notes: number; artifacts: number };
  result: { memories?: number; facts?: number; notes?: number; artifacts?: number; left?: string[]; error?: string };
  client: string | null; session: string | null; changed_at: number; job: string | null; job_status: string | null;
};
/** An argument of a change, as it is sent. A number is text already, since a browser would round a long one. */
export type ShownArgument = { text: string } | { value: string } | { list: ShownArgument[] } | { fields: [string, ShownArgument][] };
export type ConnectorChangeState = {
  id: string;
  /** `failed`: the service answered with an error. `lost`: it was sent and no answer came back. */
  state: "waiting" | "doing" | "done" | "failed" | "not done" | "lost" | "declined" | "ended";
  workspace: string; tool: string; client: string; asked_at: number; changed_at: number;
  /** Why it was not made. */
  why?: string;
};
/** A change an agent asks to make in a connector, while it waits for the person (ADR 0702). */
export type ConnectorChange = ConnectorChangeState & {
  /** Names this very change: an approval counts for no other. */
  seal: string; until: number;
  connector: string; service: string; account: string;
  /** Of a server the person added; "" for a service Istaryo knows. */
  address: string; host: string;
  /** What the server says of the tool, whether it says it may delete or overwrite, and what Istaryo knows of it. */
  says: string; destructive: boolean | null; note: string;
  arguments: [string, ShownArgument][];
  /** What the tool takes and was not given, each with the server's own default. */
  left_out: [string, string | null][];
  /** What became of the same change when it was last asked for, and when. */
  before: [string, number] | null;
};
export type MendDigest = {
  day: string;
  counts: {
    mendings: number; diagnosed: number; undiagnosed: number; performed: number; refused: number;
    /** Decisions made for the person, those refused (ADR 0491), and Tasks left with them (ADR 0494). */
    decided?: number; decisions_refused?: number; left?: number;
  };
  entries: Pick<MendLogEntry, "id" | "at" | "task" | "diagnosis" | "outcome" | "decision">[]; more: number; filed: MendFiled[];
  /** The day's decisions, beside its entries (ADR 0497); an older API lists them among those. */
  decisions?: { task: string | null; title: string | null; decision: string; why: string; at: number }[];
};
export type NeedsYouList = {
  workspace: string; rows: NeedsYouRow[];
  /** Devices with Mend and Decides for you on in this workspace. Older readers omit the summary. */
  mend?: { devices: { name: string; here: boolean }[] };
};
/** How long the Needs-you list may take before the dashboard says so and offers a retry. */
export const NEEDS_YOU_TIMEOUT_MS = 30_000;
export async function getNeedsYou() {
  try {
    return await fetchAPI<NeedsYouList>("/api/tasks/needs-you", { signal: AbortSignal.timeout(NEEDS_YOU_TIMEOUT_MS) });
  } catch (e) {
    if ((e as { name?: string } | null)?.name === "TimeoutError") {
      throw new Error(`The list did not answer within ${NEEDS_YOU_TIMEOUT_MS / 1000} seconds.`);
    }
    throw e;
  }
}
/** Dismiss one row: a comment is read; another row hides until its reason starts again (ADR 0265). */
export function dismissNeedsYou(row: Pick<NeedsYouRow, "id" | "workspace">) {
  return fetchAPI<{ dismissed: boolean }>("/api/tasks/needs-you/dismiss", { method: "POST", body: JSON.stringify({ id: row.id, workspace: row.workspace }) });
}
/** Dismiss any rows, of any workspaces, in one call; answers how many were shown (ADR 0248). */
export function dismissNeedsYouRows(rows: Pick<NeedsYouRow, "id" | "workspace">[]) {
  return fetchAPI<{ dismissed: number }>("/api/tasks/needs-you/dismiss", {
    method: "POST", body: JSON.stringify({ rows: rows.map(({ id, workspace }) => ({ id, workspace })) }),
  });
}

/** Approve an agent's workspace request: what `imprint workspace use` does in its folder (ADR 0386). */
export function approveWorkspaceRequest(id: string, allowOverlap: boolean) {
  return fetchAPI<{ workspace: string; project: string; file: string; root_added: boolean; overlaps: string[] }>(
    `/api/workspace/requests/${encodeURIComponent(id)}/approve`, { method: "POST", body: JSON.stringify({ allow_overlap: allowOverlap }) });
}
/** Decline an agent's workspace request: it is forgotten and nothing changes (ADR 0386). */
export function declineWorkspaceRequest(id: string) {
  return fetchAPI<{ workspace: string; folder: string; declined: boolean }>(
    `/api/workspace/requests/${encodeURIComponent(id)}/decline`, { method: "POST", body: "{}" });
}

const workspaceCopy = (id: string) => `/api/workspace/copies/${encodeURIComponent(id)}`;
export function getWorkspaceCopy(id: string) {
  return fetchAPI<WorkspaceCopy>(workspaceCopy(id));
}
/** Copy the list `seal` names, less the items in `leaveOut` (ADR 0678). */
export function approveWorkspaceCopy(id: string, seal: string, leaveOut: number[]) {
  return fetchAPI<WorkspaceCopy>(`${workspaceCopy(id)}/approve`, { method: "POST", body: JSON.stringify({ seal, leave_out: leaveOut }) });
}
export function declineWorkspaceCopy(id: string) {
  return fetchAPI<WorkspaceCopy>(`${workspaceCopy(id)}/decline`, { method: "POST", body: "{}" });
}

/** Make the change that `seal` names, once (ADR 0702). */
export function approveConnectorChange(id: string, seal: string) {
  return fetchAPI<ConnectorChangeState>(`/api/connectors/changes/${encodeURIComponent(id)}/approve`, { method: "POST", body: JSON.stringify({ seal }) });
}
export function declineConnectorChange(id: string) {
  return fetchAPI<ConnectorChangeState>(`/api/connectors/changes/${encodeURIComponent(id)}/decline`, { method: "POST", body: "{}" });
}

/** The workspace's Board by status, filtered, with what every filter offers. */
export function getBoard(filters: BoardFilters = {}) {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value) qs.set(key, String(value));
  return fetchAPI<BoardData>(`/api/tasks/board${qs.size ? `?${qs}` : ""}`);
}
/** Every Feature with its Tasks; those that ended over 14 days ago only with `archived`. */
/** The finished Tasks a text is in, by id: their cards have no description or criteria to look through. */
export function findFinishedTasks(text: string, archived?: boolean) {
  return fetchAPI<{ ids: string[] }>(`/api/tasks/found?${new URLSearchParams({ text, ...(archived ? { archived: "true" } : {}) })}`);
}

export function getFeatures(filters: { project?: string; archived?: boolean } = {}) {
  const qs = new URLSearchParams();
  if (filters.project) qs.set("project", filters.project);
  if (filters.archived) qs.set("archived", "true");
  return fetchAPI<FeaturesData>(`/api/tasks/features${qs.size ? `?${qs}` : ""}`);
}
export function getTask(id: string) {
  return fetchAPI<TaskDetails>(`/api/tasks/${encodeURIComponent(id)}`);
}
/** `existing`: a Task for that issue was on the Board, so nothing was created and `task` is that one. */
export function createTask(task: NewTask) {
  return fetchAPI<{ task: BoardTask; existing?: boolean }>("/api/tasks", { method: "POST", body: JSON.stringify(task) });
}
/** A change to one Task as the user; the API refuses one that breaks the Board's rules, saying why. */
export function changeTask(id: string, action: TaskAction, body: Record<string, unknown> = {}) {
  return fetchAPI<{ task: BoardTask }>(`/api/tasks/${encodeURIComponent(id)}/${action}`, { method: "POST", body: JSON.stringify(body) });
}
/** Ready for pickup (ADR 0266): hand the Task back to agents, clearing what waits for the person on it.
 * Answers the Task and how many comments to the person it marked read. */
export function readyForPickup(id: string) {
  return fetchAPI<{ task: BoardTask; read: number }>(`/api/tasks/${encodeURIComponent(id)}/pickup`, { method: "POST" });
}
/** Answer a Task's Question (ADR 0256): an option by its number from 1, or the person's own words. `why` stays with
 * the decision on this device; `why_kept` is false when it could not be kept (ADR 0705). */
export function answerQuestion(id: string, answer: { option?: number; text?: string; question?: string; workspace?: string; why?: string }) {
  return fetchAPI<{ task: BoardTask; reopened: boolean; follow_up: string | null; decision?: string; why_kept?: boolean }>(
    `/api/tasks/${encodeURIComponent(id)}/answer`, { method: "POST", body: JSON.stringify(answer) });
}
export function deleteTask(id: string) {
  return fetchAPI<{ id: string; deleted: boolean }>(`/api/tasks/${encodeURIComponent(id)}`, { method: "DELETE" });
}
/** How far each project and Feature is, and how long is left at the recent pace. */
export function getProgress(filters: { project?: string; feature?: string } = {}) {
  const qs = new URLSearchParams();
  if (filters.project) qs.set("project", filters.project);
  if (filters.feature) qs.set("feature", filters.feature);
  return fetchAPI<TaskProgress>(`/api/tasks/progress${qs.size ? `?${qs}` : ""}`);
}
export function getTaskStats(project?: string) {
  return fetchAPI<TaskStats>(`/api/tasks/stats${project ? `?${new URLSearchParams({ project })}` : ""}`);
}
export function setAutonomy(value: Autonomy) {
  return fetchAPI<{ autonomy: Autonomy }>("/api/tasks/autonomy", { method: "PUT", body: JSON.stringify({ value }) });
}
/** A sub-agent a Dispatched run's session started and used lately, which ends when the run is stopped. */
export type RunChild = { id: string; name: string | null; client: string; task: string | null };
/** What came of a Stop that is not an error: the run ended by it, or had ended before it. */
export type StopOutcome = "stopped" | "already_ended";
/** One Dispatched session this device started (ADR 0220). */
export type DispatchRun = {
  /** Of a running one: the sub-agents its Stop ends too; null: not known. */
  children?: RunChild[] | null;
  id: string; workspace: string; task: string; title: string; project: string; client: string; role: string;
  pid: number | null; worktree: string | null; branch: string | null; base: string | null; started_at: number;
  ended_at: number | null; exit_code: number | null; outcome: "review" | "passed" | "returned" | "unchecked" | "refined" | "mended" | "failed" | "stopped" | "lost" | "refused" | "deployed" | "pull-request" | "conflict" | null; detail: string | null;
};
/** What a device's Dispatcher may do in a workspace, each switched on by the person (ADR 0237). */
export type DispatchRole = "work" | "review" | "refine" | "land" | "mend";
/** The GitHub gate's account of this device (ADR 0326): gh calls in the last hour, each budget
 * left as last read (with its reset, seconds since the epoch), and what the gate holds, each said once. */
export type GitHubBudget = {
  calls: number; by_kind: { core: number; graphql: number }; deferred: number;
  budget: Partial<Record<"core" | "graphql", { limit: number; remaining: number; reset: number | null; read_at: number }>>;
  floor: number; stops: { kind: string; until: number; reason: string }[]; notes: string[];
};
export function getDispatchGitHub() {
  return fetchAPI<GitHubBudget>("/api/tasks/dispatch/github");
}
/** Session-starting roles that may pin a client; Land and Mend join when those roles exist. */
export type DispatchClientRole = "work" | "review" | "refine" | "land" | "mend";
/** This device's Dispatcher for the active workspace: the Board's strip. */
export type DispatchStatus = {
  workspace: string; on: boolean; server: boolean; autonomy: Autonomy; running: DispatchRun[]; recent: DispatchRun[];
  /** The roles on for this device (ADR 0237); `on` is true when any is. An older API answers without them. */
  roles?: DispatchRole[];
  /** Whether the Refine role, Backlog refinement, is on for this device (ADR 0230). */
  refine: boolean;
  /** Why regular sessions must wait, such as the daily limit or a full temp disk. */
  held: string | null;
  /** Why a due mending must wait. Older servers report only the shared hold. */
  mend_held?: string | null;
  claim_hold?: string | null;
  /** Sessions started today against `dispatch.daily_limit`, mendings against `dispatch.mend.daily_limit`,
   * and `dispatch.concurrency`; an older API omits it, or the mendings. */
  limits?: { today: number; daily: number; mend_today?: number; mend_daily?: number; concurrency: number };
  /** The clients the person unticked (dispatch.excluded_clients), also those this device cannot start right now. */
  excluded?: string[];
  next: { id: string; title: string; project: string; client: string; role: DispatchRole; handback?: boolean }[];
  /** Reviewed Tasks Land leaves until their Blockers land (ADR 0282), with what it says of
   * each ("waits for T-… to land"): a wait, not a failure. An older API omits it. */
  waiting?: { id: string; title: string; project: string; role: DispatchRole; waits_for: string[]; waits: string }[];
  /** Projects where Work starts no new Ready Task while reviewed work waits to land (ADR 0289); an older API omits it. */
  paused?: { project: string; count: number; since?: number | null; message: string }[];
  /** The clients it can start here (ADR 0222): available ones with a version, the rest with the reason. */
  clients: { client: string; label: string; available: boolean; version: string | null; reason: string | null;
    allowed: boolean; default: boolean;
    /** Whether the next unassigned Task at its place goes to it (ADR 0261); an older API omits it. */
    next?: boolean;
    /** The WSL distribution it was found in, or null for this system. */
    where: string | null }[];
  /** The client every unassigned Task goes to, or "" when they go to the clients in turn (ADR 0261); an older API omits it. */
  default_client?: string;
  /** Optional client per session-starting role; "" is Any (Rotation). An older API omits it. */
  role_clients?: Partial<Record<DispatchClientRole, string>>;
  /** The roles that may pin a client, including ones the strip does not show yet. */
  client_roles?: DispatchClientRole[];
  /** Unavailable pins and Review independence: each once while the condition holds. */
  role_client_notes?: { role: string; kind: string; text: string; task?: string }[];
  /** Projects this device clones because a role has work there and it has no folder (ADR 0253); an older API omits it. */
  setup?: { project: string; state: "cloning" | "failed" | "ready"; reason?: string; remote?: string; path?: string;
    distro?: string | null; next_at?: number; at: number; imprint_clone?: boolean }[];
  board_off?: string[];
  /** Other devices whose Dispatcher is on for this workspace. `decides` includes the Mend role check. */
  devices: { device: string; name: string; on: boolean; roles?: string[]; at: number; keep?: boolean; decides?: boolean }[];
  /** Whether Mend may decide for the person here, the switch beside Mend (ADR 0491); an older API omits it. */
  mend_decides?: boolean;
  /** Whether this device keeps to itself (ADR 0272); an older API omits it. */
  keep?: boolean;
  /** Paired devices, by id, that keep to themselves. */
  keeping?: string[];
  /** Deterministic flow-health signs, shown whether or not Mend is on (ADR 0299). */
  symptoms?: {
    kind: string; id: string; task?: string | null; title: string; facts: string; reason?: string;
    since?: number | null; age?: number; workspace: string; project?: string | null; device?: string | null;
    /** A not-landed Task's reason and what to do about it; the strip groups symptoms alike in both. */
    cause?: string | null; action?: string | null;
    links?: { label: string; url: string }[];
  }[];
  /** Role switches marked temporary on this device, with what restores them (ADR 0331); an older API omits it. */
  stopgaps?: { role: DispatchRole; previous: "on" | "off"; current: "on" | "off"; until_kind: "tasks" | "commits" | "date";
    until_value: string | string[]; condition: string }[];
  /** This device's gh calls and the GitHub budget left (ADR 0326); an older API omits it. */
  github?: GitHubBudget;
  /** The devices paired in this workspace that have a Dispatcher of their own (ADR 0681); an older API omits it. */
  paired?: PairedDispatcher[];
};
/** A paired device's Dispatcher as this device knows it without asking: what it last said on the Board, and why it
 * takes no change from here now (`why`, null while `state` is "ready"). */
export type PairedDispatcher = {
  fingerprint: string; name: string; state: "ready" | "refused" | "offline" | "paused" | "one_way"; why: string | null;
  /** The pairing it is asked through, and what that device calls the workspace the two share. */
  pair: string; workspace: string;
  roles: DispatchRole[]; mend_decides: boolean; keep: boolean;
  /** Ranyar has several workspaces of that device, and what it last said on the Board may be about any of them. */
  unknown?: boolean;
};
/** The limits the person also sets from a paired device (ADR 0610). Each holds for the whole device it is of. */
export type DispatchLimit = "dispatch.concurrency" | "dispatch.daily_limit" | "dispatch.mend.daily_limit"
  | "dispatch.session_minutes" | "dispatch.failure_limit" | "dispatch.review_rounds" | "dispatch.unlanded_limit";
/** A paired device's Dispatcher as that device answers it (ADR 0610). */
export type DispatchElsewhere = {
  roles: DispatchRole[]; role_clients: Partial<Record<DispatchClientRole, string>>; mend_decides: boolean; keep: boolean;
  /** Whether Board work is on there: without it no role can be. */
  board: boolean; all_roles: DispatchRole[];
  /** The clients a role may be pinned to there. */
  clients: string[];
  /** `fixed`: an environment variable of that device sets it. */
  limits: Partial<Record<DispatchLimit, { value: number; low: number; high: number; fixed: boolean }>>;
  held: string | null;
  /** Sessions running now and started today, over every workspace of that device. */
  running: number; today: number; mend_today: number;
};
/** What the person switches on any device's Dispatcher; exactly `roles` are on after it. */
export type DispatchChange = {
  roles?: DispatchRole[]; role_clients?: Partial<Record<DispatchClientRole, string>>; mend_decides?: boolean; keep?: boolean;
};
/** The Dispatcher's status, from the clients' last check. */
export function getDispatch() {
  return fetchAPI<DispatchStatus>("/api/tasks/dispatch");
}
/** The status after checking the clients again, as the strip does when it first opens: a POST
 * that needs the launch secret, since a check runs each client (ADR 0367). */
export function refreshDispatch() {
  return fetchAPI<DispatchStatus>("/api/tasks/dispatch/refresh", { method: "POST" });
}
/** What a switch answers: the switch's own state, not the whole status (ADR 0337). An older API
 * answers with the whole status, which holds these too. */
export type DispatchSwitch = Pick<DispatchStatus, "workspace" | "on" | "roles" | "refine" | "role_clients" | "mend_decides" | "keep" | "keeping" | "stopgaps">;
/** Switch this device's Dispatcher roles for the active workspace (exactly `roles` on), pin role
 * clients, keep-to-device, or the older on/refine switches; the person's choice only. With `roles`,
 * an `until_*` condition marks the roles it switches as a temporary stopgap (ADR 0331). */
export function setDispatch(change: DispatchChange & {
  on?: boolean; refine?: boolean;
  until_tasks?: string; until_commits?: string; until_date?: string;
}) {
  return fetchAPI<DispatchSwitch>("/api/tasks/dispatch", { method: "PUT", body: JSON.stringify(change) });
}
/** Whose Dispatcher is meant: the dashboard names the device, and Ranyar its pairing too (satellite/dispatchers.tsx). */
type DispatcherOf = Pick<PairedDispatcher, "fingerprint" | "pair">;
const dispatchElsewhere = (device: DispatcherOf) => `/api/tasks/dispatch/devices/${encodeURIComponent(device.fingerprint)}`;
/** Ask a paired device for its Dispatcher (ADR 0681). It takes the launch secret, as changing it does. */
export function getDispatchElsewhere(device: DispatcherOf) {
  return fetchAPI<DispatchElsewhere>(dispatchElsewhere(device));
}
/** Change it there, whole or not at all; what it is after it. An ApiError whose body says `unanswered` leaves open
 * whether the change was made; in Ranyar, one that says `canceled` had no PIN and changed nothing. */
export function changeDispatchElsewhere(device: DispatcherOf,
  change: DispatchChange & { limits?: Partial<Record<DispatchLimit, number>> }) {
  return fetchAPI<DispatchElsewhere>(dispatchElsewhere(device), { method: "PUT", body: JSON.stringify(change) });
}
export function stopDispatched(id: string) {
  return fetchAPI<{ run: DispatchRun; outcome?: StopOutcome }>(`/api/tasks/dispatch/${encodeURIComponent(id)}/stop`, { method: "POST" });
}
/** "Mend this Task" (ADR 0314): a mending of the Task on this device now, with or without a symptom.
 * The API refuses it with the reason when a limit or another device holds it back. */
export function mendTask(id: string) {
  return fetchAPI<{ run: { id: string; task: string; client: string; role: string; started_at: number } }>(
    `/api/tasks/${encodeURIComponent(id)}/mend`, { method: "POST", body: "{}" });
}
/** A Task a mending filed, as the Board knows it now. */
export type MendFiled = { id: string; title: string | null; status: TaskStatus | null };
/** One entry of this device's Mend log (ADRs 0311, 0315): a mending's diagnosis, or a repair
 * Imprint performed or refused (outcome `performed` or `refused`). */
export type MendLogEntry = {
  id: string; at: number; kind: string; task: string | null; title: string | null; project: string | null;
  diagnosis: string; outcome: string | null; detail: string | null; run: string | null; live_holder: boolean;
  /** The decision a performed or refused entry is about (ADR 0491); null or absent for a repair. */
  decision?: string | null;
  filed: MendFiled[];
};
export type MendLogPage = {
  workspace: string; device: string; total: number; offset: number; entries: MendLogEntry[];
  /** The offset of the next page, or null at the end. */
  next: number | null;
};
/** This device's Mend log for the workspace on show, newest first, one page at a time. */
export function getMendLog(offset = 0, limit = 20) {
  return fetchAPI<MendLogPage>(`/api/tasks/mend-log?offset=${offset}&limit=${limit}`);
}
/** What Mend settled for the person in the workspace on show, on any device, newest first (ADR 0497). */
export function getMendDecisions(offset = 0, limit = 20) {
  return fetchAPI<MendDecisions>(`/api/tasks/decisions?offset=${offset}&limit=${limit}`);
}
/** Change one of Mend's decisions; `follow_up` is the Task that changes finished work. */
export function changeMendDecision(task: string, id: string, body: { how: "answer" | "undo" | "take" | "follow_up"; option?: number; text?: string }) {
  return fetchAPI<{ how: string; task: BoardTask; reopened: boolean; follow_up: string | null }>(
    `/api/tasks/${encodeURIComponent(task)}/decisions/${encodeURIComponent(id)}`, { method: "POST", body: JSON.stringify(body) });
}
/** Comments agents addressed to the user, unread, and the Tasks waiting in Review. */
export function getTaskInbox() {
  return fetchAPI<TaskInbox>("/api/tasks/inbox");
}
export function markTaskCommentsRead(ids: string[], workspace?: string) {
  return fetchAPI<{ read: number }>("/api/tasks/inbox/read", { method: "POST", body: JSON.stringify({ ids, ...(workspace ? { workspace } : {}) }) });
}

/** Rename an agent on its workspace's Board; refused when another live session has the name. */
export function renameAgent(sessionId: string, name: string) {
  return fetchAPI<{ name: string }>(`/api/agents/${encodeURIComponent(sessionId)}/name`, { method: "POST", body: JSON.stringify({ name }) });
}
export function getAgentCalls(sessionId: string, before?: number, limit = 100) {
  const qs = new URLSearchParams({ limit: String(limit) });
  if (before !== undefined) qs.set("before", String(before));
  return fetchAPI<{ session: AgentSession; calls: AgentCall[] }>(`/api/agents/${encodeURIComponent(sessionId)}/calls?${qs}`);
}

// ── Home summary (ADR 0152) ────────────────────────────────────

/** A workspace at a glance: GET /api/dashboard, served from a snapshot. */
export type DashboardSummary = {
  workspace: string;
  total: number;
  project_count: number;
  /** The largest groups, [name, memories], largest first (at most 10 each). */
  projects: [string, number][];
  types: [string, number][];
  langs: [string, number][];
  lang_count: number;
  domains: [string, number][];
  domain_count: number;
  layers: [string, number][];
  topics: [string, number][];
  topic_count: number;
  source_count: number;
  /** Memories waiting for background LLM tagging. */
  tag_pending: number;
  /** Memories stored in the last 7 days. */
  added_7d: number;
  /** Memories stored per calendar month, the last 12, oldest first ("2026-11"). */
  timeline: { month: string; count: number }[];
  /** Sources of the newest memories, newest first. */
  recent: { source: string; project: string; type: string; timestamp: number | null; memories: number; title: string }[];
  /** When the snapshot was built (epoch seconds) and its age in seconds when served. */
  built_at: number;
  age: number;
  /** A newer snapshot is due or being built; ask again shortly. */
  stale: boolean;
  refreshing: boolean;
  refresh_error?: string;
  /** Only where the summary is a copy another device sent, as on Ranyar (ADR
   * 0555): that laptop's name, when the copy arrived (epoch seconds), and
   * `kept` when no laptop answered just now, so this is the last copy kept. */
  from?: { device: string; received_at: number; kept: boolean };
};

/** The active workspace's summary; `fresh` waits for an up-to-date one. */
export function getDashboard({ fresh = false }: { fresh?: boolean } = {}) {
  return fetchAPI<DashboardSummary>(`/api/dashboard${fresh ? "?fresh=1" : ""}`);
}

// ── Artifacts (ADRs 0406, 0407) ────────────────────────────────

/** A Demo (ADR 0419) is saved from a Presentation by the person; agents never publish one. */
export type ArtifactKind = "page" | "document" | "diagram" | "svg" | "image" | "code" | "demo" | "deck" | "canvas";
/** Who made an Artifact or a Version: an agent (its name and client) or the person. */
export type ArtifactAuthor = {
  kind: "agent" | "user" | "system"; device?: string; device_name?: string;
  name?: string | null; client?: string | null; session?: string | null;
};
export type ArtifactCard = {
  id: string; title: string; description: string; kind: ArtifactKind; project: string | null; tags: string[];
  pinned: boolean; created_at: number; updated_at: number; number: number; latest: string;
  by: ArtifactAuthor; created_by: ArtifactAuthor; thumbnail: boolean; link: string;
  /** What waits on it at a glance: the latest Version's note, its open Comments, its live
   * Public links and the Demos on this device that replay one of its Versions. */
  latest_note?: string; comments_open?: number; links_live?: number; demos?: number;
  /** In the Archive: nothing changed it for 30 days and nothing about it waits (ADR 0644). */
  archived?: boolean;
};
export type ArtifactVersion = {
  id: string; number: number; note: string; at: number; by: ArtifactAuthor; task: string | null; kind: ArtifactKind;
  entry: string; parent: string | null; restored_from: string | null; kept: boolean; pruned: boolean; thumbnail: boolean;
  files: { path: string; size: number; type: string }[]; size: number;
  /** Another Version has the same number: two devices published at once. */
  concurrent: boolean;
  /** The dashboard's link to this Version, which never moves. */
  link: string;
  /** Where the Artifact origin shows it; null when pruned or while the origin is not serving. */
  view: string | null;
  /** How many Public links show it now (ADR 0412). */
  shared: number;
  /** A Demo's Version: the Artifact and Version it replays, while that Artifact is on this device (ADR 0419). */
  presents?: { artifact: string; title: string; version: string; number: number; pruned: boolean } | null;
};
export type ArtifactOrigin = { port: number; url: string | null; error: string | null };
/** A Public link to one Version (ADR 0412), newest first. Its address comes
 * only in the answers to the person's POSTs, never in a GET. */
export type ArtifactLink = {
  link: string; version: string; number: number | null; host: string; expires_at: number; created_at: number;
  created_by: ArtifactAuthor; views: number;
  ended: null | { reason: "revoked" | "expired"; at: number; by: ArtifactAuthor };
  /** Not ended and not past its expiry when the server answered. */
  live: boolean;
  /** The address, its key in the fragment; null when this device does not hold the key. */
  url?: string | null;
};
export type ArtifactDetail = ArtifactCard & {
  workspace: string; versions: ArtifactVersion[]; links: ArtifactLink[]; origin?: ArtifactOrigin;
};
export type ArtifactLibrary = {
  workspace: string;
  /** One page of cards; `matched` counts those over every page, `in_archive` the ones the same filters and words
   * find in the Archive, `total` the workspace's, and `offset` is where this page starts. */
  artifacts: ArtifactCard[]; total: number; matched: number; in_archive: number; offset: number;
  /** How the search box found them: memory search, the words alone, or no query. */
  search: "ranked" | "text" | "";
  options: {
    projects: string[]; kinds: ArtifactKind[]; tags: string[]; clients: string[]; agents: string[];
    devices: { id: string; name: string }[];
  };
  origin: ArtifactOrigin;
};
export type ArtifactFilters = Partial<Record<"project" | "kind" | "client" | "agent" | "device" | "tag" | "q" | "workspace", string>> & {
  /** Only the Archive; without it the library, or both for a search. */
  archived?: boolean;
  /** Pinned ones in their place instead of first. */
  order?: "newest";
  offset?: number; limit?: number;
};

const artifactPath = (id: string, rest = "") => `/api/artifacts/${encodeURIComponent(id)}${rest}`;
const inWorkspace = (workspace?: string) => (workspace ? `?workspace=${encodeURIComponent(workspace)}` : "");

/** A page of the library, every field present whatever the server sent. */
export async function getArtifacts(filters: ArtifactFilters = {}): Promise<ArtifactLibrary> {
  const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v).map(([k, v]) => [k, String(v)])).toString();
  const raw = await fetchAPI<Partial<ArtifactLibrary>>(`/api/artifacts${qs ? `?${qs}` : ""}`);
  const list = <T,>(value: T[] | undefined) => (Array.isArray(value) ? value : []);
  const count = (value: unknown, otherwise: number) => (typeof value === "number" ? value : otherwise);
  const options: Partial<ArtifactLibrary["options"]> = raw?.options ?? {};
  const cards = list(raw?.artifacts);
  return {
    workspace: typeof raw?.workspace === "string" ? raw.workspace : "",
    artifacts: cards, total: count(raw?.total, cards.length), matched: count(raw?.matched, cards.length),
    in_archive: count(raw?.in_archive, 0), offset: count(raw?.offset, 0),
    search: raw?.search === "ranked" || raw?.search === "text" ? raw.search : "",
    options: {
      projects: list(options.projects), kinds: list(options.kinds), tags: list(options.tags),
      clients: list(options.clients), agents: list(options.agents), devices: list(options.devices),
    },
    origin: raw?.origin ?? { port: 0, url: null, error: null },
  };
}

export function getArtifact(id: string, workspace?: string) {
  return fetchAPI<ArtifactDetail>(artifactPath(id, inWorkspace(workspace)));
}

/** A file of a Version as the API serves it: plain text, or a download. */
export function artifactFileUrl(id: string, version: string, path: string, workspace?: string) {
  const file = path.split("/").map(encodeURIComponent).join("/");
  return `${API_BASE}${artifactPath(id, `/versions/${encodeURIComponent(version)}/files/${file}`)}${inWorkspace(workspace)}`;
}

/** A Version's text file, or null when the file is not text. */
export async function getArtifactText(id: string, version: string, path: string, workspace?: string): Promise<string | null> {
  const res = await fetch(artifactFileUrl(id, version, path, workspace));
  if (!res.ok) {
    const detail = await res.json().catch(() => ({})) as Record<string, unknown>;
    throw new ApiError(refusalMessage(res.status, detail, `Request failed (${res.status})`), detail);
  }
  return (res.headers.get("content-type") ?? "").startsWith("text/plain") ? res.text() : null;
}

export function artifactDownloadUrl(id: string, version: string, workspace?: string) {
  return `${API_BASE}${artifactPath(id, `/versions/${encodeURIComponent(version)}/download`)}${inWorkspace(workspace)}`;
}

export function artifactThumbnailUrl(id: string, version: string, workspace?: string) {
  return `${API_BASE}${artifactPath(id, `/versions/${encodeURIComponent(version)}/thumbnail`)}${inWorkspace(workspace)}`;
}

/** The person's change to an Artifact; the answer is the Artifact after it, or `{deleted}`. */
function changeArtifact<T = ArtifactDetail>(id: string, rest: string, body: object, workspace?: string) {
  return fetchAPI<T>(artifactPath(id, rest) + inWorkspace(workspace), { method: "POST", body: JSON.stringify(body) });
}
export const renameArtifact = (id: string, title: string, workspace?: string) => changeArtifact(id, "/rename", { title }, workspace);
export const describeArtifact = (id: string, description: string, workspace?: string) =>
  changeArtifact(id, "/describe", { description }, workspace);
export const tagArtifact = (id: string, tags: string[], workspace?: string) => changeArtifact(id, "/tag", { tags }, workspace);
export const pinArtifact = (id: string, pinned: boolean, workspace?: string) => changeArtifact(id, "/pin", { pinned }, workspace);
export const moveArtifact = (id: string, project: string | null, workspace?: string) => changeArtifact(id, "/move", { project }, workspace);
export const keepArtifactVersion = (id: string, version: string, kept: boolean, workspace?: string) =>
  changeArtifact(id, `/versions/${encodeURIComponent(version)}/keep`, { kept }, workspace);
export const restoreArtifactVersion = (id: string, version: string, workspace?: string) =>
  changeArtifact(id, `/versions/${encodeURIComponent(version)}/restore`, {}, workspace);
export const arrangeCanvas = (id: string, base: string, changes: import("./canvas-edits").LayoutChange[], workspace?: string) =>
  changeArtifact<{ latest: string; number: number; saved: boolean; skipped: string[] }>(id, "/arrange", { base, changes }, workspace);
export const deleteArtifact = (id: string, workspace?: string) =>
  changeArtifact<{ deleted: string }>(id, "/delete", {}, workspace);

// ── Comments (ADR 0417): read by a GET, written by the person's POSTs, each
// answered with the Comments as the shown Version has them.

/** Who wrote a Comment: the person, or a visitor of a Public link (unverified). */
export type ArtifactCommentAuthor = { kind: "person" } | { kind: "visitor"; name: string; link: string };
export type ArtifactComment = {
  id: string; version: string; number: number; text: string; author: ArtifactCommentAuthor;
  /** Where it was pinned on its own Version; null: on the whole Artifact. */
  pin: PinSpot | null;
  /** The pin to draw on the shown Version, null when there is none there. */
  here: PinSpot | null;
  /** Made on the shown Version, found again on it, its spot not on it, made on a later Version, or on the whole Artifact. */
  where: "own" | "carried" | "elsewhere" | "later" | "whole";
  state: "open" | "resolved"; at: number; by: ArtifactAuthor;
  resolved: null | { at: number; by: ArtifactAuthor };
  /** The agents' Versions that name it as addressed. */
  addressed: { version: string; number: number; at: number; by: ArtifactAuthor }[];
};
export type ArtifactComments = {
  artifact: string; version: string; number: number; open: number; comments: ArtifactComment[];
  /** The id of the Comment a POST made. */
  created?: string;
};
export function getArtifactComments(id: string, version: string, workspace?: string) {
  const qs = new URLSearchParams({ version });
  if (workspace) qs.set("workspace", workspace);
  return fetchAPI<ArtifactComments>(artifactPath(id, `/comments?${qs}`));
}
export const addArtifactComment = (id: string, comment: { version: string; text: string; pin: PinSpot | null }, workspace?: string) =>
  changeArtifact<ArtifactComments>(id, "/comments", { ...comment, shown: comment.version }, workspace);
export const changeArtifactComment = (id: string, comment: string, action: "resolve" | "reopen" | "delete", shown: string, workspace?: string) =>
  changeArtifact<ArtifactComments>(id, `/comments/${encodeURIComponent(comment)}/${action}`, { shown }, workspace);

// ── Demos (ADR 0419): saved by the person from a Presentation's recorded
// events, the batches the dashboard posted while presenting.

/** A Demo that replays a Version of an Artifact. */
export type ArtifactDemo = {
  id: string; title: string; number: number; latest: string; updated_at: number;
  /** The Versions of the presented Artifact it replays. */
  presents: string[]; link: string | null;
};
export type DemoSave = {
  batches: DemoBatch[]; link?: string | null;
  /** The presented Version; the first `meta` event's when left out. */
  version?: string; title?: string;
  /** An existing Demo to add a Version to; a new Demo without it. */
  demo?: string;
};
export type DemoSaved = ArtifactDetail & {
  saved: {
    kept: number; cut: number; dropped: number; redacted: Record<string, number>; usage: DemoUsage; length: number;
    /** The presented Version's files the Demo carries, and the ones its events name that did not fit. */
    carried: number; left_out: string[];
  };
};

export function getDemoUsage(bytes: number, presented = 0) {
  const count = (value: number) => Math.max(0, Math.floor(value));
  return fetchAPI<DemoUsage>(`/api/artifacts/demos/usage?bytes=${count(bytes)}&presented=${count(presented)}`);
}
export function getArtifactDemos(id: string, workspace?: string) {
  return fetchAPI<{ demos: ArtifactDemo[] }>(artifactPath(id, "/demos") + inWorkspace(workspace));
}
export const saveDemo = (id: string, save: DemoSave, workspace?: string) =>
  changeArtifact<DemoSaved>(id, "/demos", save, workspace);

// ── Public links (ADR 0412): every address arrives in the answer to a POST,
// which carries the dashboard's secret, and never goes into an address or a GET.

/** Whether this device can make Public links now, and why not. */
export type ArtifactShareHost = { viewer_mode?: "external" | "embedded"; viewer_host?: string | null; host: string | null; reason: string; default_hours: number; max_hours: number;
  /** What a link made now says before its id: the link name and its code, or "" (ADR 0625). */
  link_name?: string;
  /** Whether a link made now can carry a name at all: the relay says that its viewer reads one. */
  reads_names?: boolean;
  /** In Ranyar, the laptop that would make the link (ADR 0711): its name, and which pairing asks it. */
  device?: string; fingerprint?: string; pair?: string };
/** An Artifact with every link's address. */
export type ArtifactLinks = ArtifactDetail & { links: (ArtifactLink & { url: string | null })[] };
/** The link a share made, and the Artifact after it. */
export type ArtifactShared = ArtifactLinks & {
  /** In Ranyar, the laptop that made it; the answer there is only this and `created` (ADR 0711). */
  device?: string;
  created: { link: string; url: string; version: string; number: number; expires_at: number; artifact: string };
};

/** The share host the relay reports; `fresh` asks the relay again. */
export function getShareHost(workspace?: string, fresh = false) {
  const qs = new URLSearchParams();
  if (workspace) qs.set("workspace", workspace);
  if (fresh) qs.set("fresh", "true");
  const query = qs.toString();
  return fetchAPI<ArtifactShareHost>(`/api/artifacts/links/share-host${query ? `?${query}` : ""}`);
}
export const shareArtifactVersion = (id: string, version: string, hours: number, workspace?: string,
  preview?: { title: string; description: string }, named = true) =>
  changeArtifact<ArtifactShared>(id, `/versions/${encodeURIComponent(version)}/share`, { hours, preview, ...(!named && { named }) }, workspace);

/** The name this device puts in its Public links (ADR 0625), "" for none, and the random code beside it,
 * "" until the first name is saved. `heard_from` names the paired device it came from. */
export type LinkName = { name: string; code: string; set_at: number; heard_from: string };
export const getLinkName = () => fetchAPI<LinkName>("/api/artifacts/links/name");
export const setLinkName = (name: string) =>
  fetchAPI<LinkName>("/api/artifacts/links/name", { method: "POST", body: JSON.stringify({ name }) });
export const getArtifactLinkAddresses = (id: string, workspace?: string) =>
  changeArtifact<ArtifactLinks>(id, "/links", {}, workspace);
export const revokeArtifactLink = (id: string, link: string, workspace?: string) =>
  changeArtifact<ArtifactLinks>(id, `/links/${encodeURIComponent(link)}/revoke`, {}, workspace);

// ── Presentations (ADR 0418, docs/public-link-channels.md): the person's
// dashboard presents a live Public link through its own server, which seals
// what it posts and passes on what visitors do. Every request carries the
// dashboard's secret, the events stream included.

const presentPath = (id: string, link: string, rest = "", workspace?: string) =>
  `${artifactPath(id, `/links/${encodeURIComponent(link)}/present${rest}`)}${inWorkspace(workspace)}`;

/** Starts presenting a live link; refused (409) when the link is not live or no relay connection announced it. */
export function startPresentation(id: string, link: string, workspace?: string) {
  return fetchAPI<{ presentation: string }>(presentPath(id, link, "", workspace), { method: "POST", body: JSON.stringify({}) });
}

/** Posts one batch: "ended" when the server no longer presents the link (409). */
export async function postPresentFrames(id: string, link: string, batch: { key: boolean; events: unknown[] }, workspace?: string) {
  const res = await fetch(`${API_BASE}${presentPath(id, link, "/frames", workspace)}`, {
    method: "POST", headers: { "Content-Type": "application/json", ...personHeaders() }, body: JSON.stringify(batch),
  });
  if (res.status === 409) return "ended" as const;
  if (!res.ok) {
    const detail = await res.json().catch(() => ({})) as Record<string, unknown>;
    throw new ApiError(refusalMessage(res.status, detail, `Request failed (${res.status})`), detail);
  }
  return "ok" as const;
}

/** Stops presenting; sent as the page goes away too. */
export async function stopPresentation(id: string, link: string, workspace?: string) {
  await fetch(`${API_BASE}${presentPath(id, link, "/stop", workspace)}`, {
    method: "POST", headers: { "Content-Type": "application/json", ...personHeaders() }, body: "{}", keepalive: true,
  });
}

/** Asks every visitor who does not follow to follow (ADR 0425): "asked"; "not-presented" (409) when the server no
 * longer presents the link; "too-soon" (429) within a few seconds of the last ask. */
export async function askToFollow(id: string, link: string, workspace?: string) {
  const res = await fetch(`${API_BASE}${presentPath(id, link, "/follow", workspace)}`, {
    method: "POST", headers: { "Content-Type": "application/json", ...personHeaders() }, body: "{}",
  });
  if (res.status === 409) return "not-presented" as const;
  if (res.status === 429) return "too-soon" as const;
  if (!res.ok) {
    const detail = await res.json().catch(() => ({})) as Record<string, unknown>;
    throw new ApiError(refusalMessage(res.status, detail, `Request failed (${res.status})`), detail);
  }
  return "asked" as const;
}

/** Reads the Presentation's events stream until it ends or `signal` aborts:
 * each event's JSON to `onEvent`. Resolves when the server closed it;
 * rejects with the status when it refused it. */
export async function followPresentation(id: string, link: string, workspace: string | undefined,
  onEvent: (data: unknown) => void, signal: AbortSignal): Promise<void> {
  const res = await fetch(`${API_BASE}${presentPath(id, link, "/events", workspace)}`, { headers: personHeaders(), signal });
  if (!res.ok || !res.body) throw new PresentationRefused(res.status);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const take = (block: string) => {
    const data = block.split("\n").filter((line) => line.startsWith("data:")).map((line) => line.slice(5).replace(/^ /, "")).join("\n");
    if (!data) return;
    try { onEvent(JSON.parse(data)); } catch { /* not JSON: not an event */ }
  };
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n?/g, "\n");
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    blocks.forEach(take);
  }
  take(buffer);
}

/** The events stream was refused, with its status. */
export class PresentationRefused extends Error {
  readonly status: number;
  constructor(status: number) {
    super(`The Presentation's events were refused (${status})`);
    this.status = status;
  }
}

/** One setting's value, as the API shows it (secrets masked). */
export function getConfigValue(key: string) {
  return fetchAPI<{ key: string; value: unknown; source: string }>(`/api/config/${encodeURIComponent(key)}`);
}

// ── Notes ────────────────────────────────────────────────────────

/** What Istaryo did, or would do, about a Note's project: moved it by itself
 * (it can be undone) or suggests one. `because` is what the note says. */
export type NoteMove = { state: "moved" | "suggested"; project: string; because: string };
type NoteFacts = {
  id: string;
  title: string;
  /** Who wrote the title; "" without one. */
  titled_by: "" | "person" | "model";
  /** What the note is called: its title, else its first line. */
  heading: string;
  project: string;
  /** The person chose the project: nothing moves the note by itself. */
  picked: boolean;
  made_by: "person" | "echo" | "agent";
  /** The agent that wrote it, as it names itself; "" for the person's and Echo's. */
  agent?: string;
  created_at: number;
  edited_at: number;
  trashed_at: number | null;
  /** In the Trash: when it is deleted for good. */
  removed_at?: number;
  revision: number;
  move: NoteMove | null;
};
export type NoteRow = NoteFacts & { excerpt: string };
export type Note = NoteFacts & {
  body: string;
  summary: string;
  /** The text has not changed since it was summarized. */
  summary_current: boolean;
  /** Search and the agents have this text already. */
  searchable: boolean;
  /** Why the last try to store the searchable copy failed. */
  error: string;
  source: string;
};
export type NoteList = {
  notes: NoteRow[];
  /** How many match, beyond the ones listed. */
  total: number;
  /** How many each project holds in this view, whatever is searched for. */
  projects: Record<string, number>;
  trashed: number;
  /** The local model is installed: titles, Summarize and Tidy up work. */
  model: boolean;
  trash_days: number;
};
export type NoteVersion = {
  number: number; title: string; heading: string; body: string; edited_at: number; kept_at: number;
  /** What replaced it: typing, Tidy up, a restored version, or the text of another window or device. */
  reason: "edited" | "tidied" | "restored" | "elsewhere";
};
export type NoteView = "active" | "trash";

const notesPath = (workspace: string, rest = "", query: Record<string, string> = {}) =>
  `/api/notes${rest}?${new URLSearchParams({ ...query, ...(workspace && { workspace }) })}`;
const onNote = (workspace: string, id: string, rest = "", query?: Record<string, string>) =>
  notesPath(workspace, `/${encodeURIComponent(id)}${rest}`, query);
/** The API lists at most this many at a time. */
const NOTES_PAGE = 200;

/** The first `count` Notes of a view, the last edited first. */
export async function getNotes(workspace: string, { view = "active", query = "", project = "", count = 50 }: {
  view?: NoteView; query?: string; project?: string; count?: number;
} = {}): Promise<NoteList> {
  return readNotePages(count, (offset, limit) => fetchAPI<Partial<NoteList>>(notesPath(workspace, "", {
    view, query, project, offset: String(offset), limit: String(limit),
  })));
}

/** Both Notes stores serve the same bounded pages, over different routes. */
export async function readNotePages(count: number, read: (offset: number, limit: number) => Promise<Partial<NoteList>>): Promise<NoteList> {
  const notes = new Map<string, NoteRow>(); // By id: the list may move on between two requests.
  for (let offset = 0; ;) {
    const page = await read(offset, Math.min(NOTES_PAGE, count - offset));
    for (const note of page.notes ?? []) notes.set(note.id, note);
    offset += page.notes?.length ?? 0;
    if (!page.notes?.length || offset >= Math.min(count, page.total ?? 0)) {
      return {
        notes: [...notes.values()], total: page.total ?? notes.size, projects: page.projects ?? {}, trashed: page.trashed ?? 0,
        model: page.model ?? false, trash_days: page.trash_days ?? 30,
      };
    }
  }
}
export const getNote = (workspace: string, id: string) => fetchAPI<Note>(onNote(workspace, id));
/** What a person wrote is sent on when the page goes away meanwhile; a browser does that for at most 64 KiB. */
export const SENT_ON = 60_000;
const write = (method: "POST" | "PATCH", words: unknown): RequestInit => {
  const body = JSON.stringify(words);
  return { method, body, keepalive: new Blob([body]).size < SENT_ON };
};
/** The same id on a retry returns the Note as it is now. */
export const createNote = (workspace: string, note: { id: string; title: string; body: string; project?: string }) =>
  fetchAPI<Note>(notesPath(workspace), write("POST", note));
/** Save what changed on `revision`; refused with the code `changed` when that is no longer the latest.
 * `done`: the person left the note. `keep`: the text this replaces stays as a version. */
export const saveNote = (workspace: string, id: string,
  change: { revision: number; title?: string; body?: string; done?: boolean; keep?: boolean }) =>
  fetchAPI<Note>(onNote(workspace, id), write("PATCH", change));
export const pickNoteProject = (workspace: string, id: string, project: string) =>
  fetchAPI<Note>(onNote(workspace, id), { method: "PATCH", body: JSON.stringify({ project }) });
/** Take or decline the suggestion the person was shown, or keep or undo the move. */
export const decideNoteMove = (workspace: string, id: string, accept: boolean, project: string) =>
  fetchAPI<Note>(onNote(workspace, id, "/move"), { method: "POST", body: JSON.stringify({ accept, project }) });
export const trashNote = (workspace: string, id: string) => fetchAPI<Note>(onNote(workspace, id), { method: "DELETE" });
export const restoreNote = (workspace: string, id: string) => fetchAPI<Note>(onNote(workspace, id, "/restore"), { method: "POST" });
/** Delete a Note in the Trash for good. */
export const removeNote = (workspace: string, id: string) =>
  fetchAPI<{ removed: string }>(onNote(workspace, id, "", { forever: "true" }), { method: "DELETE" });
export const summarizeNote = (workspace: string, id: string) => fetchAPI<Note>(onNote(workspace, id, "/summarize"), { method: "POST" });
/** Answers once the local model is through the whole note; refused with the code `stopped` after `stopTidyingNote`. */
export const tidyNote = (workspace: string, id: string, revision: number) =>
  fetchAPI<Note>(onNote(workspace, id, "/tidy"), { method: "POST", body: JSON.stringify({ revision }) });
export const stopTidyingNote = (workspace: string, id: string) =>
  fetchAPI<{ stopping: boolean }>(onNote(workspace, id, "/tidy/stop"), { method: "POST" });
export async function getNoteVersions(workspace: string, id: string) {
  const answer: { versions?: NoteVersion[]; kept?: number } = await fetchAPI(onNote(workspace, id, "/versions"));
  return { versions: answer.versions ?? [], kept: answer.kept ?? 10 };
}
export const restoreNoteVersion = (workspace: string, id: string, number: number, revision: number) =>
  fetchAPI<Note>(onNote(workspace, id, `/versions/${number}/restore`), { method: "POST", body: JSON.stringify({ revision }) });
