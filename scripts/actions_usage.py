#!/usr/bin/env python3
"""Draws the "GitHub Actions this month" card of the README (same style as stats.py).

Reads the month's billing usage report of the user (enhanced billing platform):
  GET /users/{user}/settings/billing/usage?year=Y&month=M
which needs a token with the "Plan" user permission (read). If the report cannot be
read, the card says "sin datos" instead of failing the whole workflow.

The card shows every GitHub-hosted runner minute of the month, the repos that used
the most, and a bar with the share of the plan's included usage already spent. The
allowance is in dollars ($12 Free, $18 Pro: 2,000 / 3,000 Linux minutes at $0.006), and
only private repos spend it, so the bar is the gross amount of the private repos over
that allowance (that way macOS, Windows and ARM minutes weigh what they cost).
A traffic light compares it with the month's pace: on day D of N, D/N of the allowance
is "on pace"; within +-20 % of that is orange, above red, below green. The report also
carries the Dependabot and Pages runs, which GitHub does not charge to the allowance, so
their cost is worked out from their jobs and taken off.
Self-hosted runners are not in the report.

Usage: GH_TOKEN=... python3 scripts/actions_usage.py <user> <output_folder>
Env: ACTIONS_INCLUDED_USD overrides the monthly allowance in dollars (default: by plan).
"""
import calendar
import datetime as dt
import json
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from html import escape
from zoneinfo import ZoneInfo

USER, OUT = sys.argv[1], sys.argv[2]
NOW = dt.datetime.now(dt.timezone.utc)
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
INCLUDED_USD_BY_PLAN = {"free": 12.0, "pro": 18.0}
LINUX_USD = 0.006  # per minute; Dependabot and Pages run on standard Linux


def gh(path: str):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if r.returncode != 0:
        print(f"gh api {path}: {r.stderr.strip()}", file=sys.stderr)
        return None
    return json.loads(r.stdout)


def fmt(n: float) -> str:
    return f"{round(n):,}".replace(",", ".")


def fmt1(n: float) -> str:
    """One decimal: early in the month a whole day is only about 3 % of the allowance."""
    return f"{n:.1f}".replace(".", ",")


report = gh(f"users/{USER}/settings/billing/usage?year={NOW.year}&month={NOW.month}")
items = [
    i for i in (report or {}).get("usageItems", [])
    if str(i.get("product", "")).lower() == "actions"
    and str(i.get("unitType", "")).lower() == "minutes"
]

# Private repo names never reach the card (they can be client work): they are summed
# under "repos privados". Anything not known to be public counts as private.
public, known = set(), set()
for page in range(1, 11):
    repos = gh(f"user/repos?affiliation=owner&per_page=100&page={page}") or []
    public |= {r["name"] for r in repos if not r.get("private")}
    known |= {r["name"] for r in repos}
    if len(repos) < 100:
        break
# Repos renamed or transferred since they ran: the API follows the redirect.
for name in {(i.get("repositoryName") or "").split("/")[-1] for i in items} - known - {""}:
    r = gh(f"repos/{USER}/{name}")
    if r and not r.get("private"):
        public.add(name)

total = 0.0          # all hosted-runner minutes, as reported
billable = 0.0       # gross amount (USD) of the private repos
by_repo: dict[str, float] = {}
for i in items:
    q = float(i.get("quantity", i.get("grossQuantity", 0)) or 0)
    repo = (i.get("repositoryName") or "").split("/")[-1] or "otros"
    total += q
    shown = repo if repo in public else "repos privados"
    by_repo[shown] = by_repo.get(shown, 0) + q
    if repo not in public:
        billable += float(i.get("grossAmount", 0) or 0)



def free_usd(repo: str) -> float:
    """Dollars of this month's Dependabot and Pages runs of a repo: in the report, but free."""
    usd = 0.0
    since = f"{NOW.year}-{NOW.month:02d}-01"
    for page in range(1, 11):
        runs = (gh(f"repos/{USER}/{repo}/actions/runs?event=dynamic&created=%3E%3D{since}"
                   f"&per_page=100&page={page}") or {}).get("workflow_runs", [])
        for run in runs:
            if not run["path"].startswith(("dynamic/dependabot/", "dynamic/pages/")):
                continue
            jobs = gh(f"repos/{USER}/{repo}/actions/runs/{run['id']}/jobs?filter=all&per_page=100") or {}
            for job in jobs.get("jobs", []):
                if job.get("runner_name") and job.get("completed_at"):
                    start, end = (dt.datetime.fromisoformat(job[k].replace("Z", "+00:00"))
                                  for k in ("started_at", "completed_at"))
                    usd += math.ceil((end - start).total_seconds() / 60) * LINUX_USD
        if len(runs) < 100:
            break
    return usd


