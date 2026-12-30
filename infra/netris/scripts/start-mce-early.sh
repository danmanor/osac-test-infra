#!/usr/bin/env bash
# Create the MultiClusterEngine as soon as osac-deps has installed its operator.
# The configure-mce hook of osac-infra creates it only after the Kafka hook and
# then waits about six minutes for it. The hook takes an existing one as it is,
# waits for it and configures it, so this is the same object, only earlier.
#
# It only saves time: when it fails, the hook creates the MultiClusterEngine.
set -euo pipefail

trap '[ $? -eq 0 ] || echo "=== The early MCE start did not complete; the configure-mce hook creates it ==="' EXIT
trap 'exit 1' TERM

until grep -q '^multicluster-engine.* Succeeded$' < <(oc get csv -n multicluster-engine --no-headers \
  --request-timeout=10s -o custom-columns=NAME:.metadata.name,PHASE:.status.phase 2>/dev/null); do
  sleep 5
done

# The admission webhook of the operator can need a few more seconds.
for attempt in 1 2 3 4 5 6; do
  oc get multiclusterengine multiclusterengine --request-timeout=10s >/dev/null 2>&1 && exit 0
  if oc create --request-timeout=30s -f - <<'EOF'; then
apiVersion: multicluster.openshift.io/v1
kind: MultiClusterEngine
metadata:
  name: multiclusterengine
spec: {}
EOF
    echo "=== Started MCE while the infrastructure charts install ==="
    exit 0
  fi
  echo "Creating the MultiClusterEngine failed (attempt ${attempt} of 6)"
  sleep 5
done
exit 1
