import { request } from "../local";

type Answer = { type?: string | null; image?: string | null; missing?: string };

/** How many thumbnails stay read: enough for the grid and the list pane to
 * share them, few enough that a long library does not keep every picture. */
const KEEP = 80;
const kept = new Map<string, Promise<string | null>>();

/** A Version's thumbnail from the phone (read/artifact-thumbnail) as a data
 * URL, or null when it has none here: none was made, or sync has not brought
 * its file yet. A picture read is kept, so the grid and the list pane read
 * it once; a missing or failed one is read again next time it shows. */
export function readThumbnail(id: string, version: string): Promise<string | null> {
  const key = `${id}@${version}`;
  const known = kept.get(key);
  if (known) return known;
  const reading = request("read/artifact-thumbnail", JSON.stringify({ id, version }))
    .then((answer: Answer) => answer.type && answer.image ? `data:${answer.type};base64,${answer.image}` : null);
  kept.set(key, reading);
  reading.then((src) => { if (!src) kept.delete(key); }, () => kept.delete(key));
  for (const oldest of kept.keys()) {
    if (kept.size <= KEEP) break;
    kept.delete(oldest);
  }
  return reading;
}
