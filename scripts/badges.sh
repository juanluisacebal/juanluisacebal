#!/usr/bin/env bash
# Genera un SVG (en badges/) por cada workflow de los repos propios con CI/CD, con el
# estado de su último run. Los repos se descubren solos: cualquier repo propio no archivado
# y que no sea fork con algún workflow activo en .github/workflows sale con sus badges. Se excluyen este mismo repo y los repos
# de trabajo, que son los submódulos de GIT_TRABAJOS en key (y sus submódulos).
# Además escribe badges/list.tsv (id, etiqueta, repo, workflow) para generar el README.
#
# Necesita `gh` autenticado (GH_TOKEN) con un token que pueda listar los repos y leer su
# contenido y sus Actions (fine-grained PAT con "All repositories": Metadata, Contents y
# Actions en solo lectura).
set -euo pipefail

cd "$(dirname "$0")/.."
OUT=badges
mkdir -p "$OUT"

OWNER="${GITHUB_REPOSITORY_OWNER:-juanluisacebal}"
SELF="${GITHUB_REPOSITORY:-$OWNER/juanluisacebal}"
SELF="${SELF#*/}"

# Repos con id, etiqueta o workflow propios (salen primero y en este orden).
# El resto toma id y etiqueta del nombre del repo y, como workflow principal, deploy.yml si existe
# o el del último run.
# repo | id | etiqueta | workflow ("" = automático)
OVERRIDES=(
  "airflow-server|airflow-server|Airflow|deploy.yml"
  "grafana|grafana|Grafana|deploy.yml"
  "com.juanluisacebal.admin-panel|admin-panel|Admin panel|deploy.yml"
  "chooseyourbed-com|chooseyourbed|ChooseYourBed|deploy.yml"
  "reserva-tu-vuelo|reserva-tu-vuelo|Reserva tu vuelo|deploy.yml"
  "mis-apps-macos|nexo-finder|Nexo Finder|nexo.yml"
  "juanluisacebal.com-astro|web-astro|juanluisacebal.com|deploy.yml"
  "streamlit-apps|streamlit-apps|Streamlit apps|deploy.yml"
  "com.juanluisacebal.n8n|n8n|n8n|deploy.yml"
  "com.juanluisacebal.openclaw|openclaw|OpenClaw|deploy.yml"
)

# Nombres de repo de los submódulos de $1 (solo los de rutas que empiezan por $2, si se da).
submodule_repos() {
  gh api "repos/$OWNER/$1/contents/.gitmodules" -H "Accept: application/vnd.github.raw" \
    | awk -v pre="$2" '
        $1 == "path" { p = $3 }
        $1 == "url"  { if (pre == "" || index(p, pre) == 1) {
                         u = $3; sub(/\.git$/, "", u); sub(/\/$/, "", u)
                         n = split(u, a, "/"); print a[n] } }'
}

# --- Repos de trabajo a excluir -------------------------------------------------------
# Si no se pueden leer, se aborta: mejor dejar las badges de la vez anterior que publicar
# repos de clientes.
trabajos=$(submodule_repos key "GIT_TRABAJOS/") || { echo "No se pudo leer key/.gitmodules" >&2; exit 1; }
[ -n "$trabajos" ] || { echo "GIT_TRABAJOS no tiene submódulos: algo va mal" >&2; exit 1; }
EXCLUDE="$SELF"$'\n'"$trabajos"
for t in $trabajos; do
  gh api "repos/$OWNER/$t" --silent || { echo "Sin acceso a $OWNER/$t" >&2; exit 1; }
  # Un repo de trabajo sin .gitmodules no tiene submódulos: no es un error.
  EXCLUDE+=$'\n'"$(submodule_repos "$t" "" 2>/dev/null || true)"
done
excluded() { grep -qxF "$1" <<<"$EXCLUDE"; }

# --- Repos con CI/CD ------------------------------------------------------------------
repos=$(gh api --paginate "user/repos?affiliation=owner&per_page=100" \
          --jq '.[] | select((.fork | not) and (.archived | not) and .owner.login == "'"$OWNER"'") | .name' | sort)

