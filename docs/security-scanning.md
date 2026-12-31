---
title: Security scanning
description: Nightly Trivy coverage, reports, failure policy and local reproduction.
---

The **Nightly security scan** GitHub Actions workflow runs on the default branch daily at **01:23 UTC**: 03:23 in Bucharest during winter and 04:23 during summer. GitHub can delay scheduled jobs. It also supports **Run workflow** for an immediate scan.

Trivy scans the checked-out repository for dependency vulnerabilities, supported configuration misconfigurations and secrets. Coverage includes Go modules, dashboard/site/Electron npm locks with development dependencies, the four hashed Python locks (`base`, `cpu`, `llm`, `llm-gpu`), and both Dockerfiles. `trivy.yaml` explicitly associates the custom Python lockfile names with the pip analyzer and `Dockerfile.imprint` with the Dockerfile analyzer. No application dependencies are installed and no repository code is executed by the scan.

Generated binaries, build/static output, dependency directories, Git internals, virtual environments and `data/` are excluded. The workflow scans source and dependency manifests; it does not build or scan container images, installers, runtime model weights or a deployed machine. The generated reports live outside the checkout. Local source scans must likewise keep private state outside the target or covered by explicit exclusions.

## Reports and failure policy

- All severities are retained in JSON and SARIF. Unfixed vulnerabilities and development dependencies are included.
- The **Security → Code scanning** page receives SARIF results under `trivy-repository`.
- Every completed scan retains the `trivy-security-reports` workflow artifact for 30 days, including when findings fail the final gate. Artifacts also remain available if SARIF publication fails.
- **High or critical findings fail the workflow** after report publication. Scanner/download/publication errors also fail visibly. GitHub workflow notifications follow each maintainer's notification settings.

Inspect the package/path, affected version, advisory and fix availability before choosing remediation. Re-run the manual workflow after a fix. Do not add blanket ignores or suppress unfixed vulnerabilities just to make the job pass. Any intentional exception should document its reason, owner and review date in the same change. A successful scan reflects the scanner's supported formats and current databases, not a guarantee that the application has no vulnerabilities.

Initial local baseline, 2026-10-23: 60 dependency findings and two Dockerfile findings; 31 dependency findings and one configuration finding are high/critical. Counts can repeat an advisory across lockfiles. The severity gate correctly fails on this baseline. These are findings to triage, rather than a claim that the repository passes a clean security audit.

