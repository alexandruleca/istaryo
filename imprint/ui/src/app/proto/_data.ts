// Invented data for the tablet prototypes (T-f64vm). Nothing here comes from
// a real workspace: devices, projects, chats and notes are made up.
import type { Turn } from "../chat/_lib/turns";

export type Device = { id: string; name: string; kind: "windows" | "macos" | "linux" | "android"; home?: boolean; online: boolean; starts: boolean };
export const DEVICES: Device[] = [
  { id: "ws", name: "Workstation", kind: "windows", home: true, online: true, starts: true },
  { id: "mb", name: "MacBook", kind: "macos", online: true, starts: true },
  { id: "bb", name: "build-box", kind: "linux", online: true, starts: false },
];

export type Chat = { id: string; title: string; group: string };
export const CHATS: Chat[] = [
  { id: "c1", title: "Retry backoff for the upload queue", group: "Today" },
  { id: "c2", title: "Summarize this week's decisions", group: "Today" },
  { id: "c3", title: "Sourdough schedule for Saturday", group: "Today" },
  { id: "c4", title: "Compare SQLite WAL settings", group: "Yesterday" },
  { id: "c5", title: "Release notes for lumen-web 2.3", group: "Yesterday" },
  { id: "c6", title: "Why is the tidepool build slow?", group: "Previous 7 days" },
  { id: "c7", title: "Packing list for Lisbon", group: "Previous 7 days" },
  { id: "c8", title: "Explain CRDT text merging", group: "Previous 7 days" },
  { id: "c9", title: "Name ideas for the field app", group: "Previous 7 days" },
];

export type SessionState = "waiting" | "working" | "idle" | "done";
export type Session = {
  id: string; title: string; client: string; project: string; device: string; state: SessionState; ago: string; group: string;
};
export const SESSIONS: Session[] = [
  { id: "s1", title: "Add rate limiting to the upload endpoint", client: "Claude Code", project: "harbor-api", device: "Workstation", state: "waiting", ago: "now", group: "Today" },
  { id: "s2", title: "Fix the flaky checkout e2e test", client: "Codex", project: "lumen-web", device: "MacBook", state: "working", ago: "2 min", group: "Today" },
  { id: "s3", title: "Profile the nightly import", client: "Cursor", project: "tidepool", device: "build-box", state: "idle", ago: "12 min", group: "Today" },
  { id: "s4", title: "Write the README for field-notes", client: "Claude Code", project: "field-notes", device: "Workstation", state: "done", ago: "2 h", group: "Today" },
  { id: "s5", title: "Upgrade the image pipeline to sharp 0.34", client: "Grok", project: "lumen-web", device: "MacBook", state: "done", ago: "1 d", group: "Yesterday" },
];

export const STATE_TEXT: Record<SessionState, string> = {
  waiting: "Needs you", working: "Working", idle: "Idle", done: "Finished",
};

export type Need = { id: string; kind: "permission" | "question"; title: string; detail: string; session: string; device: string; project: string; client: string; ago: string };
export const NEEDS: Need[] = [
  { id: "n1", kind: "permission", title: "Run a command", detail: "npm test -- uploads", session: "Add rate limiting to the upload endpoint", device: "Workstation", project: "harbor-api", client: "Claude Code", ago: "now" },
  { id: "n2", kind: "question", title: "Keep the old selector as a fallback?", detail: "The checkout button changed its test id in 2.3. Keep both for one release, or switch the test over?", session: "Fix the flaky checkout e2e test", device: "MacBook", project: "lumen-web", client: "Codex", ago: "4 min" },
];

