"use client";

// What a new hosted session on another device needs: the workspace, where it works, the client, its mode and the first
// message, all from what that device offers (imprint/remote_start.py). The phone's sheet (ADR 0542) and Live's
// New session (ADR 0698) both ask with it; each brings its own way to ask that device and to start there.
import { useEffect, useId, useState } from "react";
import { Input } from "@/components/ui/input";
import { SearchSelect } from "@/components/ui/search-select";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { StartOptions, StartRequest } from "@/lib/api";
import { cn } from "@/lib/utils";

/** The form as a phone's sheet has it, sized for a thumb, and as the dashboard's dialogs do, each in its page's words. */
const LOOKS = {
  touch: { label: "text-xs font-medium text-muted-foreground", hint: "text-xs leading-relaxed text-muted-foreground",
    picker: "bg-card data-[size=default]:h-11", input: "h-11", segments: "rounded-xl p-1", segment: "min-h-11 rounded-lg", text: "min-h-28",
    client: "Client", find: "Find a client", none: "No client Istaryo hosts is installed there.", message: "First prompt" },
  page: { label: "text-sm leading-none font-medium", hint: "text-xs text-muted-foreground",
    picker: "", input: "", segments: "rounded-lg p-0.5", segment: "min-h-7 rounded-md", text: "",
    client: "Agent", find: "Find an agent", none: "No agent that Istaryo can start is installed there.", message: "First message" },
} as const;
type Look = keyof typeof LOOKS;

type Form = {
  workspace: string; where: "project" | "idea"; project: string; idea: string; client: string; mode: string; text: string;
};
const EMPTY: Form = { workspace: "", where: "project", project: "", idea: "", client: "", mode: "", text: "" };

/** The projects that can run in the form's workspace. */
const projectsIn = (options: StartOptions | undefined, form: Form) =>
  (options?.projects ?? []).filter(p => p.workspace === form.workspace);

/** The clients installed where the session would run: a project's place, or where ideas go. */
function clientsAt(options: StartOptions | undefined, form: Form) {
  if (!options) return [];
  const project = form.where === "project" ? options.projects.find(p => p.workspace === form.workspace && p.project === form.project) : null;
  const place = project ? project.place : options.ideas?.place ?? "";
  return (options.clients?.[place] ?? []).filter(client => client.available);
}

/** Keep the workspace, project, client and mode among what the device offers now. */
function fitted(form: Form, options: StartOptions | undefined): Form {
  if (!options) return form;
  const next = { ...form };
  if (!options.workspaces.includes(next.workspace)) next.workspace = options.workspaces[0] ?? "";
  const runnable = projectsIn(options, next).filter(p => p.available);
  if (next.where === "project" && !runnable.some(p => p.project === next.project)) next.project = runnable[0]?.project ?? "";
  const offered = clientsAt(options, next);
  if (!offered.some(c => c.client === next.client)) next.client = offered[0]?.client ?? "";
  const modes = offered.find(c => c.client === next.client)?.modes ?? [];
  if (!modes.includes(next.mode)) next.mode = "";
  return next;
}

/** The request in the shape the device checks: a project or an idea, and the
 * first message, which for an idea is the idea itself when left empty. */
function startRequest(form: Form): StartRequest {
  const idea = form.where === "idea" ? form.idea.trim() : "";
  return { workspace: form.workspace, project: form.where === "project" ? form.project : "", idea, client: form.client,
    model: "", mode: form.mode, text: form.text.trim() ? form.text : idea };
}

/** Why the form cannot start yet, or "". */
function blocked(form: Form, options: StartOptions | undefined, look: Look) {
  if (!options) return "";
  if (options.running >= options.max) {
    return `${options.running} hosted session${options.running === 1 ? " runs" : "s run"} there already, the most it allows: stop one first.`;
  }
  if (form.where === "project" && !form.project) return "Choose a project, or start a new idea.";
  if (form.where === "idea" && options.ideas?.reason) return options.ideas.reason;
  if (form.where === "idea" && !form.idea.trim()) return "Write the idea.";
  if (!form.client) return LOOKS[look].none;
  if (!startRequest(form).text.trim()) return `Write the ${LOOKS[look].message.toLowerCase()}.`;
  return "";
}

