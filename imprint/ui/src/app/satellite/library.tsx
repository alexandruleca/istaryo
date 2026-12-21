import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import type { CoreMemory, SkillItem } from "@/lib/api";
import { Back, change, hint, Save, useLocal } from "./local";
import { ItemCard, SatellitePage } from "./frame";
import { ArtifactLibrary, type OpenedFrom } from "./artifacts/library";
import { ArtifactViewer } from "./artifacts/viewer";

type Editor = { id: string; close: () => void };

const ARTIFACTS = "What your agents made for you to look at: pages, documents, diagrams and code, kept on this device and your paired devices. Previews show static files; scripts do not run.";
const CORE = "The preferences and guidelines Istaryo keeps about you, the same on every paired device.";
const SKILLS = "Skills and personas you keep once, the same on every paired device. This device keeps them without installing them into any client.";

/** The open Artifact (artifacts/viewer.tsx): it fills the box it is given,
 * its own Back, named `back` if not "All Artifacts", calls `close`. */
export function Viewer({ id, close, back }: Editor & { back?: string }) {
  return <ArtifactViewer key={id} id={id} close={close} back={back} />;
}

/** The phone's Artifacts: the library's cards, and the one open in Viewer, in
 * the page frame's editor layout so the library scrolls its own panes.
 * `open` opens one at once, from a notification, a search result or Home;
 * opened `from` another page, its Back returns there. */
export function Artifacts({ open, from }: { open?: string; from?: OpenedFrom }) {
  return <SatellitePage title="Artifacts" description={ARTIFACTS} width="full" layout="editor">
    <ArtifactLibrary initial={open} from={from} viewer={(id, close, back) => <Viewer id={id} close={close} back={back} />} />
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
