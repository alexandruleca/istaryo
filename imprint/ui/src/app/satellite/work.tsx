import { useEffect, useState } from "react";
import {
  TASK_STATUSES, type BoardData, type BoardTask, type NeedsYouList, type NeedsYouRow, type TaskDetails, type TaskProgress, type TaskStats,
} from "@/lib/api";
import type { Api, LocalApi } from "@/lib/data-source";
import { BoardView } from "@/components/agents/board/board";
import { TaskStatistics } from "@/components/agents/board/statistics";
import { linkTask } from "@/components/agents/board/task-sheet";
import type { NeedsYouEntry } from "@/components/home/needs-you";
import { LinkedText } from "@/components/linked-text";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { Back, change, hint, PhoneSource, readView, Save, useLocal } from "./local";
import { ItemCard, PageCard, SatellitePage } from "./frame";
import { useWidth } from "./shell";

/** read/board: the desktop's BoardData from the phone's synced Board, with its Features beside the columns. */
export type PhoneBoard = BoardData & { features: BoardTask[] };
const statusLabel = (status: string) => status.replace("_", " ");
type BoardProps = {
  task?: string;
  seeAll: (kind?: NeedsYouRow["kind"]) => void;
  onOpenEntry: (entry: NeedsYouEntry) => void;
};

const BOARD = "The workspace's Tasks, shared by every connected agent and kept on this device: what is ready, who is working on what, and what is stuck or waiting for you.";

const task = (id: string) => readView<TaskDetails>("task", { id });

/** The phone's synced Board knows which devices decide, even offline.
 * Earlier hosts return just the rows. */
export async function readBoardNeeds(): Promise<NeedsYouList> {
  const board = await readView<NeedsYouList | NeedsYouRow[]>("needs", { mend: true });
  if (Array.isArray(board)) return { workspace: "default", rows: board };
  return { workspace: "default", rows: board.rows ?? [], mend: board.mend };
}

/** A Question's answer and a dismissal: the phone's change/* views, written
 * to the phone's Board at once, offline too, and synced at the next exchange.
 * The Board's drawer and strip and Needs you (needs.tsx) make them. */
export const NEEDS_WRITES: Pick<Api, "answerQuestion" | "dismissNeedsYou" | "dismissNeedsYouRows"> = {
  answerQuestion: async (id, { option, text, question }) => {
    const done: { reopened: boolean; follow_up: string | null } = await change("question", { id, question, option, text });
    return { task: (await task(id)).task, ...done };
  },
  dismissNeedsYou: async row => { await change("dismiss", { id: row.id }); return { dismissed: true }; },
  dismissNeedsYouRows: async rows => {
    for (const row of rows) await change("dismiss", { id: row.id });
    return { dismissed: rows.length };
  },
};

/** The desktop Board's readers and writers, each answered by the phone's own
 * views in the desktop function's shape (ADR 0556). The drawer's moves and
 * comments are the phone's change/* views too; every other change to a Task
 * is the laptop's. The surrounding NeedsSource supplies the strip and the
 * drawer's Question so all readers of tasks-needs-you see the same rows. */
const BOARD_API: LocalApi = {
  getBoard: filters => readView<PhoneBoard>("board", filters),
  getProgress: filters => readView<TaskProgress>("progress", filters),
  getTaskStats: project => readView<TaskStats>("stats", { project }),
  getTask: task,
  changeTask: async (id, action, body = {}) => {
    if (action !== "move" && action !== "comment") throw Error(`This device does not ${action} a Task; a laptop's dashboard does.`);
    await change(action, { id, ...body });
    return { task: (await task(id)).task };
  },
};

