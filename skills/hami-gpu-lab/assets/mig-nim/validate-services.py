import pathlib,json,urllib.request,urllib.error,time,subprocess
root=pathlib.Path('/home/horde/k8s-setup/nim-mig')
creds=json.loads((root/'api-keys.json').read_text())
ports=json.loads((root/'service-ports.json').read_text())
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def call(base,path,key=None,payload=None):
 headers={}
 if key: headers['Authorization']='Bearer '+key
 data=None if payload is None else json.dumps(payload).encode()
 if data: headers['Content-Type']='application/json'
 req=urllib.request.Request(base+path,data=data,headers=headers)
 try:
  with opener.open(req,timeout=180) as r:
   raw=r.read().decode()
   try: body=json.loads(raw)
   except ValueError: body=raw
   return r.status,body
 except urllib.error.HTTPError as e:
  return e.code,e.read().decode()
results=[]
for i,entry in enumerate(creds['models']):
 base='http://192.168.58.2:'+str(ports[entry['service']])
 result={'model':entry['name'],'checks':{}}
 for label,key in [('no-key',None),('wrong-key','wrong-key'),('other-model-key',creds['models'][1-i]['api_key'])]:
  code,body=call(base,'/v1/models',key)
  result['checks'][label]=code
  assert code==401,(label,entry['name'],code)
 code,body=call(base,'/v1/models',entry['api_key'])
 assert code==200,(entry['name'],code)
 assert any(x['id']==entry['name'] for x in body['data']),body
 result['checks']['own-key']=code
 code,_=call(base,'/invocations',entry['api_key'],{'inputs':'test'})
 assert code==404,code
 result['checks']['blocked-other-route']=code
 result['answers']=[]
 for prompt in ['请用中文简短回答：17乘以23等于多少？','Explain recursion in one short sentence.']:
  start=time.monotonic()
  code,body=call(base,'/v1/chat/completions',entry['api_key'],{'model':entry['name'],'messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':96})
  assert code==200,(entry['name'],code,str(body)[:1000])
  answer=body['choices'][0]['message']['content']
  assert answer and isinstance(answer,str),body
  result['answers'].append({'prompt':prompt,'answer':answer,'seconds':round(time.monotonic()-start,3),'usage':body.get('usage')})
 cmd=['kubectl','--context','hami','-n','nim-models','exec','deployment/'+entry['service'],'-c','nim','--','printenv','NVIDIA_VISIBLE_DEVICES']
 result['visible_device']=subprocess.check_output(cmd,text=True).strip()
 results.append(result)
 print(json.dumps(result,ensure_ascii=False),flush=True)
assert results[0]['visible_device']!=results[1]['visible_device'],'MIG assignments must differ'
(root/'validation.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print('ALL MODEL, AUTH AND MIG ISOLATION CHECKS PASSED',flush=True)
