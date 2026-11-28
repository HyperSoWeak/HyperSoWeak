#!/usr/bin/env python3
"""Fetch profile stats and print them as two thermal-receipt SVGs.

Usage: PROFILE_TOKEN=... python3 scripts/receipt.py [--render-only]
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text())
CACHE_PATH = ROOT / "data" / "cache.json"
ASSETS = ROOT / "assets"

TOKEN = None

# ---------------------------------------------------------------- fetching


def http(url, body=None, headers=None, auth=True):
    h = {"User-Agent": "profile-receipt", **(headers or {})}
    if auth:
        h["Authorization"] = f"bearer {TOKEN}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        return r.status, json.loads(raw) if raw else None


def gql(query, partial=False, **variables):
    _, res = http("https://api.github.com/graphql", {"query": query, "variables": variables})
    if res.get("errors") and not (partial and res.get("data")):
        raise RuntimeError(res["errors"])
    return res["data"]


CAL = "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}"


def calendar(start, end):
    d = gql("query($f:DateTime!,$t:DateTime!){viewer{contributionsCollection(from:$f,to:$t){%s}}}" % CAL,
            f=start.isoformat(), t=end.isoformat())
    return d["viewer"]["contributionsCollection"]["contributionCalendar"]


def days_of(cal):
    return [d["contributionCount"] for w in cal["weeks"] for d in w["contributionDays"]]


def list_repos(affiliations, extra=""):
    out, cursor = [], None
    while True:
        d = gql("query($c:String){viewer{repositories(ownerAffiliations:[%s],first:100,after:$c){"
                "pageInfo{hasNextPage endCursor} nodes{nameWithOwner pushedAt isFork stargazerCount %s}}}}"
                % (",".join(affiliations), extra), c=cursor)["viewer"]["repositories"]
        out += d["nodes"]
        if not d["pageInfo"]["hasNextPage"]:
            return out
        cursor = d["pageInfo"]["endCursor"]


def commit_counts(names, uid):
    """Commits authored by uid on each repo's default branch, 25 repos per query."""
    counts = {}
    for i in range(0, len(names), 25):
        chunk = names[i:i + 25]
        fields = []
        for j, name in enumerate(chunk):
            owner, repo = name.split("/")
            fields.append(f"r{j}:repository(owner:{json.dumps(owner)},name:{json.dumps(repo)}){{"
                          "defaultBranchRef{target{...on Commit{history(author:{id:$id}){totalCount}}}}}")
        # partial: one unreadable repo (blocked, gone) shouldn't sink the whole batch
        d = gql("query($id:ID!){%s}" % " ".join(fields), partial=True, id=uid)
        for j, name in enumerate(chunk):
            if d[f"r{j}"] is None:
                continue
            ref = d[f"r{j}"]["defaultBranchRef"]
            counts[name] = ref["target"]["history"]["totalCount"] if ref else 0
    return counts


def line_stats(names, login):
    """Lifetime additions/deletions by login per repo. Repos still computing (202) are left out."""
    out, pending = {}, list(names)
    # GitHub computes these lazily: touch every repo once, then sweep the 202s again.
    for sweep in range(5):
        left = []
        for name in pending:
            try:
                status, data = http(f"https://api.github.com/repos/{name}/stats/contributors")
            except urllib.error.HTTPError as e:
                print(f"warn: stats {name}: HTTP {e.code}", file=sys.stderr)
                continue
            if status == 202:
                left.append(name)
                continue
            a = d = 0
            for c in data or []:
                if c["author"] and c["author"]["login"] == login:
                    a = sum(w["a"] for w in c["weeks"])
                    d = sum(w["d"] for w in c["weeks"])
            out[name] = (a, d)
        print(f"stats sweep {sweep}: {len(pending)} -> {len(left)} pending", file=sys.stderr)
        pending = left
        if not pending:
            break
        time.sleep(15)
    return out


def search_count(q):
    return http(f"https://api.github.com/search/issues?q={q}&per_page=1")[1]["total_count"]


