import { AudioLines, Bot } from "lucide-react";

/** Echo took the note, by voice or in Chat. It stays, whatever the person changes in it. */
function EchoMark({ short = false }: { short?: boolean }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5">
      <AudioLines className="size-3.5 shrink-0" aria-hidden />
      <span>{short ? <><span className="sr-only">Taken by </span>Echo</> : "Taken by Echo"}</span>
    </span>
  );
}

/** An agent wrote the note over MCP. It stays, as Echo's mark does. */
function AgentMark({ agent, short = false }: { agent: string; short?: boolean }) {
  return (
    <span className="inline-flex min-w-0 shrink-0 items-center gap-1.5">
      <Bot className="size-3.5 shrink-0" aria-hidden />
      <span className="min-w-0 wrap-anywhere">{short ? <><span className="sr-only">Written by an </span>Agent</> : `Written by ${agent}`}</span>
    </span>
  );
}

/** Who wrote a note that the person did not. */
export type Maker = { made_by: "person" | "echo" | "agent"; agent?: string };
export const byAnother = (maker: Maker | null | undefined) => maker?.made_by === "echo" || maker?.made_by === "agent";

export function MakerMark({ maker, short }: { maker: Maker | null | undefined; short?: boolean }) {
  if (maker?.made_by === "echo") return <EchoMark short={short} />;
  return maker?.made_by === "agent" ? <AgentMark agent={maker.agent || "an agent"} short={short} /> : null;
}
