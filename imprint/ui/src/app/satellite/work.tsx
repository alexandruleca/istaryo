import { useState } from "react";
import { toast } from "sonner";
import { TASK_STATUSES, type BoardData, type BoardTask, type TaskQuestion } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { NeedsCard, type Activity, type OpenSessionAt } from "./home";
import { Back, change, hint, Save, useLocal } from "./local";
import { ItemCard, PageCard, SatellitePage } from "./frame";

type Task = Omit<BoardTask, "comments"> & { comments: string[]; question?: TaskQuestion };
/** read/board: the desktop's BoardData from the phone's synced Board, with its Features beside the columns. */
export type PhoneBoard = BoardData & { features: BoardTask[] };
const statusLabel = (status: string) => status.replace("_", " ");

const BOARD = "The workspace's Tasks, shared by every connected agent and kept on this device: what is ready, who is working on what, and what is stuck or waiting for you.";
const NEEDS = "What your agents and the Board wait on you for, one entry per Task: agents waiting for an answer, and the Board's requests to you.";

function Detail({ id, close }: { id: string; close: () => void }) {
  const { data: task, notice, reload } = useLocal<Task>("task", { id });
  const question = task?.question;
  return <>
    <Back close={close} />
    {notice}
    {task && <>
      <PageCard role="article">
        <p className={hint}>{id} · {task.project} · {task.priority}</p>
        <h2 className="text-lg font-semibold">{task.title}</h2>
        <p className="whitespace-pre-wrap">{task.description}</p>
        {task.acceptance.map((item, i) => <p key={i}>• {item}</p>)}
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
        {task.comments.map((text, i) => <p className="border-t pt-3 whitespace-pre-wrap" key={i}>{text}</p>)}
        <Save label="Add comment" submit={fields => change("comment", { id, ...fields })} done={reload}>
          <Textarea required name="text" aria-label="Comment" placeholder="Reply to this Task" />
        </Save>
      </PageCard>
    </>}
  </>;
}

export function Board({ task }: { task?: string }) {
  const [open, setOpen] = useState(task ?? "");
  const [query, setQuery] = useState("");
  const { data: board, notice, reload } = useLocal<PhoneBoard>("board", {}, "sync");
  const close = () => { setOpen(""); reload(); };
  const data = board && [...TASK_STATUSES.flatMap(status => board.columns[status]), ...board.features];
  return <SatellitePage title="Board" description={BOARD} width="full"
    actions={!open && <Button className="h-11" onClick={() => setOpen("new")}>New Task</Button>}>
    {open === "new" ? <>
      <Back close={close} />
      <PageCard>
        <Save label="Add to Backlog" submit={fields => change("create", fields)} done={close}>
          <Input required name="title" placeholder="Task title" aria-label="Task title" />
          <Input required name="project" placeholder="Project" aria-label="Project" />
          <Textarea name="description" placeholder="Description" aria-label="Description" />
        </Save>
      </PageCard>
    </> : open ? <Detail id={open} close={close} /> : <>
      <Input type="search" aria-label="Find Tasks" placeholder="Find Tasks or projects" value={query} onChange={e => setQuery(e.target.value)} />
      {notice}
      {data?.length === 0 && <p>No Tasks on this phone yet.</p>}
      {TASK_STATUSES.map(status => {
        const tasks = data?.filter(t => t.status === status && [t.project, t.id, t.title].join(" ").toLowerCase().includes(query.toLowerCase()));
        return tasks?.length ? <section key={status} className="grid gap-2">
          <h2 className="mt-2 text-sm font-medium capitalize">{statusLabel(status)} · {tasks.length}</h2>
          {tasks.map(t => <ItemCard key={t.id} title={t.title} meta={[t.priority, t.id, t.project].join(" · ")} open={() => setOpen(t.id)} />)}
        </section> : null;
      })}
    </>}
  </SatellitePage>;
}

/** Needs you: the same entries as Home's cards and the shell's count (ADR
 * 0538), with Dismiss for the Board's requests and each Task's details here. */
export function Needs({ activity, openSession }: { activity: Activity; openSession: OpenSessionAt }) {
  const [open, setOpen] = useState("");
  const refresh = activity.reload;
  return <SatellitePage title="Needs you" description={NEEDS} width="medium">
    {open ? <Detail id={open} close={() => { setOpen(""); refresh(); }} /> : <>
      {!activity.entries.length && <p>Nothing waits for you.</p>}
      {activity.entries.map(entry => <NeedsCard key={entry.key} entry={entry} openSession={openSession} openTask={setOpen}
        refresh={refresh} dismiss={async row => {
          try { await change("dismiss", { id: row.id }); refresh(); }
          catch (e) { toast.error(e instanceof Error ? e.message : String(e)); }
        }} />)}
    </>}
  </SatellitePage>;
}
