"use client";

// Throwaway prototypes for T-f64vm: /proto/?layout=a|b|c&screen=home|chat|agent|notes[&drawer=1][&theme=dark]
import { Suspense, useEffect } from "react";
import { useSearchParams } from "next/navigation";
import { LayoutA } from "./layout-a";
import { LayoutB } from "./layout-b";
import { LayoutC } from "./layout-c";

export type Screen = "home" | "chat" | "agent" | "notes";

const STREAM_CSS = `[data-streaming] article:last-child .leading-relaxed > p:last-child::after,
[data-streaming] article:last-child .leading-relaxed > :last-child > li:last-child::after {
  content: ""; display: inline-block; width: .7em; height: .7em; margin-left: .3em; border-radius: 9999px;
  background: currentColor; vertical-align: -0.05em; }`;

function Proto() {
  const params = useSearchParams();
  const layout = params.get("layout") ?? "a";
  const screen = (params.get("screen") ?? "home") as Screen;
  const drawer = params.get("drawer") === "1";
  useEffect(() => {
    const dark = params.get("theme") === "dark";
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
  }, [params]);
  const Layout = layout === "b" ? LayoutB : layout === "c" ? LayoutC : LayoutA;
  return <div className="h-full w-full"><style>{STREAM_CSS}</style><Layout screen={screen} drawer={drawer} /></div>;
}

export default function ProtoPage() {
  return <Suspense fallback={null}><Proto /></Suspense>;
}