/** What a device offers (`device`, its fingerprint), asked each time `ready` turns on, and what the person chose of it.
 * What it offered stays while it cannot be asked. `answers`: its workspaces where it lets this device answer its agents.
 * `ask` stays the same function between renders. */
export function useStartForm({ device, ready, name, answers, ask, look }: {
  device: string; ready: boolean; name: string; answers: string[]; ask: (fingerprint: string) => Promise<StartOptions>; look: Look;
}) {
  const [asked, setAsked] = useState<{ device: string; options?: StartOptions; error?: string }>();
  const [form, setForm] = useState<Form>(EMPTY);
  const [tries, setTries] = useState(0);
  // Where that device lets this one answer its agents, which a started session needs to be driven from here.
  const answering = answers.join("\n");
  useEffect(() => {
    if (!ready || !device) return;
    let alive = true;
    ask(device).then(answer => {
      if (!alive) return;
      if (!Array.isArray(answer.workspaces) || !Array.isArray(answer.projects)) {
        return setAsked({ device, error: "That device did not say what it can start." });
      }
      setAsked({ device, options: answer });
      setForm(f => {
        // First a workspace where this device may answer what it starts; a new idea when no project can run there.
        const workspace = answer.workspaces.includes(f.workspace) ? f.workspace
          : answer.workspaces.find(w => answering.split("\n").includes(w)) ?? answer.workspaces[0] ?? "";
        const runnable = answer.projects.some(p => p.workspace === workspace && p.available);
        return fitted({ ...f, workspace, where: runnable ? f.where : "idea" }, answer);
      });
    }, (e: unknown) => { if (alive) setAsked({ device, error: e instanceof Error ? e.message : String(e) }); });
    return () => {
      alive = false;
      setAsked(last => last?.error ? undefined : last);  // asked again, it says so rather than why it failed before
    };
  }, [device, ready, ask, answering, tries]);

  const current = asked?.device === device ? asked : undefined;
  const options = current?.options;
  return {
    form, options, look,
    /** What went wrong as that device was asked, and asking it again. */
    error: current?.error, retry: () => setTries(n => n + 1),
    set: (changes: Partial<Form>) => setForm(f => fitted({ ...f, ...changes }, options)),
    request: () => startRequest(form),
    /** Why it cannot start yet, or "". */
    note: ready && !current ? `Asking ${name} what it can start…` : current?.error || blocked(form, options, look),
    /** The start grant does not let this device answer there: the form says which switch does (ADR 0531). A device that
     * cannot be asked now says nothing of it. */
    answered: !ready || !options || !form.workspace || answers.includes(form.workspace),
  };
}

