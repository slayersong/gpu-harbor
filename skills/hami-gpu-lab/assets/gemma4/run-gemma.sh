#!/bin/bash
set -euo pipefail
cd /home/horde/k8s-setup/gemma4-nim
docker run -d --name nim-gemma4-26b --gpus '"device=GPU-3c47a601-88cf-94e5-5e29-1ae442f95da9"' \
 --shm-size=2g --memory=20g \
 -p 127.0.0.1:18084:8000 \
 -v /home/horde/k8s-setup/gemma4-nim/cache:/opt/nim/.cache \
 --env-file /home/horde/k8s-setup/gemma4-nim/service.private.env \
 -e NIM_MODEL_PROFILE=c63ddaff4cd7307150315f24e11a9487bc223359d172cc4ee94862f7845c51c1 \
 -e NIM_SERVED_MODEL_NAME=google/gemma-4-26b-a4b-it \
 -e NIM_MAX_MODEL_LEN=4096 \
 -e NIM_SERVER_PORT=8000 \
 -e 'NIM_PASSTHROUGH_ARGS=--max-num-seqs 1 --max-num-batched-tokens 4096 --gpu-memory-utilization 0.92 --enforce-eager' \
 nvcr.io/nim/google/gemma-4-26b-a4b-it:2.1.6
