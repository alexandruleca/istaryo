import { useEffect, useEffectEvent } from "react";
import { toast } from "sonner";
import { copyText } from "@/components/agents/board/links";
import type { Page } from "./shell";

// Links in Ranyar (T-ej1qx). The page itself never navigates (ADR 0553), and a
// paired laptop's dashboard is at its own 127.0.0.1, which here is the phone.
// So a tap on a link is taken for the whole page, dialogs included: what the
// laptop's dashboard would show opens on Ranyar's own page, any other web
// address opens in Android's browser.

/** What a link opens in Ranyar: an item, at a Version for an Artifact, or a page. */
export type LinkTarget =
  | { kind: "artifact"; id: string; version?: string }
  | { kind: "task" | "note"; id: string }
  | { kind: "page"; page: Page };
type Followed = LinkTarget | { kind: "web" | "laptop" | "none"; url: string };

/** The port the desktop's dashboard answers on, as agents' links name it (imprint/artifacts/view.py). */
const DASHBOARD_PORT = "8420";
/** The desktop's pages that Ranyar has too, by their address; `/agents/` shows several. */
const PAGES: Record<string, Page> = {
  "": "Home", artifacts: "Artifacts", chat: "Ask", core: "Core memories", notes: "Notes", recordings: "Recordings",
  reminders: "Reminders", search: "Search", skills: "Skills and personas", sync: "Devices",
};
const AGENTS: Record<string, Page> = { "": "Agents", "#board": "Board", "#needs-you": "Needs you", "#tokens": "Tokens" };

const loopback = (host: string) => /^(localhost|.+\.localhost|127(\.\d+){3}|0\.0\.0\.0|\[::1\])$/.test(host);

/** Where a link's address leads from the page at `here`; undefined for one the page follows itself: a place in it, or
 * a file of the phone's own. */
export function linkTarget(href: string, here: string): Followed | undefined {
  let url: URL;
  const page = new URL(here);
  try { url = new URL(href, page); } catch { return { kind: "none", url: href }; }
  if (url.origin === page.origin && url.pathname === page.pathname && url.hash) return undefined;
  if (url.protocol === "blob:" || url.protocol === "data:") return undefined;
  if (url.protocol !== "http:" && url.protocol !== "https:") return { kind: "none", url: url.href };
  const own = url.origin === page.origin;
  if (own && /^\/(artifact|api)\//.test(url.pathname)) return undefined;
  if (!own && !loopback(url.hostname)) return { kind: "web", url: url.href };
  // An item is known by its id, whichever port the dashboard has; a page only on the dashboard's own.
  const [path, ...rest] = url.pathname.replace(/^\/|\/$/g, "").split("/");
  const given = (name: string, form: RegExp) => form.exec(url.searchParams.get(name) ?? "")?.[0];
  if (!rest.length) {
    const artifact = path === "artifacts" && given("id", /^A-[0-9a-z]{5}$/);
    if (artifact) return { kind: "artifact", id: artifact, version: given("v", /^v[0-9a-z]{1,16}$/) };
    const task = path === "agents" && given("task", /^T-[0-9a-z]{5}$/);
    if (task) return { kind: "task", id: task };
    const note = path === "notes" && given("note", /^[A-Za-z0-9-]{8,64}$/);
    if (note) return { kind: "note", id: note };
    const shown = own || url.port === DASHBOARD_PORT ? path === "agents" ? AGENTS[url.hash] ?? "Agents" : PAGES[path] : undefined;
    if (shown) return { kind: "page", page: shown };
  }
  return { kind: "laptop", url: url.href };
}

/** Open a web address in Android's browser; any other browser opens a tab. */
export function openOutside(url: string) {
  let answer: string | null = null;
  try { answer = window.prompt("open-link", url); } catch { /* A browser that shows no prompts. */ }
  if (answer === null) window.open(url, "_blank", "noopener,noreferrer");
  else if (answer) cannotOpen(answer, url);
}

/** Say why a link does not open here, and offer its address. */
function cannotOpen(why: string, url: string) {
  toast(why, { description: url, action: { label: "Copy", onClick: () => {
    copyText(url).then(() => toast.success("Link copied"), () => toast.error("Could not copy the link"));
  } } });
}

/** Follow every link of the page, its dialogs and its menus; `open` shows what Ranyar has a page for. */
export function useLinks(open: (target: LinkTarget) => void) {
  const follow = useEffectEvent((event: MouseEvent) => {
    const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
    if (!link || event.defaultPrevented || link.hasAttribute("download")) return;
    const target = linkTarget(link.getAttribute("href")!, window.location.href);
    if (!target) return;
    event.preventDefault();  // next/link reads it too, and does not route.
    if (!("url" in target)) open(target);
    else if (target.kind === "web") openOutside(target.url);
    else cannotOpen(target.kind === "laptop" ? "This opens on your laptop, not here" : "Ranyar cannot open this link", target.url);
  });
  useEffect(() => {
    const click = (event: MouseEvent) => follow(event);
    document.addEventListener("click", click, true);
    return () => document.removeEventListener("click", click, true);
  }, []);
}
