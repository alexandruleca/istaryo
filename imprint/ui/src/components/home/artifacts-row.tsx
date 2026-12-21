"use client";

import Link from "next/link";
import { ArtifactCardLink, type ThumbSource } from "@/components/artifacts/artifact-card";
import { useNow } from "@/components/timestamp";
import { useApi } from "@/lib/data-source";
import { useCached } from "@/lib/use-cached";
import { cn } from "@/lib/utils";

/** The desktop's grid: one column, two from 640 px of window, four from 1280 px. */
const COLUMNS = "sm:grid-cols-2 xl:grid-cols-4";

/** Home's row of the four newest Artifacts; nothing while there are none.
 *
 * Ranyar, which has no /artifacts/ page, passes `onOpen` and `onAll` (each
 * card and All are then buttons), `thumbs` to read thumbnails from the phone,
 * and `columns` to size the grid by the column it stands in rather than by
 * the window. */
export function ArtifactsRow({ onOpen, onAll, thumbs, columns = COLUMNS }: {
  onOpen?: (id: string) => void; onAll?: () => void; thumbs?: ThumbSource; columns?: string;
}) {
  const api = useApi();
  const list = useCached("artifacts:home", () => api.getArtifacts(), { revalidateOnDataChange: true, workspaceOf: (d) => d.workspace || null });
  const now = useNow();
  const cards = Array.isArray(list.data?.artifacts) ? list.data.artifacts : [];
  if (!cards.length) return null;
  const newest = [...cards].sort((a, b) => b.updated_at - a.updated_at).slice(0, 4);
  const all = `All ${list.data?.total ?? cards.length}`;
  const allLook = "text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline";
  return (
    <section aria-labelledby="home-artifacts-heading" className="space-y-3" data-tour="home-artifacts">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="home-artifacts-heading" className="text-sm font-medium text-muted-foreground">Newest Artifacts</h2>
        {onAll ? <button type="button" onClick={onAll} className={allLook}>{all}</button>
          : <Link href="/artifacts/" className={allLook}>{all}</Link>}
      </div>
      <ul className={cn("grid grid-cols-1 gap-4", columns)}>
        {newest.map((card) => (
          <li key={card.id} className="flex">
            <ArtifactCardLink card={card} now={now} workspace={list.data?.workspace} className="w-full" onOpen={onOpen} thumbs={thumbs} />
          </li>
        ))}
      </ul>
    </section>
  );
}
