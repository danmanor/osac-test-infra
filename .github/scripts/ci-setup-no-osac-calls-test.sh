#!/usr/bin/env bash
# Guard: the CI setup path (the setup-{bmaas,vmaas,caas,storage} playbooks and the
# roles they reach) must not call osac. osac's E2E fixtures create the pool,
# catalog items, BMI type, storage backend and tiers from the lab facts in
# .env.infra. Manual-only flows live in tasks_from files (osac-objects.yml,
# osac-catalog.yml) that are deliberately not scanned.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
NETRIS="${ROOT}/infra/netris"

# Whole roles (every file) and single files reachable from the setup playbooks.
SCAN=(
  "${NETRIS}/playbooks/setup-bmc.yml"
  "${NETRIS}/playbooks/setup-bmaas.yml"
  "${NETRIS}/playbooks/setup-vmaas.yml"
  "${NETRIS}/playbooks/setup-caas.yml"
  "${NETRIS}/playbooks/setup-storage.yml"
  "${NETRIS}/roles/setup-bmc"
  "${NETRIS}/roles/setup-bmaas/tasks/main.yml"
  "${NETRIS}/roles/lab-external-ip-pool"
  "${NETRIS}/roles/setup_osac_storage"
  "${NETRIS}/roles/prepare-caas-network"
  "${NETRIS}/roles/prepare-caas-bmaas"
  "${NETRIS}/roles/setup-caas"
)

PATTERNS=(
  '/api/private/'
  'fulfillment-internal-api'
  'fulfillment-api'
  '^\s*(cmd|shell|command):.*\bosac (--tenant|get|create|login)'
  '^\s*(-\s+)?osac (--tenant|get|create|login)\b'
  '/api/controller/v2/job_templates'
)

missing=0
for path in "${SCAN[@]}"; do
  if [[ ! -e "${path}" ]]; then
    echo "scanned path does not exist: ${path#"${ROOT}"/}" >&2
    missing=1
  fi
done
[[ "${missing}" -eq 0 ]] || exit 2

hits=0
for pattern in "${PATTERNS[@]}"; do
  if out="$(grep -rnE -e "${pattern}" "${SCAN[@]}" 2>/dev/null)"; then
    while IFS= read -r line; do
      echo "${line#"${ROOT}"/}   [pattern: ${pattern}]"
    done <<< "${out}"
    hits=1
  fi
done

if [[ "${hits}" -ne 0 ]]; then
  echo "FAIL: the CI setup path calls osac; move it into the manual-only tasks_from files." >&2
  exit 1
fi
echo "ok: CI setup path is free of osac calls"
