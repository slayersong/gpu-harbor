#!/bin/bash
set -euo pipefail
for attempt in $(seq 1 120); do
 ready=$(kubectl --context hami -n nim-models get deployments -o json | python3 -c 'import json,sys; d=json.load(sys.stdin); print(sum(x.get("status",{}).get("availableReplicas",0) for x in d["items"]))')
 if [ "$ready" = 2 ]; then
  python3 /home/horde/k8s-setup/nim-mig/validate-services.py
  exit 0
 fi
 sleep 10
done
echo "Timed out waiting for both NIM services"
exit 1