def codeforces(handle):
    res = http(f"https://codeforces.com/api/user.info?handles={handle}", auth=False)[1]
    return res["result"][0]["rating"]


def atcoder(handle):
    hist = http(f"https://atcoder.jp/users/{handle}/history/json", auth=False)[1]
    return hist[-1]["NewRating"]


def leetcode(handle):
    q = "query($u:String!){userContestRanking(username:$u){rating}}"
    res = http("https://leetcode.com/graphql", {"query": q, "variables": {"u": handle}},
               headers={"Referer": "https://leetcode.com"}, auth=False)[1]
    return round(res["data"]["userContestRanking"]["rating"])


def streaks(counts):
    """(current, longest) runs of non-zero days. An empty last day (today) doesn't break the current run."""
    longest = run = 0
    for c in counts:
        run = run + 1 if c else 0
        longest = max(longest, run)
    i = len(counts) - 1
    if i >= 0 and counts[i] == 0:
        i -= 1
    current = 0
    while i >= 0 and counts[i]:
        current += 1
        i -= 1
    return current, longest


def language_shares(repos, exclude, top=6):
    """Average per-repo language share so one huge repo can't dominate. Returns [(name, percent)]."""
    total, n = {}, 0
    for r in repos:
        sizes = {e["node"]["name"]: e["size"] for e in r["languages"]["edges"] if e["node"]["name"] not in exclude}
        s = sum(sizes.values())
        if not s:
            continue
        n += 1
        for lang, size in sizes.items():
            total[lang] = total.get(lang, 0) + size / s
    ranked = sorted(total.items(), key=lambda kv: -kv[1])[:top]
    return [(lang, 100 * w / n) for lang, w in ranked]


def key(name):
    # The cache is committed to a public repo; hash names so private repo names don't leak.
    return hashlib.sha256(name.encode()).hexdigest()[:16]


def fetch(cache):
    login = CONFIG["user"]
    now = datetime.now(timezone.utc)
    me = gql("{viewer{id createdAt followers{totalCount}}}")["viewer"]
    created = datetime.fromisoformat(me["createdAt"].replace("Z", "+00:00"))

    # One calendar per year: the API rejects ranges longer than a year.
    counts, total = [], 0
    for y in range(created.year, now.year + 1):
        cal = calendar(datetime(y, 1, 1, tzinfo=timezone.utc), min(datetime(y, 12, 31, 23, 59, 59, tzinfo=timezone.utc), now))
        counts += days_of(cal)
        total += cal["totalContributions"]
    this_year = cal["totalContributions"]
    current, longest = streaks(counts)
    recent = gql("{viewer{contributionsCollection{%s}}}" % CAL)["viewer"]["contributionsCollection"]["contributionCalendar"]
    weeks = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in recent["weeks"]][-52:]

    every = list_repos(["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"])
    own = list_repos(["OWNER", "ORGANIZATION_MEMBER"], "languages(first:20){edges{size node{name}}}")

    # Per-repo commits and lines are only refetched when the repo was pushed since the last run.
    old = cache.get("repos", {})
    repos = {}
    stale = []
    for r in every:
        name, pushed, k = r["nameWithOwner"], r["pushedAt"], key(r["nameWithOwner"])
        if k in old and old[k]["pushedAt"] == pushed:
            repos[k] = old[k]
        else:
            stale.append(name)
            repos[k] = old.get(k, {"pushedAt": None, "commits": 0, "additions": 0, "deletions": 0})
    print(f"{len(every)} repos, {len(stale)} to refresh", file=sys.stderr)
    commits = commit_counts(stale, me["id"])
    lines = line_stats(stale, login)
    for r in every:
        name = r["nameWithOwner"]
        # a repo still on 202 (or unreadable) keeps its old numbers and is retried next run
        if name in lines and name in commits:
            a, d = lines[name]
            repos[key(name)] = {"pushedAt": r["pushedAt"], "commits": commits[name], "additions": a, "deletions": d}

    ratings = dict(cache.get("stats", {}).get("ratings", {}))
    for site, fn in (("codeforces", codeforces), ("atcoder", atcoder), ("leetcode", leetcode)):
        try:
            ratings[site] = fn(CONFIG["handles"][site])
        except Exception as e:
            print(f"warn: {site} rating kept from cache: {e}", file=sys.stderr)

    stats = {
        "generated": now.isoformat(timespec="minutes"),
        "created": created.date().isoformat(),
        "this_year": this_year,
        "weeks": weeks,
        "streak": current,
        "longest": longest,
        "commits": sum(r["commits"] for r in repos.values()),
        "prs": search_count(f"author:{login}+type:pr"),
        "additions": sum(r["additions"] for r in repos.values()),
        "deletions": sum(r["deletions"] for r in repos.values()),
        "stars": sum(r["stargazerCount"] for r in own),
        "followers": me["followers"]["totalCount"],
        "total": total,
        "languages": language_shares([r for r in own if not r["isFork"]], set(CONFIG["exclude_languages"])),
        "ratings": ratings,
    }
    return {"stats": stats, "repos": repos}