# Workflows propios (.github/workflows) activos del repo, separados por espacios.
workflows_of() {
  gh api "repos/$OWNER/$1/actions/workflows?per_page=100" \
    --jq '[.workflows[] | select(.state == "active" and (.path | startswith(".github/workflows/")))
           | .path | ltrimstr(".github/workflows/")] | join(" ")' 2>/dev/null || true
}

has_wf() { tr ' ' '\n' <<<"$1" | grep -qxF -- "$2"; }

override_of() {
  local o
  for o in "${OVERRIDES[@]}"; do [ "${o%%|*}" = "$1" ] && { echo "$o"; return; }; done
}

: > "$OUT/list.tsv.tmp"
add() { # repo id label workflow
  printf '%s\t%s\t%s\t%s\n' "$2" "$3" "$1" "$4" >> "$OUT/list.tsv.tmp"
}

# Primero los de OVERRIDES, en su orden; después el resto, por orden alfabético.
ordered=$( { for o in "${OVERRIDES[@]}"; do echo "${o%%|*}"; done; echo "$repos"; } | awk 'NF && !seen[$0]++')
for repo in $ordered; do
  grep -qxF "$repo" <<<"$repos" || continue
  excluded "$repo" && continue
  wfs=$(workflows_of "$repo")
  [ -n "$wfs" ] || continue

  IFS='|' read -r _ id label wf <<<"$(override_of "$repo")"
  id="${id:-${repo#com.juanluisacebal.}}"
  label="${label:-${repo#com.juanluisacebal.}}"
  if [ -z "$wf" ] || ! has_wf "$wfs" "$wf"; then
    wf=""
    for w in deploy.yml deploy.yaml; do has_wf "$wfs" "$w" && { wf=$w; break; }; done
    if [ -z "$wf" ]; then
      last=$(gh api "repos/$OWNER/$repo/actions/runs?per_page=1" \
               --jq '.workflow_runs[0].path // "" | ltrimstr(".github/workflows/")' 2>/dev/null || true)
      if [ -n "$last" ] && has_wf "$wfs" "$last"; then wf=$last; else wf=${wfs%% *}; fi
    fi
  fi
  add "$repo" "$id" "$label" "$wf"
  # El resto de workflows del repo, cada uno con su badge ("<etiqueta> · <workflow>").
  for w in $wfs; do
    [ "$w" = "$wf" ] && continue
    add "$repo" "$id-${w%.*}" "$label · ${w%.*}" "$w"
  done
done
mv "$OUT/list.tsv.tmp" "$OUT/list.tsv"

# --- SVGs ------------------------------------------------------------------------------
enc() { jq -rn --arg s "$1" '$s | gsub("-";"--") | gsub("_";"__") | @uri'; }

while IFS=$'\t' read -r id label repo wf; do
  run=$(gh api "repos/$OWNER/$repo/actions/workflows/$wf/runs?per_page=1" \
        --jq '.workflow_runs[0] // {} | "\(.status // "none") \(.conclusion // "none")"' 2>/dev/null || echo "error error")
  read -r status conclusion <<<"$run"

  case "$status/$conclusion" in
    completed/success)   msg="ok";          color="brightgreen" ;;
    completed/failure)   msg="falla";       color="red" ;;
    completed/timed_out) msg="timeout";     color="red" ;;
    completed/cancelled) msg="cancelado";   color="lightgrey" ;;
    completed/*)         msg="$conclusion"; color="orange" ;;
    in_progress/*|queued/*|waiting/*|pending/*|requested/*)
                         msg="desplegando"; color="yellow" ;;
    none/*)              msg="sin runs";    color="lightgrey" ;;
    *)                   msg="desconocido"; color="lightgrey" ;;
  esac

  # SVG propio en el repo: se ve aunque el repo del perfil sea privado
  curl -fsS "https://img.shields.io/badge/$(enc "$label")-$(enc "$msg")-$color?style=for-the-badge&logo=githubactions&logoColor=white" \
    -o "$OUT/$id.svg.tmp" && mv "$OUT/$id.svg.tmp" "$OUT/$id.svg"
  echo "$id ($repo/$wf): $status/$conclusion -> $msg"
done < "$OUT/list.tsv"
