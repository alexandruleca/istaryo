import { Fragment, type ReactNode } from "react";

/** Plain text with the web addresses in it as links, a sentence's closing mark left out; `rest` draws the text between them. */
export function LinkedText({ text, rest }: { text: string; rest?: (text: string) => ReactNode }): ReactNode {
  // Splitting on a captured pattern alternates text and addresses: addresses at odd places.
  const parts = text.split(/(https?:\/\/[^\s<>"']*[^\s<>"'.,;:!?)\]}])/);
  return parts.map((part, i) => i % 2
    ? <a key={i} href={part} target="_blank" rel="noopener noreferrer" className="break-all underline underline-offset-2 hover:text-primary">{part}</a>
    : <Fragment key={i}>{rest ? rest(part) : part}</Fragment>);
}
