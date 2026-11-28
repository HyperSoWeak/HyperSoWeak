# Profile README: receipt design

Status: approved design, not yet implemented
Mock: private repo `HyperSoWeak/profile-mock` (commit e9dcf93), `gen_mock.py` + `mock-data.json`

## Goal

Replace the current profile README with a short intro plus two thermal-receipt SVGs that a GitHub Action regenerates every day from live data. All stats code is new and self-contained in this repo; `HyperSoWeak/github-stats` is reference only and is no longer used.

Non-goals: blog "latest post" (comes later, once hyper.tw serves `/blog/feed.xml`), view counters, skill icon walls, a Featured/Recently section (pinned repos cover it).

## README layout

Everything is centered (`<div align="center">`).

```
[signature: assets/signature-{light,dark}.svg]
Software engineer from Taiwan · CS @ NTU
Ex-Google SWE Intern · building Sophion AI & OwoJudge     (org links)

[PROJECTS] [LINKEDIN] [CODEFORCES] [ATCODER] [LEETCODE] [CTFTIME]   link badges

[ACTIVITY receipt] [SKILLS receipt]                                 side by side
```

- No emoji, no class year.
- Title: "Hyper Hu" as a handwritten signature (Ms Madi, OFL) converted to outline paths, on a dashed signature line at the baseline; a mask sweeps left to right over 1.4s so it looks written. Static asset built by hand with `scripts/signature.py` (needs fontTools), not by the action.
- Badges: static SVGs, paper background, dashed border, uppercase mono label, no numbers. Each is wrapped in `<a>` and a `<picture>` with light/dark sources. Targets:
  - projects: https://hypersoweak.github.io/projects
  - linkedin: https://www.linkedin.com/in/hypersoweak
  - codeforces: https://codeforces.com/profile/hypersoweak
  - atcoder: https://atcoder.jp/users/hypersoweak
  - leetcode: https://leetcode.com/u/hypersoweak/
  - ctftime: https://ctftime.org/user/244902
- Receipts: two `<picture>` elements on adjacent lines so they sit side by side on desktop and wrap on narrow screens. Each SVG is 404px wide; both share one canvas height so their tops align.

## Receipt visual spec

- Paper 380px wide inside a 12px transparent margin; torn zigzag edges (5px teeth, 6px deep) top and bottom; soft shadow offset 4px down.
- Paper stays light in both themes: light `#fbfaf5` / ink `#26241f` / dim `#8a867a`; dark `#e4e0d3` / ink `#1f1d18` / dim `#6f6b60`, shadow opacity 0.10 / 0.45.
- Font: system mono stack (`ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace`), 13px, line height 20px. Title 22px bold, letter-spacing 2px.
- Rows: label left, value right-aligned (`text-anchor="end"`). Section titles in dim color. Dashed rules between sections, double rule around the total.
- Animation: the paper slides down in 30 steps over 2.4s like a printer feed; the skills copy starts after the first finishes (2.8s), as if one printer printed both. A README has no JS, so the animation cannot wait until a copy is scrolled into view. Disabled under `prefers-reduced-motion`.
- Root `<svg>` uses `xml:space="preserve"`.

### Left: ACTIVITY · CUSTOMER COPY

```
HYPER HU
ACTIVITY · CUSTOMER COPY
--------------------------------
REPRINT #1379   2026-11-27 00:00 UTC
--------------------------------
THIS YEAR · 2026
  CONTRIBUTIONS               2,675
  [52-week bar strip]
  CURRENT STREAK             5 DAYS
  LONGEST STREAK            33 DAYS
--------------------------------
ALL TIME
  COMMITS                     4,479
  PULL REQUESTS                 130
  LINES CHANGED     +4.4M / -1.1M
  STARS                         101
  FOLLOWERS                      34
================================
TOTAL CONTRIBUTIONS           5,247
================================
[barcode]
* HYPERSOWEAK *
```

### Right: SKILLS · MERCHANT COPY

```
HYPER HU
SKILLS · MERCHANT COPY
--------------------------------
REPRINT #1379   2026-11-27 00:00 UTC
--------------------------------
LANGUAGES
  TypeScript  [bar]   24.1%
  ... top 6
--------------------------------
RATINGS
  CODEFORCES   1998
  ATCODER      1316
  LEETCODE     1795
--------------------------------
STACK
  SYS    C · Rust · Linux
  INFRA  Docker · Nginx · GitHub Actions
  WEB    React · Next.js · Node · Postgres
  APPS   Kotlin · Android · Godot
  SETUP  Arch · Hyprland · Neovim · Zed
--------------------------------
THANK YOU · PLEASE COME AGAIN
```

