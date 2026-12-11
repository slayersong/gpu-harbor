#!/bin/bash
set -euo pipefail
root=/home/horde/k8s-setup/nim-mig
tar -C "$root/models" -cf - . | docker exec -i hami tar -C /data/nim-models -xf -
python3 - <<'PY'
import pathlib,subprocess,json
root=pathlib.Path('/home/horde/k8s-setup/nim-mig/models')
for folder in ('qwen3-4b','phi4-mini'):
 index=json.loads((root/folder/'model.safetensors.index.json').read_text())
 for name in sorted(set(index['weight_map'].values())):
  expected=(root/folder/name).stat().st_size
  actual=int(subprocess.check_output(['docker','exec','hami','stat','-c','%s','/data/nim-models/'+folder+'/'+name]))
  assert actual==expected,(folder,name,expected,actual)
 print(folder,'node shard sizes verified',flush=True)
PY
kubectl --context hami -n nim-models scale deployment/nim-qwen3-4b deployment/nim-phi4-mini --replicas=1