# ---------------------------------------------------------------- rendering


# Paper stays light in both themes (it's a receipt); dark variant is dimmer to avoid glare.
THEMES = {
    "light": dict(paper="#fbfaf5", ink="#26241f", dim="#8a867a", so=0.10),
    "dark": dict(paper="#e4e0d3", ink="#1f1d18", dim="#6f6b60", so=0.45),
}
FONT = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"
W, PAD, LH, M = 380, 28, 20, 12  # paper width, inner padding, line height, canvas margin
L, R = PAD, W - PAD


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def short(n):
    if n >= 999_500:
        return f"{n / 1e6:.1f}M"
    if n >= 1000:
        return f"{n / 1e3:.0f}K"
    return str(n)


class Receipt:
    def __init__(self):
        self.y = 44
        self.el = []

    def text(self, s, x=L, anchor="start", cls=""):
        self.el.append(f'<text x="{x}" y="{self.y}" text-anchor="{anchor}" class="{cls}">{esc(s)}</text>')

    def center(self, s, cls=""):
        self.text(s, W / 2, "middle", cls)
        self.y += LH

    def row(self, k, v, cls=""):
        self.text(k, cls=cls)
        self.text(v, R, "end", cls)
        self.y += LH

    def title(self, s):
        self.text(s, cls="d")
        self.y += LH

    def rule(self, double=False):
        y = self.y - LH / 2 + 4
        if double:
            self.el.append(f'<line x1="{L}" y1="{y}" x2="{R}" y2="{y}" class="rl"/>')
            self.el.append(f'<line x1="{L}" y1="{y + 3}" x2="{R}" y2="{y + 3}" class="rl"/>')
        else:
            self.el.append(f'<line x1="{L}" y1="{y}" x2="{R}" y2="{y}" stroke-dasharray="4 4" class="rl"/>')
        self.y += LH * 0.8

    def gap(self, k):
        self.y += LH * k


def header(r, s, copy):
    now = datetime.fromisoformat(s["generated"])
    day = (now.date() - date.fromisoformat(s["created"])).days
    r.center(CONFIG["name"], "h")
    r.gap(0.2)
    r.center(copy, "d")
    r.gap(0.3)
    r.rule()
    r.row(f"REPRINT #{day:04d}", now.strftime("%Y-%m-%d %H:%M UTC"), "d")
    r.rule()


def strip(r, weeks):
    # Weekly contribution bars, a tiny chart printed on the receipt.
    h, gap = 34, 1.5
    bw = (R - L - 16 - gap * (len(weeks) - 1)) / len(weeks)
    top = max(max(weeks), 1)
    for i, v in enumerate(weeks):
        bh = max(1, h * (v / top) ** 0.5)  # sqrt so one spike week doesn't flatten the rest
        r.el.append(f'<rect x="{L + 16 + i * (bw + gap):.1f}" y="{r.y - 12 + h - bh:.1f}" '
                    f'width="{bw:.1f}" height="{bh:.1f}" class="ink"/>')
    r.y += h + 8


