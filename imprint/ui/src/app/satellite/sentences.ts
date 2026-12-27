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

/** Reads an answer aloud while it is still being written: whole sentences as they come, the rest at its end. */
export function aloud(say: (text: string, last: boolean) => void) {
  let text = "", read = 0;
  return {
    more(part: string) {
      text += part;
      const whole = wholeSentences(text, read);
      if (whole > read) say(spoken(text.slice(read, whole)), false);
      read = whole;
    },
    /** `trouble` is why it stopped too early. */
    end(trouble = "") { say([spoken(text.slice(read)), trouble].filter(Boolean).join(" "), true); },
  };
}

/** What text-to-speech should read: the words, without Markdown marks. */
export function spoken(text: string) {
  return text.replace(/```[\s\S]*?```/g, " ").replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_`#>|~]+/g, "").replace(/\s+/g, " ").trim();
}
