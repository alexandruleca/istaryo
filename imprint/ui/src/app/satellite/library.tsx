import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import type { CoreMemories, CoreMemory, Skills } from "@/lib/api";
import type { Api, LocalApi } from "@/lib/data-source";
import { CoreMemoriesView, type RemoteCore } from "@/components/core/core-memories";
import { EVERYWHERE } from "@/components/core/core-row";
import { SkillsView, type RemoteSkills } from "@/components/skills/skills-view";
import { Back, change, hint, PhoneSource, readView, Save, useLocal } from "./local";
import { ItemCard, SatellitePage } from "./frame";
import { useWidth } from "./shell";
import { ArtifactLibrary, type OpenedFrom } from "./artifacts/library";
import { ArtifactViewer } from "./artifacts/viewer";

type Editor = { id: string; close: () => void };
/** One skill or persona as read/skill answers it, the desktop's getSkill shape. */
type SkillDetail = Awaited<ReturnType<Api["getSkill"]>>;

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

const TEXT_ONLY = "This device changes only a core memory's text; your laptop changes the rest.";

/** The desktop Core memories page's readers and writers, answered by the
 * phone's read/core and change/save-core in the desktop functions' shapes
 * (ADR 0556). The phone writes a guideline's text, a preference for every
 * project, and edits a core memory's text at the version the page showed, as
 * it did before; every other change is the laptop's. */
const CORE_API: LocalApi = {
  getCoreMemories: () => readView<CoreMemories>("core"),
  addCoreMemory: async (text, kind, scope, covers) => {
    if (kind !== "preference" || scope !== EVERYWHERE || covers?.length) throw Error(TEXT_ONLY);
    return change("save-core", { text });
  },
  changeCoreMemory: async (id, { text, updated_at, ...rest }) => {
    if (text === undefined || updated_at === undefined || Object.keys(rest).length) throw Error(TEXT_ONLY);
    return change("save-core", { id, text, version: updated_at });
  },
};

/** The desktop page in the page frame, its Write a guideline among the header's actions. */
const CORE_FRAME: RemoteCore = {
  frame: (actions, body) => <SatellitePage title="Core memories" description={CORE} width="full" actions={actions}>{body}</SatellitePage>,
};

/** A phone's Core memories: today's list, each opening in its editor on a tap. */
function CoreList() {
  const { data, notice, reload } = useLocal<CoreMemories>("core", {}, "sync");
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
      {data?.memories.map(c => <ItemCard key={c.id} open={() => setItem(c)} title={c.text} meta={[c.kind, c.scope, c.state].join(" · ")} />)}
    </>}
  </SatellitePage>;
}

/** Core memories: from 768 px the desktop's page on the phone's synced core
 * memories (ADR 0556), on a phone today's list (ADR 0559). */
export function Core() {
  return useWidth(768) === true
    ? <PhoneSource api={CORE_API}><CoreMemoriesView remote={CORE_FRAME} /></PhoneSource>
    : <CoreList />;
}

const INSTRUCTIONS_ONLY = "This device writes a skill or persona and edits its instructions; your laptop changes the rest.";

/** The desktop Skills page's readers and writers, answered by the phone's
 * read/skills, read/skill and change/save-skill in the desktop functions'
 * shapes (ADR 0556). The phone writes a new skill or persona and edits an
 * item's instructions at the version the page showed, as it did before; its
 * other files, a state, an earlier version, a fork and a reset are the
 * laptop's, and so is every client's folder. */
const SKILLS_API: LocalApi = {
  getSkills: () => readView<Skills>("skills"),
  getSkill: id => readView<SkillDetail>("skill", { id }),
  addSkill: ({ kind, name, description, instructions }) => change("save-skill", { kind, name, description, text: instructions }),
  changeSkill: async (id, { files, hash, ...rest }) => {
    if (!files || hash === undefined || Object.keys(rest).length) throw Error(INSTRUCTIONS_ONLY);
    return change("save-skill", { id, hash, files });
  },
};

/** The desktop page in the page frame, its New persona and New skill among the header's actions. */
const skillsFrame: RemoteSkills["frame"] = (actions, body, count) =>
  <SatellitePage title="Skills and personas" count={count} description={SKILLS} width="full" layout="split" actions={actions}>
    {body}
  </SatellitePage>;

/** A phone's open skill or persona: its instructions to edit, unless built in, and its other files. */
function Instructions({ id, close }: Editor) {
  const { data, notice } = useLocal<SkillDetail>("skill", { id });
  const main = data?.kind === "skill" ? "SKILL.md" : "PERSONA.md";
  return <>
    <Back close={close} />
    {notice}
    {data && <>
      <h2 className="font-semibold">{data.name}</h2>
      {data.origin === "builtin" ? <pre className="whitespace-pre-wrap">{data.files[main]}</pre>
        : <Save label="Save changes" done={close}
          submit={fields => change("save-skill", { id, hash: data.hash, files: { ...data.files, [main]: fields.text } })}>
          <Textarea required name="text" defaultValue={data.files[main]} aria-label="Instructions" className="min-h-64" />
        </Save>}
      {Object.entries(data.files).filter(([path]) => path !== main).map(([path, text]) =>
        <details key={path}><summary>{path}</summary><pre className="whitespace-pre-wrap">{text}</pre></details>)}
    </>}
  </>;
}

/** A phone's Skills and personas: today's list, each opening as a page with Back. */
function SkillList() {
  const { data, notice, reload } = useLocal<Skills>("skills", {}, "sync");
  const [id, setId] = useState("");
  const close = () => { setId(""); reload(); };
  return <SatellitePage title="Skills and personas" count={data?.items.length} description={SKILLS} width="full"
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
      {data?.items.map(s => <ItemCard key={s.id} meta={s.kind + " · " + s.state} title={s.name} detail={s.description} open={() => setId(s.id)} />)}
    </>}
  </SatellitePage>;
}

/** Skills and personas: from 768 px the desktop's page on the phone's synced
 * skills and personas (ADR 0556), the list beside the open one from 1024 px
 * and an item as a page with Back below; on a phone today's list (ADR 0559). */
export function Skills() {
  const tablet = useWidth(768), wide = useWidth(1024);
  return tablet === true
    ? <PhoneSource api={SKILLS_API}><SkillsView remote={{ frame: skillsFrame, beside: wide === true }} /></PhoneSource>
    : <SkillList />;
}
