import pathlib,json,secrets,subprocess,yaml
root=pathlib.Path('/home/horde/k8s-setup/nim-mig')
namespace='nim-models'
subprocess.run(['kubectl','--context','hami','create','namespace',namespace],check=True)
keys={short:'sk-nim-'+secrets.token_urlsafe(32) for short in ('qwen3-4b','phi4-mini')}
creds={'namespace':namespace,'models':[]}
docs=[]
for short,model in [('qwen3-4b','Qwen/Qwen3-4B-Instruct-2507'),('phi4-mini','microsoft/Phi-4-mini-instruct')]:
 name='nim-'+short
 key=keys[short]
 nginx=f'''
worker_processes 1;
events {{ worker_connections 512; }}
http {{
  map_hash_bucket_size 128;
  access_log off;
  map $http_authorization $authenticated {{ default 0; "Bearer {key}" 1; }}
  server {{
    listen 8080;
    client_max_body_size 4m;
    location = /healthz {{ proxy_pass http://127.0.0.1:8000/v1/health/ready; }}
    location ~ ^/v1/(models|chat/completions|completions)$ {{
      if ($authenticated = 0) {{ return 401; }}
      proxy_pass http://127.0.0.1:8000;
      proxy_http_version 1.1;
      proxy_set_header Authorization $http_authorization;
      proxy_set_header Connection "";
      proxy_buffering off;
      proxy_request_buffering off;
      proxy_read_timeout 600s;
    }}
    location / {{ return 404; }}
  }}
}}
'''
 secret={'apiVersion':'v1','kind':'Secret','metadata':{'name':name+'-auth','namespace':namespace},'type':'Opaque','stringData':{'api-key':key,'nginx.conf':nginx}}
 subprocess.run(['kubectl','--context','hami','apply','-f','-'],input=json.dumps(secret).encode(),check=True)
 env={'NIM_MODEL_PATH':'/models/'+short,'NIM_SERVED_MODEL_NAME':model,'NIM_MAX_MODEL_LEN':'4096','NIM_TENSOR_PARALLEL_SIZE':'1','NIM_PIPELINE_PARALLEL_SIZE':'1','NIM_CACHE_PATH':'/opt/nim/.cache','NIM_PASSTHROUGH_ARGS':'--gpu-memory-utilization 0.85 --max-num-seqs 2 --max-num-batched-tokens 4096 --enforce-eager','HF_HUB_OFFLINE':'1'}
 container={'name':'nim','image':'nvcr.io/nim/nvidia/vllm-model-free-nim:2.1.6','imagePullPolicy':'IfNotPresent','env':[{'name':k,'value':v} for k,v in env.items()]+[{'name':'VLLM_API_KEY','valueFrom':{'secretKeyRef':{'name':name+'-auth','key':'api-key'}}}],'ports':[{'name':'nim-internal','containerPort':8000}],'resources':{'requests':{'cpu':'1','memory':'8Gi'},'limits':{'memory':'12Gi','nvidia.com/gpu':1,'nvidia.com/gpumem':16032}},'volumeMounts':[{'name':'models','mountPath':'/models','readOnly':True},{'name':'cache','mountPath':'/opt/nim/.cache'},{'name':'shm','mountPath':'/dev/shm'}]}
 gateway={'name':'api-gateway','image':'nginx:stable-alpine','ports':[{'name':'api','containerPort':8080}],'volumeMounts':[{'name':'auth','mountPath':'/etc/nginx/nginx.conf','subPath':'nginx.conf','readOnly':True}],'resources':{'requests':{'cpu':'25m','memory':'32Mi'},'limits':{'memory':'128Mi'}},'readinessProbe':{'httpGet':{'path':'/healthz','port':'api'},'periodSeconds':10,'timeoutSeconds':5},'startupProbe':{'httpGet':{'path':'/healthz','port':'api'},'periodSeconds':10,'timeoutSeconds':5,'failureThreshold':180}}
 deployment={'apiVersion':'apps/v1','kind':'Deployment','metadata':{'name':name,'namespace':namespace},'spec':{'replicas':1,'strategy':{'type':'Recreate'},'selector':{'matchLabels':{'app':name}},'template':{'metadata':{'labels':{'app':name},'annotations':{'nvidia.com/vgpu-mode':'mig'}},'spec':{'terminationGracePeriodSeconds':60,'containers':[container,gateway],'volumes':[{'name':'models','hostPath':{'path':'/data/nim-models','type':'Directory'}},{'name':'cache','hostPath':{'path':'/data/nim-cache/'+short,'type':'DirectoryOrCreate'}},{'name':'shm','emptyDir':{'medium':'Memory','sizeLimit':'2Gi'}},{'name':'auth','secret':{'secretName':name+'-auth'}}]}}}}
 service={'apiVersion':'v1','kind':'Service','metadata':{'name':name,'namespace':namespace},'spec':{'type':'NodePort','selector':{'app':name},'ports':[{'name':'api','port':8080,'targetPort':'api'}]}}
 docs.extend([deployment,service])
 creds['models'].append({'name':model,'service':name,'api_key':key,'local_port':18001 if short=='qwen3-4b' else 18002})
(root/'deployments.yaml').write_text(yaml.safe_dump_all(docs,sort_keys=False))
p=root/'api-keys.json'
p.write_text(json.dumps(creds,indent=2))
p.chmod(0o600)
print('Prepared two model deployments; credentials saved privately.')
