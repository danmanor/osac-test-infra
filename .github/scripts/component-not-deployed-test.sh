#!/usr/bin/env bash
# Tests for component-not-deployed.sh.
set -euo pipefail

SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/component-not-deployed.sh"
WORK="$(mktemp -d)"
trap 'rm -rf -- "${WORK}"' EXIT

FAILED=0
check() {
  local expected=$1 name=$2 rc=0
  shift 2
  "${SCRIPT}" "$@" > "${WORK}/out" 2>&1 || rc=$?
  [[ "${rc}" == "${expected}" ]] || {
    echo "FAIL ${name}: exit ${rc}, expected ${expected}: $(cat "${WORK}/out")" >&2
    FAILED=1
  }
}

old="${WORK}/old" new="${WORK}/new"
mkdir -p "${old}/osac-installer/charts/osac" "${new}/osac-installer/charts/osac" "${new}/osac-notifications" "${WORK}/other"
printf 'operator:\n  notifications: {}\n' > "${old}/osac-installer/charts/osac/values.yaml"
printf 'operator: {}\nnotifications:\n  image: {}\n' > "${new}/osac-installer/charts/osac/values.yaml"
touch "${new}/osac-notifications/Containerfile"

check 0 "an older commit skips the component" "${old}" osac-notifications/Containerfile notifications.image.repository
grep -q '^::warning.*notifications.image.repository' "${WORK}/out" || { echo "FAIL: no warning" >&2; FAILED=1; }
check 1 "a commit that has it builds it" "${new}" osac-notifications/Containerfile notifications.image.repository
check 1 "a wrong path of a deployed component still fails" "${new}" moved/Containerfile notifications.image.repository
check 1 "a missing file of an older component still fails" "${old}" osac-operator/Containerfile operator.image.repository
check 1 "a repository without the chart builds it" "${WORK}/other" Containerfile notifications.image.repository

[[ "${FAILED}" == 0 ]] || exit 1
echo "component-not-deployed tests passed"