The stack lives in config, not code. Each value line must fit about 33 characters.

## Data definitions

All GitHub data uses a token that can read the user's private and org repos; see the Action section.

| Field | Source and rule |
|---|---|
| REPRINT # | Days from account creation (`user.createdAt`, 2023-02-17) to the run date, zero-padded to 4 digits |
| Timestamp | Run date and time in UTC |
| This year contributions | `contributionsCollection(from: Jan 1)` → `contributionCalendar.totalContributions` |
| 52-week strip | Weekly sums from the default (last-year) calendar, last 52 weeks; bar height ∝ sqrt(value / max) |
| Current streak | Consecutive non-zero days ending today; if today is still 0, end yesterday |
| Longest streak | Longest run across one calendar per year from the creation year to now, ignoring future days |
| All-time commits | Sum over repo set R of `defaultBranchRef.target.history(author: {id: viewer}).totalCount` |
| All-time PRs | Search API `author:HyperSoWeak type:pr` total_count |
| Lines changed | Sum over R of `GET /repos/{r}/stats/contributors`, the user's weekly `a` and `d`, all history, no filtering. Shown as `+4.4M / -1.1M` (K/M short form) |
| Stars | Sum of `stargazerCount` over repos with affiliation OWNER or ORGANIZATION_MEMBER |
| Followers | `user.followers.totalCount` |
| Total contributions | Sum of `totalContributions` over the per-year calendars |
| Languages | Non-fork repos with affiliation OWNER or ORGANIZATION_MEMBER, including private; each repo weighted equally (per-repo byte share, averaged). Excluded: HTML, CSS, SCSS, TeX, Jupyter Notebook, Makefile, CMake, Dockerfile, Batchfile, Procfile. Show top 6; bar length relative to first place |
| Codeforces | `https://codeforces.com/api/user.info?handles=hypersoweak` → `rating` |
| AtCoder | `https://atcoder.jp/users/hypersoweak/history/json` → last `NewRating` |
| LeetCode | POST `https://leetcode.com/graphql`, `userContestRanking(username)` → `rating` rounded (needs a `Referer` header) |

Repo set R = viewer repos with affiliations OWNER, COLLABORATOR or ORGANIZATION_MEMBER, including private and forks (204 at the time of writing).

## Generator

Single Python 3 script, standard library only (`urllib`, `json`), no runtime dependencies.

```
scripts/receipt.py      fetch + render; `--render-only` re-renders from cache
config.json             stack, badge links, excluded languages
data/cache.json         per-repo commit counts and line stats keyed by repo, plus pushedAt
assets/*.svg            outputs: receipt-{activity,skills}-{light,dark}.svg, badge-*-{light,dark}.svg
```

- `stats/contributors` returns 202 while GitHub computes. The script requests every repo once, then re-sweeps only the 202s every 15s, for up to 5 sweeps. A cold run measured about 4 minutes (2 min commits, 2 min lines).
- Cache: a repo's commit count and lines are re-fetched only when its `pushedAt` is newer than the cached value. Daily runs should finish in under a minute.
- Failure policy: any single source (a repo still on 202, Codeforces down, LeetCode blocking) keeps its previous cached value; the run still succeeds. The run fails only if the core GitHub GraphQL query fails, so stale SVGs stay in place.

## GitHub Action

- `.github/workflows/receipt.yml`, triggers: `schedule` daily at `0 0 * * *` (08:00 Taipei), `workflow_dispatch`, and `push` to `main` touching `scripts/` or `config.json`.
- `runs-on: ubuntu-latest`, `actions/checkout@v5`, then the runner's own `python3` (stdlib only, so no `setup-python`; avoids the version drift that broke github-stats). Unit tests run before the reprint.
- Auth: secret `PROFILE_TOKEN`, a fine-grained or classic PAT with `repo` + `read:org`. The default `GITHUB_TOKEN` cannot see private repos outside this repo.
- Commits `assets/` and `data/cache.json` back to `main` as `github-actions[bot]` with message `chore: reprint receipt`, only when something changed.

## Decisions log

- Receipt style chosen over terminal, datasheet, landscape and 1-bit poster.
- Two copies side by side instead of one long receipt, to use the README width.
- Decorative barcode (username bits), not QR; QR made the receipt too long.
- Ratings shown on the receipt, not on the badges. No CP/CTF panel beyond that.
- Private, org and fork repos all count. No outlier filtering on lines.

## Later

- Latest blog post line once hyper.tw is live.
- ~~Archive `HyperSoWeak/github-stats`~~ (archived 2026-11-29).