used_private = {(i.get("repositoryName") or "").split("/")[-1] for i in items} - public - {""}
with ThreadPoolExecutor(8) as pool:
    free = sum(pool.map(free_usd, sorted(used_private)))
billable = max(0.0, billable - free)

plan = ((gh("user") or {}).get("plan") or {}).get("name", "free")
included = float(os.environ.get("ACTIONS_INCLUDED_USD") or INCLUDED_USD_BY_PLAN.get(plan, 12.0))
pct = 100 * billable / included if included else 0
top = sorted(by_repo.items(), key=lambda kv: -kv[1])[:4]

days = calendar.monthrange(NOW.year, NOW.month)[1]
expected_pct = 100 * NOW.day / days          # share of the allowance "due" by today
pace = 100 * pct / expected_pct              # 100 = exactly on pace
pace_state = "verde" if pace < 80 else "naranja" if pace <= 120 else "rojo"

print(f"actions: report={'ok' if report is not None else 'error'} items={len(items)} "
      f"total={total:.0f} billable_usd={billable:.2f} free_usd={free:.2f} plan={plan} included_usd={included} pct={pct:.1f}")
print(f"pace: day {NOW.day}/{days} expected={expected_pct:.1f}% pace={pace:.0f}% -> {pace_state}")
print("top:", top)  # public names only
amounts = {k: round(sum(float(i.get(k, 0) or 0) for i in items), 2)
           for k in ("grossAmount", "discountAmount", "netAmount")}
skus: dict[str, float] = {}
for i in items:
    skus[i.get("sku", "?")] = skus.get(i.get("sku", "?"), 0) + float(i.get("quantity", 0) or 0)
print("amounts (USD):", amounts, "by sku:", skus)

# --- SVG (tokyonight colours, like stats.py) -----------------------------------------
BG, TITLE, TEXT, ICON, MUTED = "#1a1b27", "#70a5fd", "#38bdae", "#bf91f3", "#a9b1d6"
GREEN, ORANGE, RED = "#9ece6a", "#ff9e64", "#f7768e"
FONT = "font-family=\"'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif\""
W = 400
month = f"{MONTHS[NOW.month - 1]} {NOW.year}"


def t(x, y, s, size=14, fill=TEXT, weight="400", anchor="start"):
    return (f'<text x="{x}" y="{y}" {FONT} font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}">{escape(s)}</text>')


body = t(25, 35, f"GitHub Actions · {month}", 18, TITLE, "600")
updated = NOW.astimezone(ZoneInfo("Europe/Madrid"))
body += t(W - 25, 35, f"{updated:%d/%m %H:%M}", 11, MUTED, "400", "end")
if report is None:
    body += t(25, 75, "Sin datos de uso este mes", 14, MUTED)
    h = 100
else:
    body += t(25, 72, "⏱", 14, ICON) + t(48, 72, "Minutos de runners:", 14, TEXT, "600")
    body += t(W - 25, 72, f"{fmt(total)} min", 14, TEXT, "700", "end")
    y = 100
    peak = top[0][1] if top else 1
    for repo, q in top:
        body += t(25, y, repo[:24], 12, MUTED)
        bw = 100 * q / peak if peak else 0
        body += f'<rect x="185" y="{y - 9}" width="{bw:.1f}" height="8" rx="4" fill="{ICON}"/>'
        body += t(W - 25, y, fmt(q), 12, MUTED, "400", "end")
        y += 22
    # Pace: on day D of a month with N days, the "fair" share of the allowance is D/N.
    # Within +-20 % of it is orange, above is red, below is green.
    color = {"verde": GREEN, "naranja": ORANGE, "rojo": RED}[pace_state]
    y += 8
    body += t(25, y, f"Uso incluido del plan: ~{fmt1(pct)} %", 12, color, "600")
    body += t(W - 25, y, f"previsto día {NOW.day}: {fmt1(expected_pct)} %", 12, MUTED, "400", "end")
    y += 10
    body += f'<rect x="25" y="{y}" width="{W - 50}" height="8" rx="4" fill="#2a2e42"/>'
    body += (f'<rect x="25" y="{y}" width="{(W - 50) * min(pct, 100) / 100:.1f}" '
             f'height="8" rx="4" fill="{color}"/>')
    mx = 25 + (W - 50) * expected_pct / 100
    body += f'<rect x="{mx - 1:.1f}" y="{y - 3}" width="2" height="14" fill="{TITLE}"/>'
    y += 30
    body += f'<circle cx="31" cy="{y - 4}" r="6" fill="{color}"/>'
    body += t(45, y, f"Ritmo del mes: {fmt(pace)} % de lo previsto", 12, color, "600")
    h = y + 18

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}">'
       f'<rect width="{W}" height="{h}" rx="4.5" fill="{BG}"/>{body}</svg>\n')
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "actions-usage.svg"), "w", encoding="utf-8") as f:
    f.write(svg)
