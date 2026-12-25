# Istaryo website

The marketing + docs site deployed to https://istaryo.com via GitHub Pages.

## Stack

- **Astro 7** — static site generator, zero JS by default. `compressHTML: true` keeps HTML whitespace semantics in the `.astro` templates (Astro 7's default JSX rules would drop spaces between inline elements).
- **Starlight 0.42** — docs UI with Pagefind search; reads from `src/content/docs/` which is a symlink to the repo-root `../docs/` folder so Markdown stays the single source of truth. Markdown runs through Sätteri; a small mdast plugin in `astro.config.mjs` turns ```` ```mermaid ```` fences into `<pre class="mermaid">` before Expressive Code highlights code, and a head script renders them.
- **Tailwind CSS v4** — styling of the pages outside the docs. Design tokens and shared classes (`.wrap`, `.section`, `.card`, `.btn`, `.term`, …) live in `src/styles/global.css`; icons are inline SVG via `src/components/Icon.astro`.
- **Screenshots** in `src/assets/shots/` are optimized by `astro:assets` at build time. They show the real app with a demo workspace.
- `scripts/build-benchmarks.mjs` reads the published benchmark run into `src/data/benchmarks.json` at build time, so the figures on `/memory/` follow it.

## Pages

| Path | Source |
|------|--------|
| `/` | `src/pages/index.astro` — the landing: six sections, one component each (`Hero`, `Hosts`, `Jobs`, `Everywhere`, `Yours`, `GetStarted`) |
| `/memory/`, `/agents/`, `/share/`, `/echo/` | One page per job (`src/pages/<job>.astro`): a `PageHero`, one idea per section, and its `Questions` |
| `/ranyar/` | `src/pages/ranyar.astro` — Istaryo Ranyar, the Android app, in the same shape |
| `/download/` | `src/pages/download.astro` — the installers and the browser extension (`BrowserExtension`) on the Download tab, the one-liners, Docker and the archive setup command on the From the terminal tab, then the releases. `/download/#from-the-terminal` opens that tab. |
| `/faq/` | `src/pages/faq.astro` — sends `/faq/#<question>` to the page that answers it and lists where each question went; not in the sitemap |
| `/privacy/` | `src/pages/privacy.astro` — privacy policy for the app, the capture extension (its Chrome Web Store / AMO policy URL), the sync relay and this site; then what runs where (`ArchDiagram`) |
| `/installation`, `/mcp`, `/architecture`, … | `../docs/*.md` via Starlight content collection |
| `/404` | `src/pages/404.astro` |

`redirects` in `astro.config.mjs` sends the addresses of pages that became sections (`/benchmarks`, `/chrome-extension`, `/sync-and-share`, `/artifacts-and-presentations`) to them.

The questions and answers of every page are in `src/questions.ts`. A question's `id` is its address, so keep it when you reword one.

Links to a section (`/#jobs`, a docs heading) land on it after the web fonts arrive: `public/scripts/anchors.js`, loaded by the landing layout and the Starlight head, lands again once fonts and images have loaded unless the visitor has scrolled, then turns on smooth scrolling for in-page links (`html.smooth-scroll`).

## Develop

```bash
cd site
npm install
npm run dev          # http://localhost:4321
```

The dev script regenerates `src/data/benchmarks.json` on each start.

The download page's browser extension section selects the latest stable release containing `imprint-chrome-extension.zip`
from the normalized release manifest; desktop-only releases do not replace a
working extension download. Before a ZIP is published it links to releases and
explains the preview backend prerequisite. A successful Release triggers the
normal Pages rebuild so the new ZIP appears automatically. Preview source is
kept in `extensions/chrome`; runtime ZIP assembly and validation live in
`scripts/package_chrome_extension.py` and `extensions/chrome/tests`.

The landing page's download buttons (`src/components/DownloadButton.astro`) and
the download page's picker choose the same build for the visitor's computer with
`src/lib/installers.mjs`; without JavaScript, on a phone and where no build runs
they lead to `/download/`. A job page shows one idea per section with
`src/components/IdeaRow.astro` around a `Shot` or a `PhoneShot`, as the landing
does. A `Shot` with a `dark` picture follows the page's theme.

The app's own page `/ranyar/`, its questions and the download page link the Android app's
`istaryo-ranyar-arm64.apk` from the latest stable release that carries it
(`src/lib/android-app.mjs`, `src/components/AndroidApp.astro`), and the releases
page until one does. The landing's Everywhere section, the nav's **Mobile** and the footer lead to `/ranyar/`, which follows the docs' theme choice;
the docs page, with the install and pairing steps, is `../docs/android.md`. An
iOS app is planned: until it exists, the pages point iPhone users to the browser
remote control (`/dashboard/#devices-and-sync`).

## Analytics

Builds with `PUBLIC_GA4_ID` set (the Pages workflow sets it) ask for consent with Volenti on every page ([ADR 0231](../docs/adr/0231-the-website-asks-for-consent-with-volenti.md)). `src/components/Analytics.astro` (landing pages) and the Starlight `head` in `astro.config.mjs` (docs) both render the tags in `src/lib/volenti.mjs`, first in `<head>`. The install snippet sets Google's consent signals to denied and loads the site's Volenti loader. Google Analytics, `gtag.js` and then `public/scripts/analytics.js` with the measurement ID, is tagged `type="text/plain" data-volenti-category="statistics"`, so Volenti runs it only once the visitor allows Statistics. No answer, rejecting or Global Privacy Control loads nothing. **Cookie settings** (any `[data-volenti-open]` control: the landing footer, the docs footer in `src/components/DocsFooter.astro`, the privacy policy's button) reopens Volenti's panel; withdrawing Statistics deletes the `_ga` cookies and sets `ga-disable-<id>` on the open page. The banner's texts, colours and categories are set in Volenti for the site `istaryo.com`, not here. The relay page keeps its own banner, `cmd/relay-consent.js` ([ADR 0194](../docs/adr/0194-website-and-relay-analytics-load-only-after-consent.md)). Both pages also load `public/scripts/events.js`, one capturing listener that turns visitor actions into GA4 events while the visitor allows Statistics:

| Event | When | Parameters |
|-------|------|------------|
| `download` | A link to a release asset (`/releases/download/<tag>/<file>`) | `file_name`, `file_extension`, `version`, `link_text`, `link_url` |
| `copy_command` | A copy button marked `data-track="copy_command"` | `command` (`unix`, `win`, `docker`, `relay`, `chrome-extensions`) |
| `select_tab` | A `role="tab"` control | `tab_group` (the tablist's `aria-label`), `tab` |
| `expand` | Opening a `<details>` (FAQ answers, release notes, mobile menu) | `label` |
| `select_option` | Changing a `<select>` (the docs theme) | `option` |
| `link_click` | Any other link | `link_text`, `link_url`, `outbound` |
| `button_click` | Any other button | `label` |

The [privacy policy](src/pages/privacy.astro) describes these events and cookies to visitors; change it with them.

Every event also carries `placement`: the id of the nearest `section[id]`, or the nearest `header`, `footer`, `nav`, `aside` or `main`. To give an element its own event, add `data-track="<event>"` and `data-track-<param>` attributes; `data-track-ignore` on an element or an ancestor sends nothing. `link_text`, `link_url`, `file_name`, `file_extension` and `outbound` fill GA's built-in dimensions; register `placement`, `command`, `tab_group`, `tab`, `label`, `option` and `version` as event-scoped custom dimensions to report on them.

The Share page shows the public relay's live status (`src/components/RelayStatus.astro`): the browser reads `https://sync.quentistaryo.com/health` on load and every 30 seconds while the tab is visible, and links to the relay in a new tab.

## Build

```bash
npm run build        # writes static site to ./dist
npm run preview      # serve ./dist on :4321
```

## Deploy

Pushed automatically by `.github/workflows/pages.yml` on merges to `main` that touch `docs/`, `site/`, `README.md`, or `BENCHMARK.md`. One-time repo setup: **Settings → Pages → Source: GitHub Actions**, then point the custom domain's DNS at `<user>.github.io` (CNAME record) — the domain string lives in `public/CNAME`.

## Adding docs pages

Create `../docs/<slug>.md` at the repo root with `title:` frontmatter, then add its slug to the appropriate sidebar group in `astro.config.mjs`. The file stays a regular Markdown doc that renders cleanly on GitHub too.
