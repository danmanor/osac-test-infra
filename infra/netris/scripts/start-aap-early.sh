#!/usr/bin/env bash
# Create the AAP instance of the osac chart once osac-deps is installed, while
# osac-infra still installs. AAP takes about 11 minutes to start and needs only
# a storage class and the namespace from osac-infra. "make install-osac" then
# takes over the resource (--take-ownership; the AAP operator replaces Helm's
# ownership label), which is rendered from the same chart and values.
#
# It only saves time: when it fails, the osac chart creates AAP as usual.
#
# Usage: start-aap-early.sh <osac-installer dir> <namespace> <helm values arguments...>
set -euo pipefail

cd "$1"
namespace=$2
shift 2

trap '[ $? -eq 0 ] || echo "=== The early AAP start did not complete; the osac chart creates or takes over AAP ==="' EXIT
trap 'exit 1' TERM

# osac-infra owns the namespace: creating it here would make that install fail.
until helm status osac-deps -n osac-deps 2>/dev/null | grep -q '^STATUS: deployed$' &&
  oc get storageclass -o name 2>/dev/null | grep -q . &&
  oc get namespace "$namespace" >/dev/null 2>&1; do
  sleep 5
done

# The chart requires these values, but the AAP resource does not use them.
manifest=$(helm template osac charts/osac -n "$namespace" "$@" \
  --set service.externalHostname=unused --set service.internalHostname=unused \
  --set ui.externalHostname=unused --set ui.auth.oidcIssuerURL=unused \
  --set global.clusterDomain=unused \
  --show-only charts/aap/templates/aap.yaml)

oc create -f - <<< "$manifest"
echo "=== Started AAP while osac-infra installs ==="
