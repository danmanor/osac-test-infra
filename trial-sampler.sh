#!/bin/bash
# Trial only: every 15s, memory of the bundled PostgreSQL and TCP reachability of the
# Fedora mirror from the lab server and from a pod. Prints no secrets.
out=$1; ns=osac-infra
tcp='for ip in 38.145.32.22 38.145.32.23 38.145.32.24; do if timeout 5 bash -c "</dev/tcp/$ip/443" 2>/dev/null; then echo -n " $ip=ok"; else echo -n " $ip=FAIL"; fi; done; if timeout 5 bash -c "</dev/tcp/quay.io/443" 2>/dev/null; then echo -n " quay=ok"; else echo -n " quay=FAIL"; fi'
echo "server public address: $(curl -s -m 5 https://checkip.amazonaws.com | sed 's/\.[0-9]*$/.x/')" >> "$out"
while true; do
  mem=$(timeout 20 oc exec -n $ns deploy/postgres -c server -- bash -c 'cd /sys/fs/cgroup; echo "current=$(cat memory.current) peak=$(cat memory.peak) max=$(cat memory.max) $(tr "\n" " " < memory.events) throttled=$(grep nr_throttled cpu.stat) procs=$(cat pids.current)"' 2>&1 | tail -1 | cut -c1-300)
  pod=$(timeout 40 oc exec -n $ns deploy/postgres -c server -- bash -c "$tcp" 2>&1 | tail -1 | cut -c1-200)
  host=$(bash -c "$tcp" | tail -1)
  restarts=$(timeout 20 oc get pods -n $ns --no-headers 2>/dev/null | awk '/^postgres/{print $4}')
  echo "$(date -u +%H:%M:%S) restarts=$restarts $mem | pod:$pod | host:$host" >> "$out"
  sleep 15
done
