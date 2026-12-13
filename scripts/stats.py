#!/usr/bin/env python3
"""Draws the two "GitHub Stats" cards of the README as our own SVGs (tokyonight colours).

The public github-readme-stats.vercel.app server went down (503 DEPLOYMENT_PAUSED,
12/2026), so the cards are generated here from the GitHub GraphQL API.
Usage: GH_TOKEN=... python3 scripts/stats.py <user> <output_folder>
"""
import json
import os
import subprocess
import sys
from html import escape

USER, OUT = sys.argv[1], sys.argv[2]

QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    contributionsCollection { totalCommitContributions restrictedContributionsCount }
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""

raw = subprocess.run(
    ["gh", "api", "graphql", "-f", f"query={QUERY}", "-F", f"login={USER}"],
    check=True, capture_output=True, text=True,
).stdout
u = json.loads(raw)["data"]["user"]

repos = u["repositories"]["nodes"]
cc = u["contributionsCollection"]
stats = [
    ("★", "Estrellas", sum(r["stargazerCount"] for r in repos)),
    ("⎇", "Commits (último año)", cc["totalCommitContributions"] + cc["restrictedContributionsCount"]),
    ("⇄", "Pull requests", u["pullRequests"]["totalCount"]),
    ("!", "Issues", u["issues"]["totalCount"]),
    ("▣", "Repositorios", u["repositories"]["totalCount"]),
]

langs: dict[str, list] = {}
for r in repos:
    for e in r["languages"]["edges"]:
        n = e["node"]
        langs.setdefault(n["name"], [0, n["color"] or "#858585"])[0] += e["size"]
langs.pop("Rich Text Format", None)  # documents, not code
top = sorted(langs.items(), key=lambda kv: -kv[1][0])[:8]
total = sum(v[0] for _, v in top) or 1

BG, TITLE, TEXT, ICON = "#1a1b27", "#70a5fd", "#38bdae", "#bf91f3"
FONT = "font-family=\"'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif\""


def card(w: int, h: int, title: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<rect width="{w}" height="{h}" rx="4.5" fill="{BG}"/>'
        f'<text x="25" y="35" {FONT} font-size="18" font-weight="600" fill="{TITLE}">{escape(title)}</text>'
        f"{body}</svg>\n"
    )


name = u["name"] or USER
rows = "".join(
    f'<text x="25" y="{75 + i * 26}" {FONT} font-size="14" fill="{ICON}">{icon}</text>'
    f'<text x="48" y="{75 + i * 26}" {FONT} font-size="14" font-weight="600" fill="{TEXT}">{escape(label)}:</text>'
    f'<text x="300" y="{75 + i * 26}" {FONT} font-size="14" font-weight="700" fill="{TEXT}">{f"{value:,}".replace(",", ".")}</text>'
    for i, (icon, label, value) in enumerate(stats)
)
stats_svg = card(400, 75 + len(stats) * 26, f"Estadísticas de {name}", rows)

bar, x = "", 25.0
for lang, (size, color) in top:
    w = 300 * size / total
    bar += f'<rect x="{x:.2f}" y="55" width="{w:.2f}" height="8" fill="{color}"/>'
    x += w
bar = f'<clipPath id="c"><rect x="25" y="55" width="300" height="8" rx="4"/></clipPath><g clip-path="url(#c)">{bar}</g>'
items = ""
for i, (lang, (size, color)) in enumerate(top):
    cx, cy = 25 + (i % 2) * 165, 90 + (i // 2) * 25
    pct = f"{100 * size / total:.1f}".replace(".", ",")
    items += (
        f'<circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{color}"/>'
        f'<text x="{cx + 15}" y="{cy}" {FONT} font-size="11" fill="{TEXT}">{escape(lang)} {pct} %</text>'
    )
langs_svg = card(350, 90 + ((len(top) + 1) // 2) * 25, "Lenguajes más usados", bar + items)

os.makedirs(OUT, exist_ok=True)
for fname, svg in (("stats.svg", stats_svg), ("top-langs.svg", langs_svg)):
    with open(os.path.join(OUT, fname), "w", encoding="utf-8") as f:
        f.write(svg)
print("stats:", {label: value for _, label, value in stats})
print("langs:", [lang for lang, _ in top])