The [first hosted run](https://github.com/alexandruleca/istaryo/actions/runs/39921877128) successfully uploaded its reports and published 62 results to GitHub Security, then failed at the severity gate as intended. Use that run's artifact and the Security tab to review the baseline.

## Remediation follow-up

The 2026-10-23 remediation updates Astro/Starlight/MDX/Sharp and their locked dependencies, removes the dashboard generator/glob lint dependency chain, and fixes the relay's root-user and missing-healthcheck findings. Dashboard static styles remain as an attributed vendored asset; lint retains JavaScript/TypeScript, React Hooks/compiler and the prior accessibility checks. The website uses Node 24 LTS. See [ADR 0013](adr/0013-remediate-security-scan-dependencies.md).

A fresh local Trivy scan and the [hosted remediation scan](https://github.com/alexandruleca/istaryo/actions/runs/39924890504) report **zero high/critical findings** and one remaining medium finding: `CVE-2025-69872` in optional `diskcache==5.6.3`, required by llama-cpp-python. There is no published patched release. The shared helper explicitly calls `set_cache(None)` and never creates a disk-backed llama cache, so it does not read the vulnerable serialized cache path. The package remains installed in the optional LLM profile; its finding remains visible with no ignore/VEX suppression. Reassess before adding caching or changing bindings, and upgrade when a reviewed upstream fix becomes available. This is a constrained exposure, not a claim that the dependency itself is patched.

On 2026-11-18 the scan failed on picomatch `CVE-2026-112366` (high, no fixed release) in the dashboard, website and Electron locks. GitHub withdrew the advisory, GHSA-fc5q-39xc-vjpf, the same day after picomatch's maintainer rejected the report, and the next Trivy database no longer reports it, so nothing changed here. The 2026-11-19 follow-up clears the medium and low findings that have a fix: Next 16.4.6 (GHSA-vc7v-qv4w-wrv8, GHSA-mfr8-8qww-v76h), typescript-eslint 8.73.0, whose parser moved to minimatch 11 (GHSA-g3hv-75wg-m249), Astro 7.4.13 (GHSA-r3h5-4585-7x3w, GHSA-mh32-jxcr-mh9f) and opentelemetry-api 1.45.2 in the base lock (GHSA-mf5v-w3w3-f6cg). The diskcache finding above is unchanged: llama-cpp-python 0.3.37 still requires `diskcache>=5.6.1`, and no fixed diskcache exists.

The same minimatch advisory sits in the desktop build, where no electron-builder release requires minimatch 11 yet. `ui-electron/package.json` overrides only the copies in the vulnerable range (`minimatch@>=7.0.0 <11.0.1`). Builds with and without the override package the same files, and a replay of every packaging decision on the Linux, Windows and macOS matching rules found no difference ([ADR 0186](adr/0186-electron-builder-matches-the-desktop-apps-files-with-minimatch-11.md)).

A recheck the same day cleared the two low `DS-0026` findings (no `HEALTHCHECK`) in `Dockerfile.base` and the CI runner image, `.github/runners/Dockerfile.ci-runner`. Neither runs a service a probe could check. The base is only the parent of `Dockerfile.imprint`, which declares its own API probe, and a child's `HEALTHCHECK` replaces the parent's. Each runner container takes one job and is removed by `docker run --rm`, which does nothing with health status. Both images now state `HEALTHCHECK NONE`. Neither upstream parent image (Python slim, `myoung34/github-runner`) declares a healthcheck, so the containers behave as before. Changing `Dockerfile.base` gives the base image a new tag, which the next `main` build creates. Only the unfixed diskcache finding remains.

On 2026-12-02 the scan failed on the critical cross-spawn CVE-2026-137199 (7.0.6) in the dashboard and Electron locks, and on sixteen high node-tar advisories (tar 7.5.22) in the Electron lock. Every copy belongs to build tooling. cross-spawn 7.1.2 is inside every range that asks for it, so both locks take it. tar's fixes exist only in tar 8, which electron-builder and node-gyp do not require yet, so `ui-electron/package.json` overrode only the copies below the fix (`tar@>=7.0.0 <8.0.2`, raised on 2026-12-31 as below). The toolsets electron-builder extracts and the Linux app it builds are identical with tar 7 and tar 8 ([ADR 0338](adr/0338-electron-builder-extracts-its-toolsets-with-tar-8.md)).

On 2026-12-28 the Security tab listed 78 open findings, none high or critical. All were in third-party packages, and filelock alone made up 60 of them: 30 advisories, counted in two Python locks. The updates below leave three:

| Package | Update | Did it reach Istaryo? |
|---------|--------|-----------------------|
| filelock | 4.2.4 to 4.3.0 | 28 of the 30 advisories concern read-write, soft, strict or async locks, which Istaryo's code does not use. The model downloader falls back to a soft lock only where the disk has no native one. The other two, CVE-2026-144405 and CVE-2026-144339, concern the plain `FileLock` around model downloads and voice setup. They need another account on the same computer with access to the folder of the lock. |
| lxml-html-clean | 0.4.5 to 0.4.7 | The flaws let a script stay in cleaned HTML that a browser then shows. Istaryo takes only the text of a web page and never shows the cleaned HTML. |
| semver | 5.7.3, 6.3.2 and 7.8.6 | Only in build and lint tools, which read version ranges from our own manifests. |
| minimatch | 11.0.10 (dashboard), 11.0.28 (desktop build) | Only in build and lint tools. |
| css-what, postcss-selector-parser | 8.1.0 and 7.2.1 | Only while the website is built, from our own styles. |

Two of these need an override. `ui-electron/package.json` lifts only the vulnerable semver 7 copies (`semver@>=7.0.0 <7.8.6`), because electron-builder still asks for `~7.7.3`. `site/package.json` gives svgo css-what 8, because svgo still asks for version 7. Remove each once its package asks for a fixed version itself.

The three that remain have no fix upstream, and Istaryo does not reach either flaw:

- **Pillow 13.0.0, CVE-2026-137940:** a crafted image can crash a program that divides pixels with `ImageMath`. Neither Istaryo nor a package it installs calls `ImageMath`.
- **diskcache 5.6.3, CVE-2025-69872, in both llama.cpp locks:** as above, the disk cache is off. diskcache 5.6.4 came out on 2026-12-15 and differs from 5.6.3 only in its version number, so taking it would close the finding without fixing the flaw. The locks stay on 5.6.3 until a release changes how the cache is read.

On 2026-12-30 and 2026-12-31 the scan failed again, on three high findings in build and lint tools. The updates below clear them and every medium and low finding that has a fix, so only the three without one, listed above, remain:

| Package | Update | Did it reach Istaryo? |
|---------|--------|-----------------------|
| tar | 8.1.0 to 8.2.3 (desktop build) | electron-builder unpacks its own checksummed tools with it. CVE-2026-162048 stops a program that unpacks a cut gzip archive. CVE-2026-162092 concerns reading an entry's bytes from memory, which electron-builder does not do. |
| js-yaml | 4.3.2 to 4.3.3 (desktop build, dashboard, website) | CVE-2026-162278 needs a crafted YAML file. These builds read only our own. |
| minimatch and its helper packages | 11.0.10 to 11.0.31 (dashboard) | Only in the lint tools. |

The desktop build's override is now `tar@>=7.0.0 <8.2.1`, since 8.2.1 is the first release without a known finding. The Linux toolsets that electron-builder unpacks came out identical with 8.1.0 and 8.2.3, and so did the app it builds, apart from the override in its `package.json` ([ADR 0338](adr/0338-electron-builder-extracts-its-toolsets-with-tar-8.md)).

## Reproduction and maintenance

Use the workflow's pinned Trivy version (initially 0.76.1), with a separate output directory:

```bash
trivy fs --config trivy.yaml --format json --output /tmp/imprint-trivy.json .
trivy convert --format sarif --output /tmp/imprint-trivy.sarif /tmp/imprint-trivy.json
trivy convert --format table --severity HIGH,CRITICAL --exit-code 1 /tmp/imprint-trivy.json
```

The initial scan deliberately returns zero for findings so both reports can be published; the final conversion enforces the failure threshold. Fatal scan errors still return nonzero. Trivy refreshes its vulnerability/check databases; database downloads are not disabled or reused indefinitely.

The workflow checksum-verifies its pinned Linux Trivy archive before execution. Update its version and archive digest together after checking the [upstream release](https://github.com/aquasecurity/trivy/releases). Workflow actions are pinned to commit SHAs and checkout does not retain credentials. Only the scan job receives `security-events: write`; repository content remains read-only. See [ADR 0011](adr/0011-nightly-trivy-security-scanning.md).
