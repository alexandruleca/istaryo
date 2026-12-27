/** Where the last whole sentence of `text` after `from` ends, or `from`: an answer is read while it is still being
 * written. A code block, a link and the number of a list's line are not cut. */
export function wholeSentences(text: string, from: number) {
  let end = from;
  for (const match of text.slice(from).matchAll(/(?<!(?:^|\s)\d{1,2})[.!?…:;]["'”’)\]*_]*\s+|\n+/g)) {
    const cut = from + match.index + match[0].length;
    const before = text.slice(0, cut);
    if ((before.match(/```/g)?.length ?? 0) % 2 || /\[[^\]]*$|\]\([^)]*$/.test(before)) continue;
    end = cut;
  }
  return end;
}
