import { useMemo, useState } from "react";
import { Globe } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LinksDialog, ShareDialog, standing, type OnPhone } from "@/components/artifacts/share";
import type { ArtifactDetail, ArtifactShared, ArtifactShareHost, ArtifactVersion } from "@/lib/api";
import type { LocalApi } from "@/lib/data-source";
import { nativeAction } from "../agents";
import { share } from "../link-menu";
import { change, PhoneSource, readView } from "../local";
import type { Opened } from "./details";

// An Artifact's Public links in Ranyar (ADR 0711): the dashboard's own Share
// and Public links dialogs over the phone's data. A laptop makes a link, and
// only Android asks it to, once the PIN counts; listing, copying, sharing and
// revoking links work from what this device has synced.

/** The dialogs' data for one Version. It keeps the laptop that said it can make the link, which then makes it. */
function shareSource(id: string, version: string): LocalApi {
  let laptop: Pick<ArtifactShareHost, "fingerprint" | "pair"> = {};
  return {
    getShareHost: async (_workspace, fresh) => {
      const host = await readView<ArtifactShareHost>("artifact-share", { id, version, fresh });
      laptop = host;
      return host;
    },
    shareArtifactVersion: (artifact, shared, hours) =>
      nativeAction(laptop.fingerprint ?? "", "artifact-share", { pair: laptop.pair, artifact, version: shared, hours }),
    revokeArtifactLink: (artifact, link) => change("artifact-unshare", { id: artifact, link }),
  };
}

/** Share in the viewer's header, with how many links are live: it opens their list, or a new link to the Version shown
 * when there is none. */
export function Sharing({ opened, shown, now, reload }: { opened: Opened; shown: ArtifactVersion; now: Date; reload: () => void }) {
  // The Version a new link is for: a sync may bring a later one to the viewer while the laptop or the PIN's screen is awaited.
  const [sharing, setSharing] = useState<ArtifactVersion>();
  const [listed, setListed] = useState(false);
  // The link made last: its record comes with the next exchange, and until then the list says so.
  const [made, setMade] = useState<{ link: string; number: number; device: string }>();
  const version = sharing ?? shown;
  const api = useMemo(() => shareSource(opened.id, version.id), [opened.id, version.id]);
  const phone = useMemo<OnPhone>(() => ({
    address: async ({ link }) => (await readView<{ url: string }>("artifact-link", { id: opened.id, link })).url, share,
  }), [opened.id]);
  const artifact = { ...opened, workspace: "", links: opened.links ?? [] } satisfies ArtifactDetail;
  const live = artifact.links.filter((link) => standing(link, now) === "live").length;
  const create = () => { setListed(false); setSharing(shown); };
  const list = () => { setSharing(undefined); setListed(true); };
  const awaited = made && !artifact.links.some(({ link }) => link === made.link)
    ? `The link to v${made.number} you just made shows here once this device has synced with ${made.device}.` : undefined;
  return (
    <PhoneSource api={api}>
      <Button variant="ghost" className="h-11 rounded-full px-3 max-md:min-w-11 max-md:px-0" aria-label={live ? `Share, ${live} live` : "Share"}
        disabled={shown.pruned && !artifact.links.length} onClick={live || awaited || shown.pruned ? list : create}>
        <Globe className="size-5" /><span className="max-md:hidden">Share</span>
        {!!live && <span className="text-xs font-semibold tabular-nums text-emerald-700 dark:text-emerald-400">{live}</span>}
      </Button>
      {sharing && (
        <ShareDialog artifact={artifact} version={sharing} now={now} phone={phone} onShowLinks={list} onClose={() => setSharing(undefined)}
          onAnswer={({ created, device }: ArtifactShared) => { setMade({ ...created, device: device ?? "your laptop" }); reload(); }} />
      )}
      {listed && (
        <LinksDialog artifact={artifact} now={now} phone={phone} note={awaited} onAnswer={reload} onClose={() => setListed(false)}
          onCreate={shown.pruned ? undefined : { label: `New link to v${shown.number}`, open: create }} />
      )}
    </PhoneSource>
  );
}
