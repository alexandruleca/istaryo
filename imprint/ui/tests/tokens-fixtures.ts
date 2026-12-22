/** /api/agents/tokens (T-xdpj8) and the `tokens` of a paired device's live report, as the specs of the Tokens tab,
 * Home's card and Ranyar's Tokens page mock them. */

type Counts = { new_input: number; cached_input: number; output: number };
type Days = Record<string, Record<string, Counts>>;
export type TokenUse = { days: Days; models: Record<string, Counts>; rate: { output_per_s: number; agents: number; series: [number, number][] } };
export type TokenDevice = TokenUse & { fingerprint: string | null; name: string; here: boolean; online: boolean; report_at: number | null; unreported?: boolean };

export const NOW = Math.floor(Date.now() / 1000);

/** The 30 local dates up to today, oldest first, as the server and the phone name them. */
export function localDates(count = 30): string[] {
  const today = new Date(NOW * 1000);
  return Array.from({ length: count }, (_, i) => {
    const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - (count - 1 - i));
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
  });
}

const ZERO: Counts = { new_input: 0, cached_input: 0, output: 0 };
const add = (a: Counts, b: Counts): Counts => ({
  new_input: a.new_input + b.new_input, cached_input: a.cached_input + b.cached_input, output: a.output + b.output,
});

/** A device's use: `perDay(dayIndex)` gives each client's counts on the day that many days before today (0 = today). */
export function tokenUse(perDay: (ago: number) => { [client: string]: Counts | undefined }, models: Record<string, Counts> = {},
  rate: Partial<TokenUse['rate']> = {}): TokenUse {
  const dates = localDates();
  const days: Days = {};
  dates.forEach((date, i) => {
    const clients = Object.fromEntries(Object.entries(perDay(dates.length - 1 - i))
      .filter((entry): entry is [string, Counts] => !!entry[1] && entry[1].new_input + entry[1].cached_input + entry[1].output > 0));
    if (Object.keys(clients).length) days[date] = clients;
  });
  return { days, models, rate: { output_per_s: 0, agents: 0, series: [], ...rate } };
}

/** One point a minute for the last `values.length` minutes, ending now. */
export function series(values: number[]): [number, number][] {
  return values.map((value, i) => [NOW - (values.length - 1 - i) * 60, value]);
}

export function device(name: string, over: Partial<TokenDevice> & TokenUse): TokenDevice {
  return { fingerprint: name.toLowerCase(), name, here: false, online: true, report_at: NOW - 5, ...over };
}

/** The answer for `devices`: totals over every device's last day and 7 days, and the online devices' rate,
 * unless `totals` gives them. */
export function tokensReport(devices: TokenDevice[], totals?: Partial<{ today: Counts; week: Counts; rate: { output_per_s: number; agents: number } }>) {
  const days = localDates();
  const sum = (dates: string[]) => devices.reduce((s, d) => dates.reduce((t, date) =>
    Object.values(d.days[date] ?? {}).reduce(add, t), s), ZERO);
  const rate = devices.filter(d => d.online).reduce((r, d) => ({ output_per_s: r.output_per_s + d.rate.output_per_s, agents: r.agents + d.rate.agents }),
    { output_per_s: 0, agents: 0 });
  return { now: NOW, days, devices, totals: { today: sum(days.slice(-1)), week: sum(days.slice(-7)), rate, ...totals } };
}

/** A smooth, repeatable wobble for realistic days: between 1 - spread and 1 + spread. */
function wobble(seed: number, spread = 0.45) {
  const x = Math.sin(seed * 12.9898) * 43758.5453;
  return 1 - spread + (x - Math.floor(x)) * 2 * spread;
}
const counts = (newInput: number, cached: number, output: number, seed: number): Counts => {
  const w = wobble(seed);
  return { new_input: Math.round(newInput * w), cached_input: Math.round(cached * w), output: Math.round(output * wobble(seed + 7, 0.3) * w) };
};
const NONE: Record<string, Counts> = {};
/** Nothing on quieter days, in a repeatable pattern. */
const quiet = (ago: number, every: number) => ago % every === every - 1;

/** Three devices and five clients over 30 days, the third device offline since two hours ago: the screenshots'
 * and the layout checks' data. */
export function realistic() {
  const workstation = device('Workstation', {
    fingerprint: null, here: true, report_at: null,
    ...tokenUse(ago => quiet(ago, 7) ? NONE : {
      'claude-code': counts(420_000, 9_800_000, 165_000, ago),
      codex: ago < 22 ? counts(160_000, 2_900_000, 61_000, ago + 31) : ZERO,
      'cursor-vscode': ago % 3 === 0 ? counts(90_000, 1_400_000, 28_000, ago + 57) : ZERO,
    }, {
      'claude-opus-5-5': { new_input: 2_210_000, cached_input: 51_800_000, output: 842_000 },
      'claude-sonnet-5-5': { new_input: 640_000, cached_input: 12_100_000, output: 251_000 },
      'gpt-5-codex': { new_input: 905_000, cached_input: 16_200_000, output: 344_000 },
      'cursor-auto': { new_input: 180_000, cached_input: 2_650_000, output: 61_000 },
    }, { output_per_s: 186.4, agents: 3, series: series([112, 140, 151, 98, 0, 0, 64, 133, 172, 190, 204, 176, 162, 181, 186.4]) }),
  });
  const macbook = device('MacBook', {
    report_at: NOW - 8,
    ...tokenUse(ago => quiet(ago, 5) ? NONE : {
      'claude-code-hosted': counts(150_000, 3_400_000, 52_000, ago + 101),
      grok: ago < 18 ? counts(70_000, 900_000, 33_000, ago + 151) : ZERO,
      opencode: ago % 2 === 0 ? counts(55_000, 610_000, 19_000, ago + 211) : ZERO,
    }, {
      'claude-sonnet-5-5': { new_input: 780_000, cached_input: 17_600_000, output: 276_000 },
      'grok-code-fast': { new_input: 352_000, cached_input: 4_380_000, output: 171_000 },
      'qwen3-coder': { new_input: 141_000, cached_input: 1_520_000, output: 52_000 },
    }, { output_per_s: 72.1, agents: 1, series: series([0, 0, 0, 0, 0, 31, 55, 68, 71, 64, 70, 77, 69, 74, 72.1]) }),
  });
  const outpost = device('Outpost', {
    online: false, report_at: NOW - 2 * 3600,
    ...tokenUse(ago => ago >= 1 && ago < 12 && !quiet(ago, 4) ? { codex: counts(80_000, 1_100_000, 30_000, ago + 307) } : NONE,
      { 'gpt-5-codex': { new_input: 410_000, cached_input: 5_900_000, output: 166_000 } }),
  });
  return [workstation, macbook, outpost];
}
