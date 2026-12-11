#!/bin/bash
set -euo pipefail
root=/home/horde/k8s-setup/nim-mig
echo "Copying model checkpoints into Minikube node"
docker exec hami mkdir -p /data/nim-models
tar -C "$root/models" -cf - . | docker exec -i hami tar -C /data/nim-models -xf -
echo "Waiting for official NIM image download"
for attempt in $(seq 1 180); do
  if [ -f "$root/pull-nim.exit" ]; then break; fi
  sleep 5
done
test "$(cat "$root/pull-nim.exit")" = 0
echo "Importing official NIM image into node Docker"
docker image inspect nvcr.io/nim/nvidia/vllm-model-free-nim:2.1.6 --format '{{json .RepoDigests}}' > "$root/nim-image-digest.json"
docker save nvcr.io/nim/nvidia/vllm-model-free-nim:2.1.6 | docker exec -i hami docker load
echo "Launching two MIG-backed NIM workloads"
kubectl --context hami apply -f "$root/deployments.yaml"
