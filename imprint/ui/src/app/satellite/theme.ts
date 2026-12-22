"use client";

import { useEffect, useLayoutEffect, useState } from "react";
import { applyTheme, type ThemeChoice } from "@/lib/theme";

const SYSTEM_DARK = "(prefers-color-scheme: dark)";

/** Ranyar's theme: the phone's ui.satellite_theme setting, put on <html> as the
 * desktop's choice is (lib/theme.ts). The layout's script cannot do it here: the
 * WebView keeps no browser storage, so it finds no choice (ADR 0573). Once the
 * app has marked its own page (data-ranyar-bars), each theme shown is told to
 * it with a `theme` prompt, so Android's bars match; an ordinary browser, which
 * has no mark, is asked nothing. */
export function usePhoneTheme(choice: ThemeChoice) {
  const [systemDark, setSystemDark] = useState(() => typeof matchMedia === "function" && matchMedia(SYSTEM_DARK).matches);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const media = matchMedia(SYSTEM_DARK);
    const changed = () => setSystemDark(media.matches);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, []);
  // Before the paint, so a dark choice never shows light first.
  useLayoutEffect(() => applyTheme(choice), [choice, systemDark]);
  useEffect(() => {
    const tell = () => {
      const root = document.documentElement;
      if (root.dataset.ranyarBars === undefined) return;
      try { window.prompt("theme", root.classList.contains("dark") ? "dark" : "light"); } catch { /* the bars keep their colours */ }
    };
    tell();
    // The app marks its page once it has loaded, which may be after the first theme applied.
    window.addEventListener("ranyar-bars", tell);
    return () => window.removeEventListener("ranyar-bars", tell);
  }, [choice, systemDark]);
}