/** The form's fields, for the device `name`, once it said what it offers. */
export function StartFields({ start, name }: { start: ReturnType<typeof useStartForm>; name: string }) {
  const ids = useId();
  const { form, options, look, set } = start;
  if (!options) return null;
  const style = LOOKS[look];
  const field = "grid min-w-0 gap-1.5";
  const picker = cn("w-full min-w-0", style.picker);
  const projects = projectsIn(options, form);
  const offered = clientsAt(options, form);
  const modes = offered.find(c => c.client === form.client)?.modes ?? [];
  const named = (mode: string) => mode[0].toUpperCase() + mode.slice(1);
  return <>
    {options.workspaces.length > 1 && <div className={field}>
      <label htmlFor={ids + "workspace"} className={style.label}>Workspace</label>
      <SearchSelect id={ids + "workspace"} className={picker} searchPlaceholder="Find a workspace"
        items={options.workspaces.map(w => ({ value: w, label: w }))} value={form.workspace} onValueChange={workspace => set({ workspace })} />
    </div>}
    <fieldset className={field}>
      <legend className={cn(style.label, "mb-1.5")}>Where it works</legend>
      <div className={cn("grid grid-cols-2 gap-1 bg-muted", style.segments)}>
        {(["project", "idea"] as const).map(where => <label key={where} className={cn(
          "flex cursor-pointer items-center justify-center px-2 text-sm has-focus-visible:ring-2 has-focus-visible:ring-ring", style.segment,
          form.where === where ? "bg-card font-medium shadow-sm" : "text-muted-foreground")}>
          <input type="radio" name={ids + "where"} value={where} checked={form.where === where} className="sr-only"
            onChange={() => set({ where })} />
          {where === "project" ? "A project" : "A new idea"}
        </label>)}
      </div>
    </fieldset>
    {form.where === "project" ? <div className={field}>
      <label htmlFor={ids + "project"} className={style.label}>Project</label>
      {projects.length ? <SearchSelect id={ids + "project"} className={picker} searchPlaceholder="Find a project" placeholder="Choose a project"
        items={projects.map(p => ({ value: p.project, label: p.project, detail: p.available ? undefined : p.reason ?? undefined, disabled: !p.available }))}
        value={form.project || null} onValueChange={project => set({ project })} />
        : <p id={ids + "project"} className={style.hint}>{name} knows no project folder in this workspace: start a new idea.</p>}
    </div> : <div className={field}>
      <label htmlFor={ids + "idea"} className={style.label}>The idea</label>
      <Input id={ids + "idea"} className={style.input} maxLength={2000} value={form.idea} placeholder="A plant-watering reminder app"
        aria-describedby={ids + "idea-hint"} onChange={e => set({ idea: e.target.value })} />
      <p id={ids + "idea-hint"} className={style.hint}>{options.ideas?.reason || `A new folder in ${options.ideas?.dir || "its ideas folder"}`
        + `${options.ideas?.place ? ` (in ${options.ideas.place})` : ""}, named by today’s date and the idea, made a git repository.`}</p>
    </div>}
    <div className={cn("grid min-w-0 gap-4", look === "touch" ? "sm:grid-cols-2" : "sm:grid-cols-[minmax(0,1fr)_auto]")}>
      <div className={field}>
        <label htmlFor={ids + "client"} className={style.label}>{style.client}</label>
        {offered.length ? <SearchSelect id={ids + "client"} className={picker} searchPlaceholder={style.find}
          items={offered.map(c => ({ value: c.client, label: c.label }))} value={form.client} onValueChange={client => set({ client })} />
          : <p id={ids + "client"} className={style.hint}>{style.none}</p>}
      </div>
      {!!modes.length && (look === "touch" ? <div className={field}>
        <label htmlFor={ids + "mode"} className={style.label}>Mode</label>
        <select id={ids + "mode"} className="h-11 w-full min-w-0 rounded-lg border bg-card px-2 text-sm" value={form.mode}
          onChange={e => set({ mode: e.target.value })}>
          <option value="">Its default</option>
          {modes.map(m => <option key={m} value={m}>{named(m)}</option>)}
        </select>
      </div> : <div className={field}>
        <span id={ids + "mode"} className={style.label}>Mode</span>
        {/* Without a mode a device starts the session as an agent (imprint/hosted/clients.py). */}
        <ToggleGroup aria-labelledby={ids + "mode"} spacing={0} variant="outline" value={[form.mode || "agent"]}
          onValueChange={(v: string[]) => v[0] && set({ mode: v[0] })}>
          {modes.map(m => <ToggleGroupItem key={m} value={m}>{named(m)}</ToggleGroupItem>)}
        </ToggleGroup>
      </div>)}
    </div>
    <div className={field}>
      <label htmlFor={ids + "text"} className={style.label}>{style.message}</label>
      <Textarea id={ids + "text"} rows={4} maxLength={20000} value={form.text} className={style.text}
        placeholder={form.where === "idea" ? "What to do first. Empty sends the idea itself." : "What to do first"}
        onChange={e => set({ text: e.target.value })} />
    </div>
    <p className={style.hint}>{options.running} of {options.max} hosted sessions run on {name}. It starts with remote control on.</p>
    {!start.answered && <p className={style.hint} data-testid="start-answers">
      It opens here, but {name} doesn&apos;t let this device answer its agents in {form.workspace}: to write to it, answer it
      or stop it, turn on Let this device answer my agents on {name}.
    </p>}
  </>;
}
