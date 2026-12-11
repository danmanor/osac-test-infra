#!/usr/bin/env bash
# Guard: the CI setup path (the setup-{bmc,bmaas,vmaas,caas,storage} playbooks and
# every role/task file they reach through roles:, include_role, include_tasks)
# must not call osac. osac's E2E fixtures create the pool, catalog items, BMI
# type, storage backend and tiers from the lab facts in .env.infra. Manual-only
# flows live in tasks_from files (osac-objects.yml, osac-catalog.yml), which the
# walk never reaches. The matcher is first self-tested, then run on the real path.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../.." && pwd)"
GUARD=(python3 -I "${HERE}/ci_setup_no_osac_calls.py")
MANUAL="${ROOT}/infra/netris/roles/create-caas/tasks/osac-catalog.yml"
COMMENTS="${HERE}/testdata/ci-setup-guard-comment-only.yml"

# Self-test 1: every osac call line of the manual-only catalog file is reported.
expected="$(grep -nE '\bosac\s+(--tenant|--private|get|create|delete|edit|login|describe)\b|/api/private/|/api/controller/v2/job_templates|fulfillment-internal-api' "${MANUAL}" | grep -vE '^[0-9]+:\s*#' | cut -d: -f1 | sort -n)"
if [[ "$(wc -l <<< "${expected}")" -lt 5 ]]; then
  echo "self-test setup error: expected at least 5 osac call lines in ${MANUAL}" >&2
  exit 2
fi
reported="$("${GUARD[@]}" --scan "${MANUAL}" | grep -oE 'osac-catalog\.yml:[0-9]+' | cut -d: -f2 | sort -n || true)"
for line in ${expected}; do
  if ! grep -qx "${line}" <<< "${reported}"; then
    echo "self-test FAIL: matcher missed osac-catalog.yml:${line}" >&2
    exit 1
  fi
done

# Self-test 2: argv forms and a comment mentioning /api/private/.
if "${GUARD[@]}" --scan "${COMMENTS}" > /dev/null; then
  :
else
  echo "self-test FAIL: a comment-only file was reported" >&2
  exit 1
fi
tmp="$(mktemp)"
trap 'rm -f -- "${tmp}"' EXIT
printf -- '- ansible.builtin.command:\n    argv:\n      - osac\n      - get\n- ansible.builtin.command:\n    argv: [osac, get]\n- ansible.builtin.shell: osac --private get x\n' > "${tmp}"
argv_hits="$("${GUARD[@]}" --scan "${tmp}" | grep -c 'pattern' || true)"
if [[ "${argv_hits}" -ne 3 ]]; then
  echo "self-test FAIL: expected 3 argv/shell hits, got ${argv_hits}" >&2
  exit 1
fi
echo "self-test ok"

# The real check.
if "${GUARD[@]}"; then
  echo "ok: CI setup path is free of osac calls"
else
  echo "FAIL: the CI setup path calls osac; move it into the manual-only tasks_from files." >&2
  exit 1
fi
