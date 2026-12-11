#!/usr/bin/env python3
import sys,yaml
docs=list(yaml.safe_load_all(sys.stdin))
for d in docs:
 if d and d.get('kind')=='Deployment' and d.get('metadata',{}).get('name')=='hami-monitoring-operator':
  d['metadata']['name']='hami-prometheus-operator'
yaml.safe_dump_all(docs,sys.stdout,sort_keys=False)
