#!/usr/bin/env bash
# Genera un SVG por cada deploy (en badges/) con el estado de su último run.
# Necesita `gh` autenticado con un token que pueda leer Actions de los repos (GH_TOKEN).
set -euo pipefail

cd "$(dirname "$0")/.."
OUT=badges
mkdir -p "$OUT"

# id | etiqueta | owner/repo | fichero del workflow
DEPLOYS=(
  "airflow-server|Airflow|juanluisacebal/airflow-server|deploy.yml"
  "grafana|Grafana|juanluisacebal/grafana|deploy.yml"
  "admin-panel|Admin panel|juanluisacebal/com.juanluisacebal.admin-panel|deploy.yml"
  "chooseyourbed|ChooseYourBed|juanluisacebal/chooseyourbed-com|deploy.yml"
  "reserva-tu-vuelo|Reserva tu vuelo|juanluisacebal/reserva-tu-vuelo|deploy.yml"
  "nexo-finder|Nexo Finder|juanluisacebal/mis-apps-macos|nexo.yml"
  "web-astro|juanluisacebal.com|juanluisacebal/juanluisacebal.com-astro|deploy.yml"
  "streamlit-apps|Streamlit apps|juanluisacebal/streamlit-apps|deploy.yml"
  "snowflake-datalake|Snowflake DDL|juanluisacebal/snowflake-datalake_v2|deploy.yml"
)

for d in "${DEPLOYS[@]}"; do
  IFS='|' read -r id label repo wf <<<"$d"
  run=$(gh api "repos/$repo/actions/workflows/$wf/runs?per_page=1" \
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
  enc() { jq -rn --arg s "$1" '$s | gsub("-";"--") | gsub("_";"__") | @uri'; }
  curl -fsS "https://img.shields.io/badge/$(enc "$label")-$(enc "$msg")-$color?style=for-the-badge&logo=githubactions&logoColor=white" \
    -o "$OUT/$id.svg.tmp" && mv "$OUT/$id.svg.tmp" "$OUT/$id.svg"
  echo "$id: $status/$conclusion -> $msg"
done