/** One Task on a phone: its details, its Question, a move and its comments. */
export function Detail({ id, close }: { id: string; close: () => void }) {
  const { data, notice, reload } = useLocal<TaskDetails>("task", { id });
  const task = data?.task;
  const question = data?.question;
  // The address names the Task shown, as the tablet's drawer does, for a link's Back.
  useEffect(() => { linkTask(id); return () => linkTask(null); }, [id]);
  return <>
    <Back close={close} />
    {notice}
    {task && <>
      <PageCard role="article">
        <p className={hint}>{id} · {task.project} · {task.priority}</p>
        <h2 className="text-lg font-semibold">{task.title}</h2>
        <p className="whitespace-pre-wrap"><LinkedText text={task.description} /></p>
        {task.acceptance.map((item, i) => <p key={i}>• <LinkedText text={item} /></p>)}
        {task.blocked && !question && <p>Blocked · {task.blocked.reason}</p>}
        {task.kind !== "feature" && <Save label="Move Task" submit={fields => change("move", { id, ...fields })} done={reload}>
          <select key={task.status} className="h-11 rounded-lg border bg-background px-2" name="status" aria-label="Status" defaultValue={task.status}>
            {TASK_STATUSES.map(s => <option value={s} key={s}>{statusLabel(s)}</option>)}
          </select>
        </Save>}
      </PageCard>
      {question && <PageCard>
        <h2 className="font-semibold">{question.text}</h2>
        {question.options.map(text => <Save key={text} label={text}
          submit={() => change("question", { id, question: question.id, text })} done={reload} />)}
        <Save label="Send answer" submit={fields => change("question", { id, question: question.id, ...fields })} done={reload}>
          <Textarea required aria-label="Your answer" name="text" placeholder="Or write an answer" />
        </Save>
      </PageCard>}
      <PageCard>
        <h2 className="font-semibold">Comments</h2>
        {task.comments.map(comment => <p className="border-t pt-3 whitespace-pre-wrap" key={comment.id}><LinkedText text={comment.text} /></p>)}
        <Save label="Add comment" submit={fields => change("comment", { id, ...fields })} done={reload}>
          <Textarea required name="text" aria-label="Comment" placeholder="Reply to this Task" />
        </Save>
      </PageCard>
    </>}
  </>;
}

/** A phone's Board: today's list, a status at a time, each Task opening on a tap. */
function TaskList({ open }: { open: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const { data: board, notice } = useLocal<PhoneBoard>("board", {}, "sync");
  const data = board && [...TASK_STATUSES.flatMap(status => board.columns[status]), ...board.features];
  return <>
    <Input type="search" aria-label="Find Tasks" placeholder="Find Tasks or projects" value={query} onChange={e => setQuery(e.target.value)} />
    {notice}
    {data?.length === 0 && <p>No Tasks on this phone yet.</p>}
    {TASK_STATUSES.map(status => {
      const tasks = data?.filter(t => t.status === status && [t.project, t.id, t.title].join(" ").toLowerCase().includes(query.toLowerCase()));
      return tasks?.length ? <section key={status} className="grid gap-2">
        <h2 className="mt-2 text-sm font-medium capitalize">{statusLabel(status)} · {tasks.length}</h2>
        {tasks.map(t => <ItemCard key={t.id} title={t.title} meta={[t.priority, t.id, t.project].join(" · ")} open={() => open(t.id)} />)}
      </section> : null;
    })}
  </>;
}

/** A tablet's Board: the desktop's BoardView on the phone's Board, its drawer
 * put in this page so it takes the page's touch targets and keyboard room. */
function DesktopBoard({ task, seeAll, onOpenEntry }: BoardProps) {
  const [drawer, setDrawer] = useState<HTMLElement | null>(null);
  // A notification's Task opens in the drawer; leaving the page closes it.
  useEffect(() => { linkTask(task ?? null); return () => linkTask(null); }, [task]);
  return <PhoneSource api={BOARD_API}>
    {/* The desktop Board pads its own rows to the page's edge. */}
    <div className="-mx-8 text-sm"><BoardView onSeeAll={seeAll} onOpenEntry={onOpenEntry} drawerContainer={drawer} /></div>
    <div ref={setDrawer} />
  </PhoneSource>;
}

/** The Board: from 768 px the desktop's (ADR 0556), on a phone today's list (ADR 0559). */
export function Board({ task, ...needs }: BoardProps) {
  const tablet = useWidth(768) === true;
  // "new", the Task a phone shows, or the one a notification opened.
  const [open, setOpen] = useState(task ?? "");
  const close = () => setOpen("");
  return <SatellitePage title="Board" description={BOARD} width="full"
    actions={open !== "new" && (tablet || !open) && <div className="flex items-center gap-2">
      {!tablet && <PhoneSource api={BOARD_API}><TaskStatistics /></PhoneSource>}
      <Button className="h-11 flex-1" onClick={() => setOpen("new")}>New Task</Button>
    </div>}>
    {open === "new" ? <>
      <Back close={close} />
      <PageCard>
        <Save label="Add to Backlog" submit={fields => change("create", fields)} done={close}>
          <Input required name="title" placeholder="Task title" aria-label="Task title" />
          <Input required name="project" placeholder="Project" aria-label="Project" />
          <Textarea name="description" placeholder="Description" aria-label="Description" />
        </Save>
      </PageCard>
    </> : tablet ? <DesktopBoard task={open || undefined} {...needs} />
      : open ? <Detail id={open} close={close} /> : <TaskList open={setOpen} />}
  </SatellitePage>;
}