def barcode(r, seed):
    # Decorative bars from the username bytes, not a real symbology.
    bits = "".join(f"{b:08b}" for b in seed.encode())
    x0, w = L + 30, R - L - 60
    unit = w / len(bits)
    for i, b in enumerate(bits):
        if b == "1":
            r.el.append(f'<rect x="{x0 + i * unit:.2f}" y="{r.y - 10}" width="{unit:.2f}" height="36" class="ink"/>')
    r.y += 44
    r.center(f"* {seed} *", "d")


def activity(s):
    r = Receipt()
    header(r, s, "ACTIVITY · CUSTOMER COPY")
    r.title(f"THIS YEAR · {s['generated'][:4]}")
    r.row("  CONTRIBUTIONS", f"{s['this_year']:,}")
    r.gap(0.3)
    strip(r, s["weeks"])
    r.row("  CURRENT STREAK", f"{s['streak']} DAYS")
    r.row("  LONGEST STREAK", f"{s['longest']} DAYS")
    r.rule()
    r.title("ALL TIME")
    r.row("  COMMITS", f"{s['commits']:,}")
    r.row("  PULL REQUESTS", f"{s['prs']:,}")
    r.row("  LINES CHANGED", f"+{short(s['additions'])} / -{short(s['deletions'])}")
    r.row("  STARS", f"{s['stars']:,}")
    r.row("  FOLLOWERS", f"{s['followers']:,}")
    r.gap(0.2)
    r.rule(double=True)
    r.row("TOTAL CONTRIBUTIONS", f"{s['total']:,}", "b")
    r.rule(double=True)
    r.gap(0.6)
    barcode(r, CONFIG["user"].upper())
    return r


def skills(s):
    r = Receipt()
    header(r, s, "SKILLS · MERCHANT COPY")
    r.title("LANGUAGES")
    bx, bw = L + 112, 150
    first = s["languages"][0][1]
    for name, p in s["languages"]:
        r.text("  " + name)
        r.el.append(f'<rect x="{bx}" y="{r.y - 10}" width="{bw}" height="9" fill="url(#dots)"/>')
        r.el.append(f'<rect x="{bx}" y="{r.y - 10}" width="{bw * p / first:.1f}" height="9" class="ink"/>')
        r.text(f"{p:.1f}%", R, "end")
        r.y += LH
    r.rule()
    r.title("RATINGS")
    for key in ("codeforces", "atcoder", "leetcode"):
        if key in s["ratings"]:
            r.row("  " + key.upper(), str(s["ratings"][key]))
    r.rule()
    r.title("STACK")
    for k, v in CONFIG["stack"]:
        r.text("  " + k)
        r.text(v, L + 66)
        r.y += LH
    r.rule()
    r.gap(0.3)
    r.center("THANK YOU · PLEASE COME AGAIN", "d")
    return r


def paper_svg(t, r, height, delay):
    H = r.y + 14
    xs = range(0, W + 1, 5)  # torn zigzag edges
    top = " ".join(f"L{x},{6 if (x // 5) % 2 else 0}" for x in xs)
    bot = " ".join(f"L{x},{H - 6 if (x // 5) % 2 else H}" for x in reversed(xs))
    paper = f"M0,0 {top} {bot} Z"
    SW = W + 2 * M
    body = "\n".join(r.el)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{SW}" height="{height}" viewBox="0 0 {SW} {height}">
