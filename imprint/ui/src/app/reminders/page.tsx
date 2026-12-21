"use client";

import { Suspense, useSyncExternalStore } from "react";
import { useSearchParams } from "next/navigation";
import { Reminders } from "@/components/reminders";

/** The entry a desktop notification opened is in the address (`?entry=`). */
function Highlighted() {
  return <Reminders highlight={useSearchParams().get("entry")} />;
}

export default function RemindersPage() {
  const mounted = useSyncExternalStore(() => () => {}, () => true, () => false);
  return mounted ? <Suspense fallback={null}><Highlighted /></Suspense> : null;
}
