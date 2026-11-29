# How this profile works

The root `README.md` is my GitHub profile. Its two receipts are SVGs that a GitHub Action reprints every day from live data.

```
README.md                     the profile page
config.json                   name, contest handles, stack lines, badges, excluded languages
scripts/receipt.py            fetches stats and renders the receipts and badges (stdlib only)
scripts/signature.py          builds the signature title (run by hand, needs fontTools)
tests/test_receipt.py         unit tests, run before every reprint
data/cache.json               last stats plus per-repo cache (repo names are hashed)
assets/                       generated SVGs, light and dark variants
.github/workflows/receipt.yml daily reprint at 00:00 UTC
```

## Run locally

```sh
PROFILE_TOKEN=$(gh auth token) python3 scripts/receipt.py   # fetch and render
python3 scripts/receipt.py --render-only                    # re-render from data/cache.json
python3 -m unittest discover -s tests
```

After changing the name or the signature font:

```sh
uv run --with fonttools python3 scripts/signature.py MsMadi-Regular.ttf
```

[Ms Madi](https://github.com/google/fonts/tree/main/ofl/msmadi) is SIL OFL 1.1. The glyphs are converted to paths, so the font file is not committed.

## The action

- Runs daily, on manual dispatch, and on pushes that touch `scripts/`, `tests/`, `config.json` or the workflow.
- Uses the runner's own `python3`. The script has no dependencies, so there is no `setup-python` version to drift.
- Needs the repo secret `PROFILE_TOKEN`: a classic PAT with `repo` and `read:org`. The default `GITHUB_TOKEN` can't see private or org repos.
- Commits `assets/` and `data/` back to `main` only when something changed.

## Where the numbers come from

"All repos" means every repo I own, collaborate on or reach through an org, including private repos and forks.

| Field | Source |
|---|---|
| REPRINT # | Days since the account was created |
| This year, total contributions | `contributionCalendar` one year at a time (the API caps a range at a year) |
| 52-week strip | Default contribution calendar, weekly sums, sqrt-scaled |
| Streaks | The same per-year calendars joined end to end. An empty today doesn't break the current streak |
| Commits | Default-branch `history(author:)` count across all repos |
| Pull requests | Search API, `author:<me> type:pr` |
| Lines changed | `stats/contributors` additions and deletions across all repos, unfiltered |
| Stars | Repos I own or reach through an org |
| Languages | Non-fork repos I own or reach through an org. Each repo counts equally, so one huge repo can't dominate. Excluded languages are in `config.json` |
| Ratings | Codeforces `user.info`, AtCoder `history/json`, LeetCode GraphQL `userContestRanking` |

## Caching and failures

- A repo's commits and lines are refetched only after it gets a new push. A cold run takes about 3 minutes; a daily run takes about 20 seconds.
- `stats/contributors` answers 202 while GitHub computes. The script touches every repo first, then retries only the 202s, up to 5 sweeps.
- If one source fails (a repo still on 202, a contest site down), the run keeps that source's cached value. The run fails only when the core GitHub query fails, which leaves the previous SVGs in place.

## Animation notes

- Receipts feed down like a printer. The skills copy waits until the activity copy finishes, and the signature writes itself left to right.
- A README can't run JavaScript, so animations start when the image loads, not when it scrolls into view.
- Browsers cache the image, so a normal reload won't replay it. A hard reload will.
