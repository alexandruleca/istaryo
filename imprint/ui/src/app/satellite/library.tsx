import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import type { CoreMemory, SkillItem } from "@/lib/api";
import { Back, change, hint, Save, useLocal } from "./local";
import { ItemCard, PageCard, SatellitePage } from "./frame";

type Editor = { id: string; close: () => void };

const ARTIFACTS = "What your agents made for you to look at: pages, documents, diagrams and code, kept on this device and your paired devices. Previews show static files; scripts do not run.";
const CORE = "The preferences and guidelines Istaryo keeps about you, the same on every paired device.";
const SKILLS = "Skills and personas you keep once, the same on every paired device. This device keeps them without installing them into any client.";

type Artifact = { id: string; kind: string; title: string; description: string };
type FileView = { title: string; version: string; files: string[]; path: string; type: string;
  image?: string; text?: string; comments: string[] };

function Viewer({ id, close }: Editor) {
  const [file, setFile] = useState({});
  const { data, notice, reload } = useLocal<FileView>("artifact", { id, ...file });
  return <>
    <Back close={close} />
    {notice}
    {data && <>
      <h2 className="font-semibold">{data.title}</h2>
      <select aria-label="File" className="h-11 min-w-0 rounded-lg border bg-card px-2" value={data.path}
        onChange={e => setFile({ path: e.target.value, version: data.version })}>
        {data.files.map(path => <option key={path}>{path}</option>)}
      </select>
      {data.image ? <img alt={data.title} src={"data:" + data.type + ";base64," + data.image} />
        : data.text == null ? <p>This file has no text preview.</p>
        : data.type.startsWith("text/html") ? <iframe className="h-[55vh] w-full rounded-lg bg-white"
          title={data.title} sandbox="" srcDoc={data.text} />
        : data.path.endsWith(".md") ? <PageCard><Markdown remarkPlugins={[remarkGfm]}>{data.text}</Markdown></PageCard>
        : <pre className="overflow-auto text-sm whitespace-pre-wrap">{data.text}</pre>}
      <PageCard>
        <h3 className="font-semibold">Comments</h3>
        {data.comments.map((text, i) => <p key={i}>{text}</p>)}
        <Save label="Add comment" submit={fields => change("artifact-comment", { id, version: data.version, ...fields })} done={reload}>
          <Textarea required aria-label="Comment" name="text" placeholder="Comment on this version" />
        </Save>
      </PageCard>
    </>}
  </>;
}

/** The phone's Artifacts; `open` is one to show at once, as a search result opens it. */
export function Artifacts({ open }: { open?: string }) {
  const [id, setId] = useState(open ?? "");
  const { data, notice } = useLocal<Artifact[]>("artifacts", {}, "sync");
  return <SatellitePage title="Artifacts" count={data?.length} description={ARTIFACTS} width="full">
    {id ? <Viewer id={id} close={() => setId("")} /> : <>
      {notice}
      {data?.length === 0 && <p>No Artifacts on this phone yet.</p>}
      {data?.map(a => <ItemCard key={a.id} meta={a.kind + " · " + a.id} title={a.title} detail={a.description} open={() => setId(a.id)} />)}
    </>}
  </SatellitePage>;
}

export function Core() {
  const { data, notice, reload } = useLocal<CoreMemory[]>("core", {}, "sync");
  const [item, setItem] = useState<CoreMemory | "new">();
  const close = () => { setItem(undefined); reload(); };
  const current = item === "new" ? undefined : item;
  return <SatellitePage title="Core memories" description={CORE} width="full"
    actions={!item && <Button className="h-11" onClick={() => setItem("new")}>New preference</Button>}>
    {item ? <>
      <Back close={close} />
      <Save label={current ? "Save changes" : "Save preference"} done={close}
        submit={fields => change("save-core", { id: current?.id, version: current?.updated_at, ...fields })}>
        <Textarea required name="text" aria-label="Core memory" defaultValue={current?.text} className="min-h-48" />
      </Save>
    </> : <>
      {notice}
      {data?.map(c => <ItemCard key={c.id} open={() => setItem(c)} title={c.text} meta={[c.kind, c.scope, c.state].join(" · ")} />)}
    </>}
  </SatellitePage>;
}

function Instructions({ id, close }: Editor) {
  const { data, notice } = useLocal<SkillItem>("skill", { id });
  const main = data?.kind === "skill" ? "SKILL.md" : "PERSONA.md";
  return <>
    <Back close={close} />
    {notice}
    {data && <>
      <h2 className="font-semibold">{data.name}</h2>
      {data.origin === "builtin" ? <pre className="whitespace-pre-wrap">{data.files?.[main]}</pre>
        : <Save label="Save changes" submit={fields => change("save-skill", { id, hash: data.hash, ...fields })} done={close}>
          <Textarea required name="text" defaultValue={data.files?.[main]} aria-label="Instructions" className="min-h-64" />
        </Save>}
      {Object.entries(data.files || {}).filter(([path]) => path !== main).map(([path, text]) =>
        <details key={path}><summary>{path}</summary><pre className="whitespace-pre-wrap">{text}</pre></details>)}
    </>}
  </>;
}

export function Skills() {
  const { data, notice, reload } = useLocal<SkillItem[]>("skills", {}, "sync");
  const [id, setId] = useState("");
  const close = () => { setId(""); reload(); };
  return <SatellitePage title="Skills and personas" count={data?.length} description={SKILLS} width="full"
    actions={!id && <Button className="h-11" onClick={() => setId("new")}>New skill or persona</Button>}>
    {id === "new" ? <>
      <Back close={close} />
      <Save label="Save instructions" submit={fields => change("save-skill", fields)} done={close}>
        <select name="kind" aria-label="Kind" className="h-11 rounded-lg border bg-card px-2">
          <option value="skill">Skill</option><option value="persona">Persona</option>
        </select>
        <Input required name="name" aria-label="Name" placeholder="Name" />
        <Input required name="description" aria-label="Description" placeholder="Description" />
        <Textarea required name="text" aria-label="Instructions" placeholder="Instructions" className="min-h-48" />
      </Save>
    </> : id ? <Instructions id={id} close={close} /> : <>
      <p className={hint}>Changes sync to your paired devices. This phone keeps a local copy.</p>
      {notice}
      {data?.map(s => <ItemCard key={s.id} meta={s.kind + " · " + s.state} title={s.name} detail={s.description} open={() => setId(s.id)} />)}
    </>}
  </SatellitePage>;
}
