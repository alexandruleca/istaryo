import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import type { CoreMemory, SkillItem } from "@/lib/api";
import { Back, change, hint, Row, Save, useLocal } from "./local";
import { ArtifactViewer } from "./artifacts/viewer";

type Editor = { id: string; close: () => void };

type Artifact = { id: string; kind: string; title: string; description: string };

/** The open Artifact (artifacts/viewer.tsx): it fills the box it is given, its own Back calls `close`. */
export function Viewer({ id, close }: Editor) {
  return <ArtifactViewer key={id} id={id} close={close} />;
}

export function Artifacts() {
  const [id, setId] = useState("");
  const { data, notice } = useLocal<Artifact[]>("artifacts", {}, "sync");
  if (id) return <Viewer id={id} close={() => setId("")} />;
  return <>
    {notice}
    {data?.length === 0 && <p>No Artifacts on this phone yet.</p>}
    {data?.map(a => <Row key={a.id} meta={a.kind + " · " + a.id} title={a.title} detail={a.description} open={() => setId(a.id)} />)}
  </>;
}

export function Core() {
  const { data, notice, reload } = useLocal<CoreMemory[]>("core", {}, "sync");
  const [item, setItem] = useState<CoreMemory | "new">();
  const close = () => { setItem(undefined); reload(); };
  if (item) {
    const current = item === "new" ? undefined : item;
    return <>
      <Back close={close} />
      <Save label={current ? "Save changes" : "Save preference"} done={close}
        submit={fields => change("save-core", { id: current?.id, version: current?.updated_at, ...fields })}>
        <Textarea required name="text" aria-label="Core memory" defaultValue={current?.text} className="min-h-48" />
      </Save>
    </>;
  }
  return <>
    <Button className="h-11" onClick={() => setItem("new")}>New preference</Button>
    {notice}
    {data?.map(c => <Row key={c.id} open={() => setItem(c)} title={c.text} meta={[c.kind, c.scope, c.state].join(" · ")} />)}
  </>;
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
  if (id === "new") return <>
    <Back close={close} />
    <Save label="Save instructions" submit={fields => change("save-skill", fields)} done={close}>
      <select name="kind" aria-label="Kind" className="h-11 rounded-lg border bg-card px-2">
        <option value="skill">Skill</option><option value="persona">Persona</option>
      </select>
      <Input required name="name" aria-label="Name" placeholder="Name" />
      <Input required name="description" aria-label="Description" placeholder="Description" />
      <Textarea required name="text" aria-label="Instructions" placeholder="Instructions" className="min-h-48" />
    </Save>
  </>;
  if (id) return <Instructions id={id} close={close} />;
  return <>
    <Button className="h-11" onClick={() => setId("new")}>New skill or persona</Button>
    <p className={hint}>Changes sync to your paired devices. This phone keeps a local copy.</p>
    {notice}
    {data?.map(s => <Row key={s.id} meta={s.kind + " · " + s.state} title={s.name} detail={s.description} open={() => setId(s.id)} />)}
  </>;
}