<defs>
<pattern id="dots" width="3" height="3" patternUnits="userSpaceOnUse"><rect width="1" height="1" fill="{t["dim"]}"/></pattern>
<clipPath id="slot"><rect width="{SW}" height="{height}"/></clipPath>
</defs>
<style>
text{{font-family:{FONT};font-size:13px;fill:{t["ink"]}}}
.d{{fill:{t["dim"]}}} .h{{font-size:22px;font-weight:700;letter-spacing:2px}} .b{{font-weight:700}}
.ink{{fill:{t["ink"]}}} .rl{{stroke:{t["ink"]};stroke-width:1}}
.p{{animation:print 2.4s steps(30) {delay}s both}}
@keyframes print{{from{{transform:translateY(-{H + 2 * M}px)}}to{{transform:none}}}}
@media (prefers-reduced-motion:reduce){{.p{{animation:none}}}}
</style>
<g clip-path="url(#slot)"><g class="p">
<g transform="translate({M},{M + 4})"><path d="{paper}" fill="#000" opacity="{t["so"]}"/></g>
<g transform="translate({M},{M})">
<path d="{paper}" fill="{t["paper"]}"/>
{body}
</g></g></g>
</svg>
'''


def badge_svg(t, label):
    s = label.upper()
    w = round(len(s) * 8.6 + 28)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="28" viewBox="0 0 {w} 28">
<style>text{{font-family:{FONT};font-size:12px;font-weight:600;letter-spacing:1.5px;fill:{t["ink"]}}}</style>
<rect width="{w}" height="28" fill="{t["paper"]}"/>
<rect x="3.5" y="3.5" width="{w - 7}" height="21" fill="none" stroke="{t["ink"]}" stroke-dasharray="3 2"/>
<text x="{w / 2}" y="18.5" text-anchor="middle">{s}</text>
</svg>
'''


# 5x7 dot-matrix glyphs, the way an impact receipt printer would set the name.
GLYPHS = {
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    " ": ["000"] * 7,
}
TITLE_INK = {"light": "#26241f", "dark": "#e4e0d3"}


def title_svg(theme, text, pitch=9, r=3.3):
    """Dot-matrix wordmark; the print head sweeps left to right one dot column at a time."""
    col, dots = 0, []
    for ch in text:
        g = GLYPHS[ch]
        for c in range(len(g[0])):
            lit = "".join(f'<circle cx="{(col + c) * pitch + pitch / 2}" cy="{y * pitch + pitch / 2}" r="{r}"/>'
                          for y in range(7) if g[y][c] == "1")
            dots.append(f'<g style="animation-delay:{(col + c) * 35}ms">{lit}</g>')
        col += len(g[0]) + 1
    w, h = (col - 1) * pitch, 7 * pitch
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<style>
g{{fill:{TITLE_INK[theme]};opacity:0;animation:dot .12s steps(1) forwards}}
@keyframes dot{{to{{opacity:1}}}}
@media (prefers-reduced-motion:reduce){{g{{animation:none;opacity:1}}}}
</style>
{"".join(dots)}
</svg>
'''


def render(stats, out=ASSETS):
    out.mkdir(exist_ok=True)
    parts = {"activity": activity(stats), "skills": skills(stats)}
    # Both copies share one canvas height so they top-align side by side in the README.
    height = max(r.y for r in parts.values()) + 14 + 2 * M + 4
    for theme, t in THEMES.items():
        for i, (key, r) in enumerate(parts.items()):
            # Second copy prints after the first finishes, like one printer; on phones they stack vertically.
            (out / f"receipt-{key}-{theme}.svg").write_text(paper_svg(t, r, height, i * 2.8))
        for label in CONFIG["badges"]:
            (out / f"badge-{label}-{theme}.svg").write_text(badge_svg(t, label))
        (out / f"title-{theme}.svg").write_text(title_svg(theme, CONFIG["name"]))


def main():
    global TOKEN
    ap = argparse.ArgumentParser()
    ap.add_argument("--render-only", action="store_true", help="re-render SVGs from data/cache.json")
    args = ap.parse_args()
    cache = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}
    if not args.render_only:
        TOKEN = os.environ["PROFILE_TOKEN"]
        cache = fetch(cache)
        CACHE_PATH.parent.mkdir(exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, indent=1, sort_keys=True) + "\n")
    render(cache["stats"])


if __name__ == "__main__":
    main()