export type NoteRow = { id: string; title: string; project: string; time: string; group: string; preview: string };
export const NOTES: NoteRow[] = [
  { id: "o1", title: "Upload limits: numbers to check", project: "harbor-api", time: "14:05", group: "Today", preview: "Free plan 20 a minute, team plan 120…" },
  { id: "o2", title: "Offsite agenda, first draft", project: "Team", time: "09:40", group: "Today", preview: "Day one: roadmap, then a long lunch…" },
  { id: "o3", title: "Interview questions for the backend role", project: "Hiring", time: "Yesterday", group: "Yesterday", preview: "Ask about a migration they regret…" },
  { id: "o4", title: "Groceries", project: "Home", time: "Yesterday", group: "Yesterday", preview: "Oat milk, lemons, rye flour, coffee" },
  { id: "o5", title: "Ideas: offline mode for tidepool", project: "tidepool", time: "Wed", group: "Previous 7 days", preview: "Queue writes locally, show a quiet badge…" },
  { id: "o6", title: "lumen-web design review", project: "lumen-web", time: "Tue", group: "Previous 7 days", preview: "Cards feel heavy on small screens…" },
  { id: "o7", title: "Book notes: The Design of Everyday Things", project: "Reading", time: "Mon", group: "Previous 7 days", preview: "Signifiers beat affordances you can't see…" },
];

export const NOTE_BODY = `Before the rate limiter ships, check these against last month's traffic.

Limits per plan
– Free: 20 uploads a minute, 200 an hour
– Team: 120 a minute, no hourly cap
– Import jobs skip the limiter but keep their own queue

To check
✓ Peak minute on the free plan last month (it was 14)
○ Whether the mobile app retries on 429 or gives up
○ Retry-After in seconds, not a date

Open question: should a 429 count as a failed attempt for the upload queue's backoff? I lean no. The server asked us to wait; nothing failed.`;

/** The Ask chat, mid-reply: the second answer is still streaming. */
export const CHAT_TURNS: Turn[] = [
  { role: "user", text: "What did we decide about retry backoff for the upload queue?" },
  {
    role: "assistant", streaming: false, steps: [
      { kind: "tool", name: "search", args: { query: "upload queue retry backoff" }, result: "3 decisions, 2 notes" },
      {
        kind: "text", text: `You settled it on **December 12** in harbor-api, after the outage where retries piled up:

1. **Exponential backoff with full jitter**: wait a random time between 0 and \`min(30 s, 500 ms × 2ⁿ)\`.
2. **Eight attempts at most**, then the job moves to the dead-letter list, where the dashboard shows it.
3. **A 429 or 503 with Retry-After wins** over the computed wait.

The code is in \`src/queue/retry.ts\`. One thing was left open: whether a 429 should count as an attempt at all.`,
      },
    ],
  },
  { role: "user", text: "Turn that into a short checklist for the PR review." },
  {
    role: "assistant", streaming: true, steps: [
      {
        kind: "text", text: `Here is a checklist you can paste into the pull request:

- The wait is \`random(0, min(cap, base × 2ⁿ))\` with base 500 ms and cap 30 s
- The eighth failure moves the job to the dead-letter list and logs its id
- Retry-After is read in seconds and overrides the computed wait
- A test covers`,
      },
    ],
  },
];

/** An agent session on a paired device, stopped at a permission request. */
export type AgentRow =
  | { kind: "user"; text: string }
  | { kind: "text"; text: string }
  | { kind: "tool"; verb: string; target: string; extra?: string };
export const AGENT_ROWS: AgentRow[] = [
  { kind: "user", text: "Add per-user rate limiting to POST /uploads: 20 requests a minute on the free plan, 429 with Retry-After. Reuse the Redis client we already have." },
  { kind: "text", text: "I'll look at how the upload route and the Redis client are wired first." },
  { kind: "tool", verb: "Read", target: "src/routes/uploads.ts" },
  { kind: "tool", verb: "Read", target: "src/lib/redis.ts" },
  { kind: "tool", verb: "Searched", target: "“rateLimit” in src", extra: "no matches" },
  { kind: "text", text: "There is no limiter yet. I added a small sliding-window limiter in `src/middleware/rate-limit.ts` that keys on the user id and the plan, and put it in front of the upload route only. Import jobs skip it." },
  { kind: "tool", verb: "Edited", target: "src/middleware/rate-limit.ts", extra: "+48" },
  { kind: "tool", verb: "Edited", target: "src/routes/uploads.ts", extra: "+3 −1" },
  { kind: "tool", verb: "Edited", target: "test/uploads.test.ts", extra: "+36" },
  { kind: "text", text: "Now I'll run the upload tests." },
];
