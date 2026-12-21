"use client";

// Throwaway prototypes for T-crd1q, Ranyar's Artifacts page:
// /proto/artifacts/?layout=a|b|c&screen=library|deck|canvas|page|versions|comments
// Prototype only, never for landing: Tasks T-kmp10 and T-x3qvx build the chosen mix in satellite/.
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { LayoutA } from "./layout-a";
import { LayoutB } from "./layout-b";
import { LayoutC } from "./layout-c";

export type Screen = "library" | "deck" | "canvas" | "page" | "versions" | "comments";

function Proto() {
  const params = useSearchParams();
  const layout = params.get("layout") ?? "a";
  const screen = (params.get("screen") ?? "library") as Screen;
  const Layout = layout === "b" ? LayoutB : layout === "c" ? LayoutC : LayoutA;
  return <div className="h-full w-full overflow-hidden"><Layout screen={screen} /></div>;
}

export default function ProtoArtifactsPage() {
  return <Suspense fallback={null}><Proto /></Suspense>;
}
