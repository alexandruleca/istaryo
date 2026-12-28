import { useCallback, useEffect, useState } from "react";

/** What the Android host answers for one of its settings: each takes an action, "" to only read. Null in any other browser. */
export function askHost<S>(setting: string, action = ""): S | null {
  try {
    const reply = window.prompt(setting, action);
    return reply ? JSON.parse(reply) : null;
  } catch {
    return null;
  }
}

/** One of the host's settings, and how to change it: `act` answers with the new state too. `first` is asked when the
 * page shows it and `again` every `wait` ms after, unless that is 0. Use it only below what the phone's own status
 * rendered, never while the page is exported. */
export function useHost<S, A extends string>(setting: string, { first = "", again = "", wait = () => 0 }: {
  first?: string; again?: string; wait?: (state: S) => number;
} = {}) {
  const [state, setState] = useState(() => askHost<S>(setting, first));
  const act = useCallback((action: A) => {
    const now = askHost<S>(setting, action);
    setState(now);
    return now;
  }, [setting]);
  const every = state ? wait(state) : 0;
  useEffect(() => {
    if (!every) return;
    const timer = setInterval(() => setState(askHost<S>(setting, again)), every);
    return () => clearInterval(timer);
  }, [setting, again, every]);
  const read = useCallback(() => setState(askHost<S>(setting, again)), [setting, again]);
  return { state, act, read };
}
