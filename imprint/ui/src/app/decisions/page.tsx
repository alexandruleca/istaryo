"use client";

import { Suspense, useSyncExternalStore } from "react";
import { useSearchParams } from "next/navigation";
import { Lock } from "lucide-react";
import { DecisionsView } from "@/components/decisions/decisions-view";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { canActForPerson, PERSON_ACTING_CLOSED } from "@/lib/api";

/** A desktop service restart can replace the secret, but the page's access stays the same. */
const never = () => () => {};

/** The reason asked for is written, or no longer wanted: the address names it no more. */
function clearAddress() {
  const url = new URL(window.location.href);
  url.searchParams.delete("why");
  window.history.replaceState(null, "", url);
}

function Decisions() {
  const explain = useSearchParams().get("why");
  const allowed = useSyncExternalStore(never, canActForPerson, () => true);
  if (!allowed) {
    return (
      <Empty className="h-full">
        <EmptyHeader>
          <EmptyMedia variant="icon"><Lock /></EmptyMedia>
          <EmptyTitle><h1>Your decisions open in your own dashboard</h1></EmptyTitle>
          <EmptyDescription>They keep your exact words, so Istaryo shows them only to you. {PERSON_ACTING_CLOSED}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }
  return <DecisionsView explain={explain} onExplained={clearAddress} />;
}

export default function DecisionsPage() {
  // The static page has no address to read: the browser fills it in.
  return <Suspense fallback={null}><Decisions /></Suspense>;
}
