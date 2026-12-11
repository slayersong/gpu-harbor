# 2026-12-04 Gemma 4 full-GPU experiment
The user explicitly approved temporarily removing the two MIG instances and using the whole 32GB RTX PRO 4500 for Gemma 4.
Image: nvcr.io/nim/google/gemma-4-26b-a4b-it:2.1.6
Digest: sha256:46e28865e3c6a53bd1c73c66730ea247c5e3bb50716d48ab9c9b8892dcb1f24d
NVFP4 Profile: c63ddaff4cd7307150315f24e11a9487bc223359d172cc4ee94862f7845c51c1
Container: nim-gemma4-26b; API on server 127.0.0.1:18084.
Original Qwen/Phi Deployments remain replicas=0. Their files and credentials are retained.
MIG is DISABLED. HAMi device plugin and DCGM DaemonSets are temporarily held with nodeSelector hami.io/maintenance-paused=true.
Host nvidia-persistenced, coroot-node-agent and prometheus-nvidia-gpu-exporter have been restarted after the switch.
Current exact run command: run-gemma.sh. Credentials are in credentials.json / service.private.env (0600); do not copy into shared artifacts.
Before restoring MIG, stop Gemma and inspect all GPU owners; preserve unrelated workloads. Restore original GPU DaemonSet selectors only after MIG is restored. Backups are in backups/.
Restoring two 1g.16gb instances uses this GPU's profile ID 5 and produces new MIG UUIDs; do not assume the old UUIDs remain valid.
GPU Harbor frontend label was changed from a hardcoded MIG ENABLED badge to a badge based on actual MIG inventory. It still manages only the original two Kubernetes NIM models; Gemma is currently an independent Docker service.
