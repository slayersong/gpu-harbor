import json,pathlib,subprocess,re,concurrent.futures
root=pathlib.Path('/home/horde/k8s-setup/nim-mig')
models=[('Qwen/Qwen3-4B-Instruct-2507','qwen3-4b'),('microsoft/Phi-4-mini-instruct','phi4-mini')]
metadata={}
jobs=[]
for repo,short in models:
 dest=root/'models'/short
 dest.mkdir(parents=True,exist_ok=True)
 hdr=root/(short+'-headers.txt')
 index=dest/'model.safetensors.index.json'
 subprocess.run(['curl','-fsSL','--retry','4','--connect-timeout','20','--max-time','120','-D',str(hdr),f'https://huggingface.co/{repo}/resolve/main/model.safetensors.index.json','-o',str(index)],check=True)
 revisions=re.findall(r'x-repo-commit:\s*([0-9a-f]+)',hdr.read_text(),re.I)
 if not revisions: raise RuntimeError('No pinned revision for '+repo)
 sha=revisions[-1]
 data=json.loads(index.read_text())
 metadata[short]={'repo':repo,'revision':sha,'weights_bytes':data['metadata']['total_size']}
 required=set(data['weight_map'].values())|{'config.json','tokenizer.json','tokenizer_config.json'}
 optional={'generation_config.json','special_tokens_map.json','added_tokens.json','vocab.json','merges.txt','tokenizer.model','README.md','LICENSE'}
 for name in sorted(required|optional):
  if '/' in name or '..' in name: raise RuntimeError('Unexpected model path')
  jobs.append((f'https://huggingface.co/{repo}/resolve/{sha}/{name}',dest/name,name in required))
(root/'model-metadata.json').write_text(json.dumps(metadata,indent=2))
def download(job):
 url,path,required=job
 if path.exists() and path.stat().st_size: return str(path)+' already exists'
 tmp=path.with_suffix(path.suffix+'.part')
 r=subprocess.run(['curl','-fL','--retry','5','--retry-delay','3','--connect-timeout','20','--max-time','3600',url,'-o',str(tmp)],capture_output=True)
 if r.returncode:
  if not required and b'404' in r.stderr: return str(path)+' optional absent'
  raise RuntimeError(str(path)+' '+r.stderr.decode(errors='replace')[-1200:])
 tmp.rename(path)
 return str(path)+' '+str(path.stat().st_size)
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
 for result in pool.map(download,jobs): print(result,flush=True)
print('MODEL DOWNLOADS COMPLETE',flush=True)
