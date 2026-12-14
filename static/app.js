'use strict';
const nodeById=id=>fleetState.nodes.find(n=>n.id===id);
const fleetCards=()=>fleetState.nodes.flatMap(n=>n.gpus.map(g=>({node:n,gpu:g,key:n.id+'/'+g.uuid})));
function nodes(){
 return heading('CONNECTED SERVERS','服务器节点','一个后台连接多台服务器；GPU管理和模型推理由各节点在本机执行。','<button class="secondary" data-action="fleet-guide">接入服务器 / Docker NIM</button>')+
 (fleetState.nodes.length?'<div class="model-grid">'+fleetState.nodes.map(n=>panel(n.name,n.id,`<div class="node-summary">${tag(n.online?'在线':'离线',n.online?'':'danger')}<p>连接方式：${esc(n.transport==='ssh'?'SSH 加密连接':'后台本机')}</p><p>${n.gpus.length} 张 GPU · ${n.resources.length} 个整卡/MIG资源 · ${n.services.length} 个服务</p><p>主机可用内存 ${gb(n.host_memory_available)} / ${gb(n.host_memory_total)} GiB</p><p>MIG组件：${n.mig_available?'已连接，变更仍需维护授权':'未连接，仅查看'}</p>${n.error?'<div class="notice warning">'+esc(n.error)+'；展示的是最后已知信息。</div>':''}<button class="secondary" data-node-filter="${esc(n.id)}">查看该节点 GPU</button><details><summary>已接入的 NIM / 模型服务</summary>${n.services.map(r=>`<div class="service-row"><strong>${esc(r.name)}</strong>${pill(r)}<button class="text-button" data-action="fleet-service" data-node="${esc(n.id)}" data-id="${esc(r.id)}" data-operation="${r.running?'stop':'start'}" ${!n.online||!(r.running?r.allow_stop:r.allow_start)||(!r.running&&r.can_start===false)?'disabled':''}>${r.running?'暂停':'启动'}</button></div>`).join('')}</details></div>`)).join('')+'</div>':empty('尚未登记服务器','点击“接入服务器 / Docker NIM”查看连接步骤。'));
}
function overview(){
 const online=fleetState.nodes.filter(n=>n.online),cards=online.flatMap(n=>n.gpus),pools=fleetState.models||[];
 const total=cards.reduce((s,g)=>s+(g.memory_total_mib||0),0),used=cards.reduce((s,g)=>s+(g.memory_used_mib||0),0);
 const summaries=[['在线服务器',online.length+'/'+fleetState.nodes.length],['物理 GPU',cards.length],['已就绪副本',pools.reduce((s,m)=>s+m.replicas.filter(r=>r.state==='ready').length,0)],['今日调用',data.stats.total]];
 return heading('FLEET OVERVIEW','多节点算力总览','汇总已连接节点的实时资源，以及统一网关的用户调用。','<button class="secondary" data-action="refresh">刷新状态</button>')+
 '<div class="stats-grid">'+summaries.map(x=>'<div class="stat"><div class="stat-label">'+x[0]+'</div><div class="stat-value">'+esc(x[1])+'</div></div>').join('')+'</div>'+
 panel('资源池','GPU',`<div class="node-summary"><p>在线节点显存已用 ${num(used/1024,2)} / ${num(total/1024,1)} GiB · ${online.flatMap(n=>n.gpus.flatMap(g=>g.migs||[])).length} 个 MIG 实例</p><p>模型副本可分布在不同显卡和节点；一次推理由一个副本处理，不跨卡合并显存。</p><a class="text-button" href="#resources">查看资源与批量 MIG 操作 ↗</a></div>`)+
 panel('服务器状态','NODES','<div class="node-summary">'+fleetState.nodes.map(n=>'<p>'+esc(n.name)+' · '+(n.online?'在线':'离线（最后已知状态）')+' · '+n.gpus.length+' 张 GPU</p>').join('')+'</div>');
}
const allocationNames={allocated:'运行中已分配',released:'已释放配额',blocked:'外部 / 未知占用',free:'可分配',unknown:'状态待确认',invalid_binding:'绑定已失效',conflict:'资源冲突',unbound:'未识别GPU绑定'};
function allocationBadge(value){return tag(allocationNames[value]||'待确认',value==='free'||value==='released'?'':value==='allocated'?'neutral':'warning')}
function availableResource(r){return r.allocation_state?r.allocation_state==='free':!r.services.length}
function serviceNames(node,ids){return ids.map(id=>node.services.find(s=>s.id===id)?.name||id).join('、')}
function resources(){
 const cards=fleetCards().filter(x=>selectedFleetNode==='all'||x.node.id===selectedFleetNode);
 return heading('MULTI-NODE GPU POOL','GPU 资源池','实际显存来自驱动采样；资源配额表示正在运行的模型分配，两者分开统计。',`<button class="primary" data-action="fleet-mig" ${selectedGpus.size?'':'disabled'}>批量 MIG 操作（${selectedGpus.size}）</button>`)+
 `<div class="gpu-operations"><label>服务器<select id="fleet-node-filter"><option value="all">全部服务器</option>${fleetState.nodes.map(n=>`<option value="${esc(n.id)}" ${selectedFleetNode===n.id?'selected':''}>${esc(n.name)}${n.online?'':'（离线）'}</option>`).join('')}</select></label><button class="secondary" data-action="fleet-replicas">给模型分配整卡 / MIG 副本</button></div>`+
 '<div class="notice">模型暂停后释放资源配额，原设备绑定仅保留为下次启动目标。资源被其他模型使用时，原模型不能直接启动；启动和新分配都会重新检查。实际显存仍以驱动采样为准。</div>'+
 (cards.length?'<div class="gpu-inventory">'+cards.map(({node:n,gpu:g,key})=>{
  const units=n.resources.filter(r=>r.gpu_uuid===g.uuid),active=units.filter(r=>r.services.length),free=units.filter(availableResource),blocked=units.filter(r=>r.blockers?.length),inactive=[...new Set(units.flatMap(r=>r.inactive_bindings||[]))];
  return panel(n.name+' / GPU '+g.index,n.id,
   `<div class="gpu-operations"><label class="checkbox"><input type="checkbox" data-gpu-target="${esc(key)}" ${selectedGpus.has(key)?'checked':''} ${!n.online||!g.supported?'disabled':''}>选择此卡</label>${tag(n.online?'在线':'离线',n.online?'':'danger')}</div>`+
   gpuCard(g)+`<div class="node-summary"><p><strong>当前布局：</strong>${esc(migCurrentLabel(g))}</p><p>MIG维护权限：${g.policy?.allow_changes&&g.policy?.maintenance?'已开放，操作前需确认':'未开放'}</p>${g.device_holders?.length?'<p class="inline-note">设备句柄占用：'+g.device_holders.map(h=>esc(h.name)+' (PID '+esc(h.pid)+')').join('、')+'。预览会区分可暂停模型与其他进程。</p>':''}<strong>资源配额：${active.length} 运行中已分配 / ${free.length} 可分配 / ${blocked.length} 外部或未知占用</strong><p>暂停模型保留绑定：${inactive.length} 个（不占配额）</p><p class="inline-note">配额按整卡或MIG实例计算，不等于实际使用了多少显存。</p></div>`+
   '<div class="allocation-list">'+units.map(r=>`<div class="allocation-row"><div class="gpu-operations"><strong>${r.kind==='mig'?esc(r.profile):'整卡配额'} · ${num(r.memory_mib/1024,2)} GiB</strong>${allocationBadge(r.allocation_state||(!r.services.length?'free':'allocated'))}</div><div class="node-summary"><div class="serial">${esc(r.id)}</div><p>当前分配：${esc(serviceNames(n,r.services)||'无')}</p>${r.inactive_bindings?.length?'<p>暂停绑定：'+esc(serviceNames(n,r.inactive_bindings))+'（配额已释放）</p>':''}${r.visible_containers?.length?'<p class="inline-note">仅设备可见、未发现该卡GPU进程：'+esc(r.visible_containers.join('、'))+'</p>':''}${r.blockers?.length?'<p class="danger-text">'+esc(r.blockers.join('；'))+'</p>':''}</div></div>`).join('')+'</div>');
 }).join('')+'</div>':empty('没有可展示的 GPU','请先在“服务器节点”接入节点。'));
}
function models(){
 const pools=fleetState.models||[];
 return heading('MODEL REPLICAS','模型与资源分配','同一模型可以有多个NIM副本，每个副本绑定一个整卡或MIG资源，并共用模型别名和API授权。','<button class="primary" data-action="cnd-deploy">从国内镜像源部署NIM</button><button class="secondary" data-action="fleet-replicas">部署已有模型副本</button>')+
 (pools.length?pools.map(m=>panel(m.name,m.id,`<div class="node-summary"><p>客户端 Model：<code>${esc(m.served_name)}</code> · ${m.replicas.filter(r=>r.state==='ready').length} / ${m.replicas.length} 副本就绪</p>${m.error?'<p class="danger-text">'+esc(m.error)+'</p>':''}<button class="secondary" data-action="fleet-replicas" data-id="${esc(m.name)}">增加副本并选择 GPU / MIG</button></div><div class="table-scroll"><table><thead><tr><th>服务器 / 容器</th><th>保留的设备绑定</th><th>资源配额</th><th>模型状态</th><th>操作</th></tr></thead><tbody>${m.replicas.map(r=>`<tr><td>${esc(nodeById(r.node_id)?.name||r.node_id)}<small>${esc(r.container)}</small></td><td class="serial">${r.gpu_refs.map(esc).join('<br>')||'未识别设备约束'}</td><td>${allocationBadge(r.allocation_state||(r.running?'allocated':'released'))}${!r.running&&r.start_block_reason?'<small class="danger-text">'+esc(r.start_block_reason)+'</small>':''}</td><td>${pill(r)}</td><td><button class="text-button" data-action="fleet-service" data-node="${esc(r.node_id)}" data-id="${esc(r.id)}" data-operation="${r.running?'stop':'start'}" ${!nodeById(r.node_id)?.online||!(r.running?r.allow_stop:r.allow_start)||(!r.running&&r.can_start===false)?'disabled':''}>${r.running?'暂停服务':'启动服务'}</button></td></tr>`).join('')}</tbody></table></div>`)).join(''):empty('尚未接入 Docker NIM','先登记现有NIM容器和模型别名，再为同一模型增加副本。'))+
 '<div class="notice">新增副本会使用目标节点已有的NIM模板、镜像与模型挂载，不自动跨节点下载镜像/复制权重。显存、主机内存或模板不匹配时会拒绝。服务“已启动”不代表模型已就绪。</div>'+
 '<button class="text-button" data-action="fleet-guide">接入已有 Docker NIM 的方法</button>';
}
const cndSources={lichan:'丽蟾云',tgcr:'Turing GPU Cloud',turingcm:'图灵模镜'};
function cndDeployDialog(){
 const eligible=fleetState.nodes.filter(n=>n.online&&n.cnd_available);
 const nodeOptions=eligible.map(n=>`<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('');
 openModal('从国内镜像源部署NIM',`<p><a href="/guide/nim-china-deployment" target="_blank" rel="noopener">部署与仓库认证说明 ↗</a></p>
  ${eligible.length?`<form id="cnd-search">
   <label>部署节点<select name="node_id">${nodeOptions}</select></label>
   <label>镜像源<select name="source">${Object.entries(cndSources).map(([id,name])=>`<option value="${id}">${name}${id==='turingcm'?'（需登录）':''}</option>`).join('')}</select></label>
   <details id="cnd-registry-auth" class="notice" hidden>
    <summary>查看节点登录命令</summary>
    <p>用部署用户 SSH 登录 <strong id="cnd-login-node"></strong>，执行下面的命令，输入图灵模镜的仓库凭据。</p>
    <input id="cnd-login-command" aria-label="Docker 登录命令" readonly value="docker login resource.turingcm.com">
    <button class="secondary" type="button" id="cnd-copy-login">复制命令</button>
    <span id="cnd-copy-status" role="status"></span>
   </details>
   <label>搜索模型<input name="query" maxlength="120" placeholder="例如 Qwen、Gemma"></label>
   <label class="checkbox"><input type="checkbox" name="include_other_regions">同时查看全球标签（可能受分发限制）</label>
   <p class="form-error" role="alert"></p><button class="secondary" type="submit">搜索模型</button></form>
   <div id="cnd-results"></div>`:'<p class="notice">当前没有开启国内 NIM 部署的在线节点。</p>'}
  <h3>最近部署任务</h3><div id="cnd-jobs" aria-live="polite">读取中…</div>`);
 const root=$('#cnd-jobs');
 const statuses={pulling:'下载中',starting:'启动中',started:'已登记',failed:'失败',interrupted:'已中断'};
 async function poll(){
  try{
   const {jobs}=await api('/api/fleet/cnd/jobs');
   if(!root.isConnected)return;
   root.innerHTML=jobs.length?jobs.map(j=>`<p><strong>${esc(j.alias)}</strong> · ${esc(cndSources[j.source])} · ${esc(statuses[j.status]||j.status)}<br>${esc(j.detail)}${j.container?'<br><code>'+esc(j.container)+'</code>':''}</p>`).join(''):'<p>暂无部署任务。</p>';
   if(jobs.some(j=>j.status==='started'))await refresh();
  }catch(error){if(root.isConnected)root.textContent=error.message}
  if(root.isConnected)setTimeout(poll,3000);
 }
 poll();
 const form=$('#cnd-search');
 if(!form)return;
 const results=$('#cnd-results');
 const source=$('[name=source]',form);
 const registryAuth=$('#cnd-registry-auth',form);
 const nodeSelect=$('[name=node_id]',form);
 const loginCommand=$('#cnd-login-command',form);
 const copyStatus=$('#cnd-copy-status',form);
 function updateRegistryLogin(){
  registryAuth.hidden=source.value!=='turingcm';
  if(registryAuth.hidden)registryAuth.open=false;
  $('#cnd-login-node',form).textContent=nodeSelect.selectedOptions[0]?.textContent||nodeSelect.value;
  copyStatus.textContent='';
 }
 source.addEventListener('change',updateRegistryLogin);
 nodeSelect.addEventListener('change',updateRegistryLogin);
 updateRegistryLogin();
 $('#cnd-copy-login',form).onclick=async()=>{
  try{
   await navigator.clipboard.writeText(loginCommand.value);
   copyStatus.textContent='已复制';
  }catch{
   loginCommand.focus();
   loginCommand.select();
   copyStatus.textContent='已选中命令，请按 Ctrl+C 复制';
  }
 };
 let revision=0;
 form.addEventListener('input',()=>{revision++;results.replaceChildren();$('.form-error',form).textContent=''});
 form.onsubmit=e=>{
  e.preventDefault();
  const requestRevision=++revision;
  const params=Object.fromEntries(new FormData(form));
  params.include_other_regions=!!params.include_other_regions;
  results.replaceChildren();$('.form-error',form).textContent='';
  busy($('[type=submit]',form),async()=>{
   const result=await post('/api/fleet/cnd/search',params);
   if(!form.isConnected||revision!==requestRevision)return;
   renderCndResults(results,params,result);
  });
 };
}
function renderCndResults(root,params,result){
 const {models,truncated}=result;
 if(!models.length){root.innerHTML='<p class="notice">该镜像源没有返回匹配结果。可修改关键词、切换镜像源或查询全球标签。</p>';return}
 const node=nodeById(params.node_id);
 const free=(node?.resources||[]).filter(r=>availableResource(r)&&r.memory_mib);
 root.innerHTML=`<form id="cnd-deploy-form"><label>模型<select name="model" required>
  <option value="">请选择模型</option>${models.map((m,i)=>`<option value="${i}" ${m.two_node?'disabled':''}>${esc(m.model)} · ${esc(m.region||'区域未标注')}${m.two_node?'（需双节点）':''}</option>`).join('')}</select></label>
  ${truncated?'<p>请缩小关键词以查找其他模型。</p>':''}
  <p id="cnd-image" class="serial"></p><button class="secondary" type="button" id="cnd-check" disabled>检查匿名访问</button><p id="cnd-access" role="status"></p>
  <label>GPU / MIG<select name="resource_id" required><option value="">请选择设备</option>${free.map(r=>`<option value="${esc(r.id)}">${esc(node.gpus.find(g=>g.uuid===r.gpu_uuid)?.name||r.gpu_uuid)} / ${esc(r.profile||'整卡')} · ${num(r.memory_mib/1024,2)} GiB</option>`).join('')}</select></label>
  ${free.length?'':'<p class="notice">该节点当前没有可分配资源。</p>'}
  <label>模型别名<input name="alias" required maxlength="48" pattern="[a-z](?:[a-z0-9]|-){0,47}" placeholder="供 ComfyUI 调用"></label>
  <p class="inline-note">目录未提供统一的显存或 MIG 兼容数据，是否可用取决于镜像内的推理配置。镜像访问受限时，请查看上方本地认证说明。</p>
  <p class="form-error" role="alert"></p><button class="primary" type="submit" ${free.length?'':'disabled'}>下载并部署</button></form>`;
 const form=$('#cnd-deploy-form',root),select=$('[name=model]',form),alias=$('[name=alias]',form),check=$('#cnd-check',form),status=$('#cnd-access',form);
 select.onchange=()=>{
  const model=select.value===''?null:models[Number(select.value)];
  $('#cnd-image',root).textContent=model?.image||'';
  check.disabled=!model;status.textContent='';
  alias.value=model?('nim-'+model.model.toLowerCase().replace(/[^a-z0-9]+/g,'-')).slice(0,48).replace(/-+$/,''):'';
 };
 check.onclick=async()=>{
  const selection=select.value,model=models[Number(selection)];
  check.disabled=true;status.textContent='正在查询镜像标签…';
  const messages={public:'可匿名读取镜像清单。下载和启动仍以部署结果为准。',
   denied:'匿名访问被拒绝。请核对账号权限和标签。',
   region:'仓库返回分发区域限制。',
   missing:'未找到镜像标签。仓库也可能对匿名用户隐藏了标签。',
   unreachable:'仓库网络不可达或无有效响应，暂无法判断认证要求。'};
  try{
   const result=await post('/api/fleet/cnd/access',{...params,model:model.model,image:model.image});
   if(select.value===selection)status.textContent=messages[result.status]||messages.unreachable;
  }catch(error){if(select.value===selection)status.textContent=error.message}
  finally{if(select.value===selection)check.disabled=false}
 };
 form.onsubmit=e=>{
  e.preventDefault();
  const fields=Object.fromEntries(new FormData(form));
  const model=fields.model===''?null:models[Number(fields.model)];
  if(!model||model.two_node)return;
  busy($('[type=submit]',form),async()=>{
   await post('/api/fleet/cnd/jobs',{...params,alias:fields.alias,resource_id:fields.resource_id,model:model.model,image:model.image});
   if(form.isConnected)root.innerHTML='<p class="notice">部署已提交，进度见下方任务列表。</p>';
  });
 };
}
function fleetGuide(){
 openModal('接入服务器与现有 Docker NIM',`<p>每个节点安装普通用户worker，登记允许管理的容器、模型别名和可创建副本的模板。后台通过专用SSH身份连接远端；私钥和上游Key不会发送到浏览器。</p><p>无需把现有Docker NIM迁入K8s。MIG硬件操作仍由节点本机受保护的组件执行；模板创建、容器启停分别由节点策略授权。</p><p><a href="/guide/multi-node-model-pool" target="_blank" rel="noopener">打开完整节点接入、模板与权限说明 ↗</a></p>`);
}
// Driver-reported profile capacity and placements, never a VRAM division estimate.
function migCountsFit(profiles,counts){
 const selected=[];
 for(const p of profiles){const count=counts[p.id]||0;if(!Number.isInteger(count)||count<0||count>p.max_instances)return false;for(let i=0;i<count;i++)selected.push(p)}
 if(selected.length>16)return false;
 selected.sort((a,b)=>b.size-a.size);
 function place(i,used){if(i===selected.length)return true;const p=selected[i];if(!Array.isArray(p.starts)||!Number.isInteger(p.size)||p.size<1)return false;return p.starts.some(start=>{const slots=Array.from({length:p.size},(_,j)=>start+j);return slots.every(x=>!used.has(x))&&place(i+1,new Set([...used,...slots]))})}
 return place(0,new Set());
}
function sameMigLayout(card,mode,ids=[]){
 if(card.mode!==card.pending_mode)return false;
 if(mode==='full')return card.mode==='Disabled';
 if(mode==='clear')return card.mode==='Enabled'&&!(card.migs||[]).length;
 const byId=new Map((card.profiles||[]).map(p=>[p.id,p.name]));
 return mode==='partition'&&ids.length>0&&card.mode==='Enabled'&&ids.every(id=>byId.has(id))&&JSON.stringify(ids.map(id=>byId.get(id)).sort())===JSON.stringify((card.migs||[]).map(m=>m.profile).sort());
}
function migCurrentLabel(card){
 if(card.mode!==card.pending_mode)return '模式变更待生效（'+card.mode+' → '+card.pending_mode+'）';
 if(card.mode==='Disabled')return '整卡模式（MIG 已关闭）';
 if(card.mode!=='Enabled')return 'MIG状态不可用';
 if(!(card.migs||[]).length)return 'MIG 已开启，暂无实例';
 const counts={};for(const m of card.migs)counts[m.profile]=(counts[m.profile]||0)+1;
 return 'MIG 已开启：'+Object.entries(counts).map(([name,n])=>n+' × '+name).join(' + ');
}
function migLayoutChoices(card){
 const profiles=card.profiles||[],result=[];
 function enumerate(i,counts,ids){
  if(i===profiles.length){if(ids.length&&!sameMigLayout(card,'partition',ids))result.push({ids:[...ids],label:ids.length+' 个 MIG · '+profiles.filter(p=>counts[p.id]).map(p=>counts[p.id]+' × '+p.name+'（每份 '+num(p.memory_gib,2)+' GiB）').join(' + ')});return}
  const p=profiles[i];for(let n=0;n<=p.max_instances&&ids.length+n<=16;n++){const next={...counts,[p.id]:n};if(migCountsFit(profiles,next))enumerate(i+1,next,[...ids,...Array(n).fill(p.id)])}
 }
 enumerate(0,{},[]);return result.sort((a,b)=>a.ids.length-b.ids.length||a.label.localeCompare(b.label));
}
function migTargetModes(card){
 if(!['Enabled','Disabled'].includes(card.mode)||card.mode!==card.pending_mode)return [];
 return [...(migLayoutChoices(card).length?['partition']:[]),...(!sameMigLayout(card,'full')?['full']:[]),...(card.mode==='Enabled'&&!sameMigLayout(card,'clear')?['clear']:[])];
}
function migModeOptions(card){
 const names={partition:'切割 / 调整 MIG 布局',full:'合并为整卡（关闭 MIG）',clear:'释放全部实例（保留 MIG 模式）'},modes=migTargetModes(card);
 return modes.length?modes.map(mode=>`<option value="${mode}">${names[mode]}</option>`).join(''):'<option value="">当前没有可执行的变更</option>';
}
function migQuantityFields(card,prefix){
 return `<div class="mig-quantities" data-mig-quantities><p class="inline-note">方案根据此卡驱动报告的规格、数量上限和可用布局生成；当前布局不列入目标方案。</p><label>目标分区方案<select name="${prefix}layout"><option value="">请选择目标份数与规格</option>${migLayoutChoices(card).map(c=>`<option value="${c.ids.join(',')}">${esc(c.label)}</option>`).join('')}</select></label><p class="mig-selection-summary" aria-live="polite"></p></div>`;
}
function selectedMigProfiles(card,prefix,scope){
 const raw=$(`[name="${prefix}layout"]`,scope).value;
 const choice=migLayoutChoices(card).find(c=>c.ids.join(',')===raw);
 if(!choice)throw Error('请选择不同于当前布局的目标方案');return choice.ids;
}
function updateMigSubmit(form){
 const groups=[...form.querySelectorAll('[data-mig-quantities]')];
 $('button[type=submit]',form).disabled=groups.some(g=>g.dataset.ready!=='true');
}
function wireMigQuantity(form,card,prefix,scope=form,mode=null){
 const group=$('[data-mig-quantities]',scope),field=$(`[name="${prefix}layout"]`,group);
 function update(){
  const target=mode?mode.value:'partition';group.hidden=target!=='partition';field.disabled=group.hidden;
  const choice=migLayoutChoices(card).find(c=>c.ids.join(',')===field.value);
  group.dataset.ready=String(target==='partition'?!!choice:migTargetModes(card).includes(target));
  $('.mig-selection-summary',group).textContent=choice?'将创建 '+choice.label:'请选择与当前不同的目标方案';updateMigSubmit(form);
 }
 group.addEventListener('change',update);if(mode)mode.addEventListener('change',update);update();
}
function fleetMigDialog(){
 const selected=fleetCards().filter(x=>selectedGpus.has(x.key));
 if(!selected.length){toast('请先选择GPU');return}
 if(selected.some(x=>!x.node.online)){toast('所选节点离线，不能变更');return}
 openModal('批量切割 / 重建 / 恢复整卡',`<form id="fleet-mig-form"><div class="notice warning">每张卡可选择不同方案。预览将检查节点维护授权，并列出要暂停的NIM和模型服务；执行后不会自动恢复旧MIG UUID绑定。</div>${selected.map((x,i)=>`<fieldset><legend>${esc(x.node.name)} / GPU ${x.gpu.index}</legend><p class="serial">${esc(x.gpu.uuid)}</p><p><strong>当前状态：</strong>${esc(migCurrentLabel(x.gpu))}</p><label>目标操作<select name="mode-${i}">${migModeOptions(x.gpu)}</select></label>${migQuantityFields(x.gpu,'p-'+i+'-')}</fieldset>`).join('')}<p class="form-error"></p><button class="primary" type="submit">检查依赖并预览暂停确认</button></form>`);
 const form=$('#fleet-mig-form');selected.forEach((x,i)=>wireMigQuantity(form,x.gpu,'p-'+i+'-',form.querySelectorAll('fieldset')[i],$(`[name="mode-${i}"]`,form)));form.onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',form),async()=>{const f=new FormData(form);const operations=selected.map((x,i)=>{const mode=f.get('mode-'+i),profiles=mode==='partition'?selectedMigProfiles(x.gpu,'p-'+i+'-',form):[];if(!migTargetModes(x.gpu).includes(mode))throw Error('当前状态无需此操作');return {node_id:x.node.id,gpu_uuid:x.gpu.uuid,mode,profiles}});await previewFleet({kind:'mig_batch',operations})})};
}
function replicaDialog(alias=''){
 const templates=fleetState.nodes.filter(n=>n.online).flatMap(n=>n.templates.filter(t=>t.allow_create&&t.alias).map(t=>({node:n,template:t})));
 const aliases=[...new Set(templates.map(x=>x.template.alias))];if(!aliases.length){toast('没有已授权创建副本的节点模板，请先配置模板');fleetGuide();return}
 alias=aliases.includes(alias)?alias:aliases[0];
 const candidates=fleetState.nodes.filter(n=>n.online).flatMap(n=>n.resources.filter(availableResource).map(r=>({node:n,resource:r,templates:templates.filter(t=>t.node.id===n.id&&t.template.alias===alias&&r.memory_mib>=t.template.min_memory_mib&&(t.template.resource_kinds||[]).includes(r.kind)&&(t.template.gpu_products||[]).includes(n.gpus.find(g=>g.uuid===r.gpu_uuid)?.name))}))).filter(x=>x.templates.length);
 openModal('给模型分配资源 / 新增副本',`<form id="replica-form"><label>模型别名<select id="replica-alias">${aliases.map(a=>`<option ${a===alias?'selected':''}>${esc(a)}</option>`).join('')}</select></label><p>每选一个资源，启动一个独立NIM副本；可以选择不同显卡、不同节点的MIG实例或整卡。共用模型名 ${esc(alias)}，由网关分配请求。暂停的模型已释放配额，保留绑定不会阻止新分配。</p>${candidates.length?candidates.map((x,i)=>`<fieldset><label class="checkbox"><input type="checkbox" name="resource" value="${i}">${esc(x.node.name)} / ${x.resource.kind==='mig'?esc(x.resource.profile):'整卡'} · ${num(x.resource.memory_mib/1024,2)} GiB</label><p class="serial">${esc(x.resource.id)}</p>${x.resource.inactive_bindings?.length?'<p class="inline-note">暂停绑定已释放：'+esc(serviceNames(x.node,x.resource.inactive_bindings))+'</p>':''}<select name="template-${i}">${x.templates.map(t=>`<option value="${esc(t.template.id)}">${esc(t.template.name)}</option>`).join('')}</select></fieldset>`).join(''):'<div class="notice warning">没有符合模板显存/硬件要求的可分配资源。暂停绑定不占配额；请到GPU资源页查看运行中分配、外部占用或未知进程的具体原因。</div>'}<p class="form-error"></p><button class="primary" type="submit" ${candidates.length?'':'disabled'}>预览副本分配</button></form>`);
 $('#replica-alias').onchange=e=>replicaDialog(e.target.value);
 const form=$('#replica-form');form.onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',form),async()=>{const f=new FormData(form);const allocations=f.getAll('resource').map(i=>({node_id:candidates[Number(i)].node.id,resource_id:candidates[Number(i)].resource.id,template_id:f.get('template-'+i)}));if(!allocations.length)throw Error('请至少选择一个资源');await previewFleet({kind:'replicas',allocations})})};
}
async function previewFleet(request){
 const plan=await post('/api/fleet/plans',request);
 const lifecycle=request.kind==='lifecycle', stopping=lifecycle&&request.action==='stop';
 const title=lifecycle?(stopping?'确认暂停服务？':'确认启动服务？'):request.kind==='mig_batch'?'确认 GPU 变更？':'确认部署模型副本？';
 const label=lifecycle?(stopping?'确认暂停':'确认启动'):request.kind==='mig_batch'?(plan.affected_services.length?'确认暂停并变更':'确认变更'):'确认部署';
 const message=lifecycle?(stopping?'暂停后，正在处理的请求可能中断。之后可在模型页面重新启动。':'启动后需要等待模型加载完成，才可提供推理服务。'):request.kind==='mig_batch'?(plan.affected_services.length?'将先暂停下面列出的服务，再变更所选 GPU。':'当前未发现需要暂停的已接入模型服务。确认后变更所选 GPU。')+' 原 MIG UUID 会改变，服务不会自动重启；失败时可能只完成部分操作。':'将在选定资源上创建模型副本，启动后需等待实际就绪。';
 const targets=lifecycle?`<p><strong>${esc(nodeById(request.node_id)?.name||request.node_id)}</strong></p><p>${esc(plan.tasks[0]?.container||request.service_id)}</p>`:'<ul class="confirmation-targets">'+plan.targets.map(t=>'<li class="serial">'+esc(t)+'</li>').join('')+'</ul>';
 const affected=!lifecycle&&plan.affected_services.length?'<h3>同时暂停的服务</h3><ul>'+plan.affected_services.map(service=>`<li>${esc(service.node_id)} / ${esc(service.name)}${service.gpu_refs?.length?'<small class="serial">'+service.gpu_refs.map(esc).join(' · ')+'</small>':''}</li>`).join('')+'</ul>':'';
 openModal(title,`<div id="fleet-confirm-form">${targets}<p>${esc(message)}</p>${affected}<p class="form-error" role="alert"></p><div class="modal-footer"><button type="button" class="secondary" data-action="close">取消</button><button type="button" id="fleet-confirm-execute" class="${stopping||request.kind==='mig_batch'?'danger-button':'primary'}">${label}</button></div></div>`);
 $('#fleet-confirm-execute').onclick=e=>busy(e.target,async()=>{
  const result=await post('/api/fleet/plans/'+encodeURIComponent(plan.plan_id)+'/execute',{targets:plan.targets,stop_services:plan.affected_services.length>0,confirmation:'确认变更'});
  selectedGpus.clear();
  if(lifecycle&&result.ok){closeModal();await refresh();toast(stopping?'服务已暂停':'服务已启动，请等待模型就绪');return}
  openModal(result.ok?'操作已提交':'操作未完全完成','<p>'+esc(result.message)+'</p><pre>'+esc(JSON.stringify(result.results,null,2))+'</pre>');await refresh();
 });
}
document.addEventListener('change',e=>{
 if(e.target.id==='fleet-node-filter'){selectedFleetNode=e.target.value;render()}
 if(e.target.dataset.gpuTarget){if(e.target.checked)selectedGpus.add(e.target.dataset.gpuTarget);else selectedGpus.delete(e.target.dataset.gpuTarget);render()}
});
document.addEventListener('click',e=>{const b=e.target.closest('[data-node-filter]');if(b){selectedFleetNode=b.dataset.nodeFilter;location.hash='resources';if(data)render()}});
function passwordForm(){
 return `<form class="password-form"><label>当前密码<input name="current_password" type="password" autocomplete="current-password" maxlength="256" required></label><label>新密码<input name="new_password" type="password" autocomplete="new-password" minlength="6" maxlength="128" required></label><label>确认新密码<input name="confirm_password" type="password" autocomplete="new-password" minlength="6" maxlength="128" required></label><p class="inline-note">6～128 个字符，不能与当前密码相同，首尾不能有空白。修改后所有管理会话退出，模型和 ComfyUI API Key 保留。</p><p class="form-error" role="alert"></p><button class="primary" type="submit">修改密码并重新登录</button></form>`;
}
function wirePasswordForm(root){
 const form=$('.password-form',root);
 form.onsubmit=async e=>{e.preventDefault();const button=$('button[type=submit]',form),error=$('.form-error',form);error.textContent='';const values=Object.fromEntries(new FormData(form));if(values.new_password!==values.confirm_password){error.textContent='两次输入的新密码不一致';return}button.disabled=true;try{const result=await post('/api/password',values);form.reset();showLogin();toast(result.bootstrap_file_removed?'密码已修改，请使用新密码登录':'密码已修改；旧初始密码文件未能清理，请通过 SSH 检查权限',!result.bootstrap_file_removed)}catch(e){error.textContent=e.message}finally{button.disabled=false}};
}
function showPasswordRequired(){
 mustChangePassword=true;data=null;$('#login-screen').hidden=true;$('#workspace').hidden=true;modal.close();$('#password-screen').hidden=false;
 const root=$('#required-password-form');if(!root.querySelector('form')){root.innerHTML=passwordForm();wirePasswordForm(root)}
}
function renderSecurity(){
 $('#crumb').textContent='账号与安全';document.querySelectorAll('[data-page]').forEach(el=>el.classList.toggle('active',el.dataset.page==='security'));
 if($('#security-password-form'))return;
 content.innerHTML=heading('ACCOUNT SECURITY','账号与安全','管理员密码只用于后台登录，与 ComfyUI 的 API Key 独立。')+panel('修改管理员密码','01','<div id="security-password-form" class="security-form-wrap">'+passwordForm()+'</div>')+'<button class="text-button" data-action="forgot-password">查看忘记密码恢复流程</button>';
 wirePasswordForm($('#security-password-form'));
}
function forgotPassword(){
 openModal('通过 SSH 恢复管理员密码',`<p>请由有服务器权限的管理员通过 SSH 登录，并使用服务实际的 CONSOLE_DATA 目录运行恢复工具。密码在终端隐藏输入，网页不会显示或发送新密码。</p><p>当前 horde 实验服务器：</p><pre>cd /home/horde/k8s-setup/gpu-console/app\n../venv/bin/python -m gpuconsole.admin --data-dir ../data reset-admin-password</pre><p>新机器按默认安装脚本部署：</p><pre>cd ~/apps/gpu-harbor\n.venv/bin/python -m gpuconsole.admin --data-dir ./data reset-admin-password</pre><p class="inline-note">不同安装的路径可能不同，请先核对 systemctl cat gpu-harbor.service。重置后所有管理会话失效，客户端 API Key 和模型保留；重置不会恢复成 admin/admin。</p>`);
}
const $ = (s, root=document) => root.querySelector(s);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const date = ts => ts ? new Date(ts*1000).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}) : '尚未使用';
const relative = ts => !ts ? '尚未使用' : Date.now()/1000-ts < 60 ? '刚刚' : Date.now()/1000-ts < 3600 ? Math.floor((Date.now()/1000-ts)/60)+' 分钟前' : date(ts);
const gb = n => n == null ? '—' : (n/1024**3).toFixed(1);
const num = (n, digits=0) => n == null ? '—' : Number(n).toLocaleString('zh-CN',{maximumFractionDigits:digits});
const statusNames={ready:'运行中',stopped:'已暂停',starting:'启动中',stopping:'停止中',running:'运行中',offline:'节点离线',error:'配置错误'};
const pageNames={overview:'总览',resources:'GPU 资源',models:'模型与副本',nodes:'服务器节点',clients:'用户与 ComfyUI',keys:'API 密钥',activity:'调用与审计',connect:'接入指南',security:'账号与安全'};
const actionNames={start:'启动服务',stop:'暂停服务',assign:'分配 GPU'};
let fleetState={nodes:[],models:[]},selectedFleetNode='all',selectedGpus=new Set();
let migState={available:false,gpus:[],error:null};
let mustChangePassword=false, csrf='', data=null, logs={calls:[],audit:[]}, refreshing=false, toastTimer, newKey='';
const content=$('#content'), modal=$('#modal');
const currentPage=()=>pageNames[location.hash.slice(1)] ? location.hash.slice(1) : 'overview';
const tag=(text,kind='')=>`<span class="tag ${kind}">${esc(text)}</span>`;
const pill=model=>tag(statusNames[model.state]||model.state,model.state==='ready'?'':model.state==='stopped'?'neutral':'warning');
const iconLogo=m=>`<div class="model-logo ${m.color==='violet'?'violet':''}">${m.color==='violet'?'✦':'⬡'}</div>`;
const empty=(title,subtitle,icon='◇')=>`<div class="empty"><span class="empty-icon">${icon}</span><strong>${esc(title)}</strong><p>${esc(subtitle)}</p></div>`;

async function api(path, options={}){
 const response=await fetch(path,{...options,headers:{'Content-Type':'application/json','X-Harbor-Client':'console',...(csrf?{'X-CSRF-Token':csrf}:{}),...options.headers}});
 const value=await response.json().catch(()=>({detail:'服务返回了无效响应'}));
 if(!response.ok){
  if(response.status===401 && path!=='/api/login') showLogin();
  if(response.status===403 && value.detail==='首次登录或升级后必须先修改管理员密码') showPasswordRequired();
  throw new Error(typeof value.detail==='string'?value.detail:response.status===422?'请检查表单字段及数值范围':'请求失败');
 }
 return value;
}
const post=(path,body={})=>api(path,{method:'POST',body:JSON.stringify(body)});
function toast(message,error=false){const el=$('#toast');el.textContent=message;el.className='visible'+(error?' error':'');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.className='',4500)}
function showLogin(){mustChangePassword=false;$('#password-screen').hidden=true;$('#required-password-form').innerHTML='';$('#workspace').hidden=true;$('#login-screen').hidden=false;csrf='';data=null;modal.close();newKey=''}
function showWorkspace(){
 if(mustChangePassword){showPasswordRequired();return}
 const guide=new URLSearchParams(location.search).get('guide');
 if(guide&&/^[a-z][a-z0-9-]{0,63}$/.test(guide)){
  location.replace('/guide/'+guide);
  return;
 }
 $('#password-screen').hidden=true;$('#login-screen').hidden=true;$('#workspace').hidden=false;content.innerHTML='<div class="loading">正在读取服务器状态…</div>';refresh()}
function heading(kicker,title,subtitle,actions=''){return `<div class="page-heading"><div><span class="eyebrow">${esc(kicker)}</span><h1>${esc(title)}</h1><p>${esc(subtitle)}</p></div><div class="heading-actions">${actions}</div></div>`}
function panel(title,index,body,extra=''){return `<section class="panel"><div class="panel-head"><div class="panel-title"><span class="index">${index}</span><h2>${esc(title)}</h2></div>${extra}</div>${body}</section>`}
function allModels(){return [...(fleetState.models||[]),...(data?.cluster.models||[])]}
function modelById(id){return allModels().find(m=>m.id===id)}
function gpuCard(g){
 const used=g.memory_used_mib, total=g.memory_total_mib, pct=used!=null&&total?Math.min(100,used/total*100):0;
 return `<div class="gpu-card"><div class="gpu-illustration"><div class="gpu-board"><span class="fan">✣</span><span class="fan">✣</span></div></div><div class="gpu-info"><div class="gpu-header"><h3>${esc(g.name.replace('NVIDIA ','').replace(' Server Edition',''))}</h3>${tag((g.mode?g.mode==='Enabled':data.cluster.migs.some(m=>m.parent===g.uuid))?'MIG ENABLED':'FULL GPU')}</div><div class="serial">${esc(g.uuid)}</div><div class="memory-track"><i style="width:${pct}%"></i></div><div class="memory-caption"><span>显存实际占用</span><span>${used==null?'—':num(used/1024,2)} / ${num(total/1024,1)} GiB</span></div></div></div><div class="gpu-measures"><div><label>GPU 利用率</label>${g.utilization==null?'N/A':num(g.utilization)+'%'}${g.utilization==null?'<span class="muted" style="font-size:9px"> · 驱动未提供指标</span>':''}</div><div><label>温度</label>${num(g.temperature)}<span class="muted"> °C</span></div><div><label>功耗</label>${num(g.power_w,1)}<span class="muted"> W</span></div></div>`;
}
function chart(){
 const h=data.history;
 if(h.length<2)return empty('正在积累监控采样','每 10 秒记录一次真实显存占用，至少两个采样后显示趋势。','⌁');
 const max=Math.max(1,data.cluster.gpus.reduce((a,g)=>a+(g.memory_total_mib||0),0));
 const start=h[0].ts,end=h.at(-1).ts, width=650,height=140;
 const points=h.map(p=>[(p.ts-start)/Math.max(1,end-start)*width, height-Math.min(max,p.memory_used_mib)/max*(height-8)]);
 const line=points.map(p=>p.join(',')).join(' ');
 const area=`0,${height} ${line} ${width},${height}`;
 const label=t=>new Date(t*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'});
 return `<div class="chart-wrap"><div class="chart-legend"><span><i class="legend-square"></i>实际已用显存</span><span>单位 GiB · 最近一小时</span></div><svg class="chart-svg" viewBox="-38 -5 695 165" preserveAspectRatio="none" role="img" aria-label="服务器实际显存使用趋势"><defs><linearGradient id="area-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#c5f7a3" stop-opacity=".2"/><stop offset="100%" stop-color="#c5f7a3" stop-opacity="0"/></linearGradient></defs>${[0,1,2,3].map(i=>`<line class="chart-grid" x1="0" x2="650" y1="${i*height/3}" y2="${i*height/3}"/><text class="chart-text" x="-34" y="${i*height/3+3}">${(max*(1-i/3)/1024).toFixed(0)}</text>`).join('')}<polygon points="${area}" fill="url(#area-fill)"/><polyline points="${line}" fill="none" stroke="#c5f7a3" stroke-width="2" vector-effect="non-scaling-stroke"/></svg><div class="chart-axis"><span>${label(start)}</span><span>${h.length} 个真实采样</span><span>${label(end)}</span></div></div>`;
}
function legacyOverview(){
 const c=data.cluster, st=data.stats, active=data.clients.filter(u=>u.active), g=c.gpus[0];
 const stats=[['GPU 资源',c.sampled_at?c.gpus.length:null,'张','物理 GPU · '+c.migs.length+' 个 MIG 实例','▦'],['已就绪模型',c.sampled_at?c.models.filter(m=>m.state==='ready').length:null,'/ '+c.models.length,'模型启停与推理状态','⬡'],['活跃用户',st.active_clients,'人','近 5 分钟有认证推理请求','♧'],['今日调用',st.total,'次','滚动 24 小时 · '+(st.failed||0)+' 次失败','↗']];
 return heading('INFRASTRUCTURE OVERVIEW','算力，一目了然','连接 GPU、模型与每一次调用，掌握工作空间的实时状态。',tag('horde-gpu-lab')+'<button class="secondary" data-action="refresh">↻ 刷新状态</button>')+
 `<div class="stats-grid">${stats.map((s,i)=>`<div class="stat"><div class="stat-label">${s[0]}<span class="stat-symbol">${s[4]}</span></div><div class="stat-value ${i===0?'mint-text':''}">${num(s[1])}<small>${s[2]}</small></div><div class="stat-note">${s[3]}</div></div>`).join('')}</div>`+
 `<div class="two-columns">${panel('GPU 概况','01',g?gpuCard(g):empty('尚无 GPU 数据','连接成功后显示真实硬件信息。'),'<a class="text-button" href="#resources">管理资源 ↗</a>')}${panel('模型服务','02',c.models.length?c.models.map(m=>`<div class="model-summary">${iconLogo(m)}<div><strong>${esc(m.name)}</strong><small>${esc(m.publisher)} · ${esc(m.parameters)} · 1g.16gb</small></div>${pill(m)}</div>`).join(''):empty('正在读取模型','等待集群采样'),'<a class="text-button" href="#models">查看全部 ↗</a>')}</div>`+
 `<div class="two-columns">${panel('显存使用趋势','03',chart(),tag('LIVE','neutral'))}${panel('用户活动','04',active.length?'<div class="activity-list">'+active.slice(0,5).map(u=>`<div class="activity-row"><span class="client-avatar">${esc(u.name.slice(0,2).toUpperCase())}</span><div><strong>${esc(u.name)}</strong><small>${u.calls_today} 次调用 / 24h</small></div><div class="end">${relative(u.last_seen)}<br><span class="mint-text">${u.inflight?'推理中':'最近活跃'}</span></div></div>`).join('')+'</div>':empty('还没有活跃用户','为 ComfyUI 创建专属密钥，首次推理请求会自动记录在这里。','♧'),'<a class="text-button" href="#clients">管理用户 ↗</a>')}</div>`+
 `<div class="notice"><span>ⓘ</span><div>当前为私有实验环境。活跃用户按近 5 分钟认证推理请求计算；它不代表客户端保持连接，也不等于 GPU 独占用户数。</div></div>`;
}
function legacyResources(){
 const c=data.cluster,n=c.node;
 const cards=migState.gpus.length?migState.gpus:c.gpus;
 return heading('MULTI-GPU INVENTORY','GPU 资源','按物理卡管理用途、查看 MIG 布局，并在维护窗口预览分区变更。',tag(cards.length+' 张物理 GPU'))+
 (!migState.available?'<div class="notice warning">'+esc(migState.error||'硬件管理组件未安装，当前仅显示监控数据')+'</div>':'')+
 '<div class="notice">NIM 专用卡受保护。共享卡切割需服务器授权和维护窗口；只支持单卡内重建分区，不跨卡合并显存，也不自动部署模型。</div>'+
 '<div class="gpu-inventory">'+cards.map((hardware,i)=>{
  const actual=c.gpus.find(g=>g.uuid===hardware.uuid)||hardware;
  const card={...actual,...hardware};const role=card.role||'unassigned';
  const migs=card.migs||c.migs.filter(m=>m.parent===card.uuid);
  const blocked=!migState.available||role!=='shared'||(card.blocked_reasons||[]).length>0;
  return panel('GPU '+i+' · '+({nim:'NIM 专用卡',shared:'共享算力卡',unassigned:'未指定用途'}[role]),String(i+1).padStart(2,'0'),
   gpuCard(card)+'<div class="gpu-operations"><span class="serial">'+esc(card.uuid)+'</span><button class="secondary" data-action="gpu-role" data-id="'+esc(card.uuid)+'">设置用途</button></div>'+
   '<div class="mig-list">'+(migs.length?migs.map(m=>'<div class="mig-tile"><div class="mig-title"><strong>'+esc(m.profile)+'</strong>'+tag('已创建','neutral')+'</div><div class="serial">'+esc(m.uuid)+'</div><small>已创建不等于空闲；切割前将再次检查实际进程和设备句柄。</small></div>').join(''):'<div class="empty"><strong>当前没有 MIG 实例</strong><p>模式：'+esc(card.mode||'以实际驱动状态为准')+'</p></div>')+'</div>'+
   ((card.blocked_reasons||[]).length?'<div class="notice warning">'+esc(card.blocked_reasons.join('；'))+'</div>':'')+
   '<div class="gpu-operations"><button class="primary" data-action="mig-partition" data-id="'+esc(card.uuid)+'" '+(blocked?'disabled':'')+'>切割 / 重建 MIG</button><button class="secondary" data-action="mig-clear" data-id="'+esc(card.uuid)+'" '+(blocked||!migs.length?'disabled':'')+'>释放全部分区</button><button class="secondary" data-action="mig-full" data-id="'+esc(card.uuid)+'" '+(blocked||card.mode==='Disabled'?'disabled':'')+'>合并为整卡</button></div>'+
   '<p class="inline-note gpu-note">'+(role==='nim'?'NIM 专用卡：禁止从此页面重切分区。用途标记不会迁移或启动模型。':'仅列出驱动支持的标准计算 MIG 规格；变更将销毁该卡原布局，实例 UUID 会变化。')+'</p>');
 }).join('')+'</div>'+
 (n?panel('Kubernetes 节点预留','K8s','<div class="gpu-operations"><span>'+esc(n.name)+'</span><span>CPU '+num(n.cpu_reserved,2)+' / '+num(n.cpu_total)+'</span><span>内存 '+gb(n.memory_reserved)+' / '+gb(n.memory_total)+' GiB</span></div>'):'');
}
function legacyModels(){
 return heading('MODEL OPERATIONS','模型服务','管理模型实例的生命周期，以及它们使用的 GPU 配额。',tag('NVIDIA NIM · OPENAI API'))+
 `<div class="model-grid">${data.cluster.models.map(m=>`<section class="panel model-card"><div class="model-card-head">${iconLogo(m)}<div><h3>${esc(m.name)}</h3><span class="muted" style="font-size:10px">${esc(m.publisher)} / ${esc(m.parameters)}</span></div>${pill(m)}</div><p>${esc(m.description)}</p><div class="model-specs"><div><small>GPU 配额</small><span>1 × 1g.16gb</span></div><div><small>内存请求</small><span>${gb(m.memory_request)} GiB</span></div><div><small>就绪副本</small><span>${m.ready} / ${m.replicas}</span></div></div><div class="service-id">MODEL ID / ${esc(m.served_name)}</div><div class="service-id">GPU / ${m.gpu_uuid?esc(m.gpu_uuid.slice(0,20))+'…':'HAMi 自动调度'}</div>${m.assigned_migs.length?'<div class="service-id">MIG / '+esc(m.assigned_migs.join(', '))+'</div>':''}${m.reason?'<div class="notice warning" style="margin-top:12px">'+esc(m.reason)+'</div>':''}<div class="model-actions"><button class="${m.state==='ready'?'secondary':'primary'}" data-action="model-${m.replicas?'stop':'start'}" data-id="${m.id}" ${m.state==='stopping'||data.cluster.errors.length?'disabled':''}>${m.replicas?'Ⅱ 暂停服务':'▷ 启动服务'}</button><button class="secondary" data-action="assign" data-id="${m.id}" ${m.replicas?'disabled':''}>分配 GPU ↗</button></div></section>`).join('')}</div><div class="notice" style="margin-top:22px"><span>ⓘ</span><div>操作提交前会显示影响并再次确认。暂停保留模型文件和密钥；模型启动与实际就绪是两个不同状态。此页面只管理已注册的两个 NIM 模型。</div></div>`;
}
function clients(){
 const list=data.clients;
 return heading('CLIENT WORKSPACE','用户与 ComfyUI','为每位使用者或每台 ComfyUI 建立独立身份与调用归属。','<button class="primary" data-action="new-client">＋ 新建用户</button>')+
 panel('用户列表','01',list.length?`<div class="table-scroll"><table><thead><tr><th>用户 / 客户端</th><th>活动状态</th><th>API 密钥</th><th>24h 调用</th><th>当前并发</th><th>最近请求</th><th>操作</th></tr></thead><tbody>${list.map(u=>`<tr><td><strong>${esc(u.name)}</strong><small>${esc(u.note||'ComfyUI 客户端')}</small></td><td>${!u.enabled?tag('已停用','danger'):u.active?tag('近 5 分钟活跃'):tag('暂无活动','neutral')}</td><td>${data.keys.filter(k=>k.client_id===u.id&&!k.revoked&&k.expires>Date.now()/1000).length}</td><td class="mono">${u.calls_today}</td><td class="mono">${u.inflight}</td><td>${relative(u.last_seen)}</td><td><button class="text-button" data-action="new-key" data-id="${u.id}" ${u.enabled?'':'disabled'}>发放密钥</button><button class="text-button danger-text" data-action="disable-client" data-id="${u.id}" ${u.enabled?'':'disabled'}>停用</button></td></tr>`).join('')}</tbody></table></div><div class="table-foot"><span>共 ${list.length} 个用户</span><span>身份按 API Key 识别，多个客户端请使用不同 Key</span></div>`:empty('创建第一个用户','例如「设计组 / ComfyUI-01」，再为它发放独立的模型访问密钥。','♧'));
}
function keys(){
 return heading('ACCESS MANAGEMENT','API 密钥','控制每一个客户端能调用的模型、频率与并发。','<button class="primary" data-action="new-key">＋ 创建 API Key</button>')+
 `<div class="notice"><span>⚿</span><div>完整密钥仅在创建时显示一次。后台保存密钥摘要；撤销后新请求立即失效，已开始的流式请求可能继续完成。</div></div>`+
 panel('访问密钥','01',data.keys.length?`<div class="table-scroll"><table><thead><tr><th>名称 / 密钥前缀</th><th>所属用户</th><th>可用模型</th><th>限制</th><th>有效期</th><th>状态</th><th>操作</th></tr></thead><tbody>${data.keys.map(k=>`<tr><td><strong>${esc(k.name)}</strong><small class="mono">${esc(k.prefix)}</small></td><td>${esc(k.client_name)}</td><td>${k.models.map(m=>tag(modelById(m)?.name||m,'neutral')).join(' ')}</td><td><span class="mono">${k.rpm} RPM</span><small>最多 ${k.concurrency} 个并发</small></td><td>${date(k.expires)}<small>最近使用：${relative(k.last_used)}</small></td><td>${k.revoked?tag('已撤销','danger'):k.expires<Date.now()/1000?tag('已过期','warning'):tag('有效')}</td><td><button class="text-button danger-text" data-action="revoke-key" data-id="${k.id}" ${k.revoked?'disabled':''}>撤销</button></td></tr>`).join('')}</tbody></table></div>`:empty('尚未发放 API Key','创建用户后，可为它分配模型权限并生成访问密钥。','⚿'));
}
const auditNames={'admin.login':'管理员登录','client.created':'新建客户端','client.disabled':'停用客户端','key.created':'创建 API Key','key.revoked':'撤销 API Key','model.start':'启动模型','model.stop':'暂停模型','model.assign':'修改 GPU 分配','model.operation_failed':'模型操作失败'};
function activity(){
 return heading('REQUEST OBSERVABILITY','调用与审计','查看真实请求元数据与管理操作。不会记录提示词和生成内容。',tag('请求保留 30 天','neutral'))+
 panel('最近推理请求','01',logs.calls.length?`<div class="table-scroll"><table><thead><tr><th>时间</th><th>用户</th><th>模型</th><th>状态</th><th>耗时</th><th>Token / 输入 · 输出</th><th>说明</th></tr></thead><tbody>${logs.calls.map(r=>`<tr><td class="mono">${date(r.started)}</td><td><strong>${esc(r.client_name||'—')}</strong><small>${esc(r.key_name||'—')}</small></td><td>${esc(modelById(r.model)?.name||r.model)}</td><td>${r.finished?tag(String(r.status),r.status>=400?'danger':''):tag('推理中','warning')}</td><td class="mono">${r.latency_ms==null?'—':num(r.latency_ms)+' ms'}</td><td class="mono">${num(r.input_tokens)} / ${num(r.output_tokens)}</td><td>${r.stream?'SSE 流式':'标准响应'}${r.error?'<small>'+esc(r.error)+'</small>':''}</td></tr>`).join('')}</tbody></table></div>`:empty('还没有推理请求','客户端通过本网关调用模型后，请求记录会出现在这里。','≋'))+
 `<div style="height:22px"></div>`+panel('管理操作审计','02',logs.audit.length?`<div class="table-scroll"><table><thead><tr><th>时间</th><th>操作</th><th>详情</th></tr></thead><tbody>${logs.audit.map(r=>`<tr><td class="mono">${date(r.ts)}</td><td>${esc(auditNames[r.action]||r.action)}</td><td class="log-detail mono">${esc(r.detail)}</td></tr>`).join('')}</tbody></table></div>`:empty('尚无操作记录','管理操作会自动记入审计。'));
}
function connect(){
 const base=location.origin+'/v1';
 return heading('CONNECT YOUR WORKFLOW','连接 ComfyUI','在本地运行工作流，通过独立 API Key 调用服务器上的模型。',tag('OPENAI-COMPATIBLE'))+
 `<div class="two-columns equal">${panel('三步接入','01',`<div class="steps"><div class="step"><span class="step-number">01</span><div><strong>创建用户，发放 API Key</strong><p>在「用户与 ComfyUI」创建身份，再选择可调用模型、限流、并发和有效期。</p><a href="#keys" class="text-button">管理 API Key ↗</a></div></div><div class="step"><span class="step-number">02</span><div><strong>填写模型接口地址</strong><p>在支持自定义 OpenAI 兼容地址的 ComfyUI 节点中，设置 Base URL、API Key 和 Model。</p><code>${esc(base)}</code><p>不同扩展的字段和支持接口可能不同；本版支持文本对话与文本补全，不代理整个 ComfyUI 工作流。</p></div></div><div class="step"><span class="step-number">03</span><div><strong>启动模型，验证调用</strong><p>模型状态须为「运行中」。发送请求后，在调用记录中确认所属用户、模型和返回状态。</p></div></div><div class="notice warning">当前入口仅经 SSH 隧道连接到这台电脑。其他电脑需要各自的授权隧道；127.0.0.1 不指向服务器。未向局域网开放此后台端口。</div></div>`)}${panel('接口配置','02',`<div class="steps"><label>Base URL<div class="code-row"><code>${esc(base)}</code><button class="ghost" data-action="copy-base">复制</button></div></label><label>API Key<code>创建时显示的 gh_… 密钥</code></label><label>Model ID</label>${allModels().map(m=>`<p style="font-size:11px">${esc(m.name)}</p><code style="display:block;word-break:break-all;padding:10px">${esc(m.served_name)}</code>`).join('')}<pre>${esc(`curl ${base}/chat/completions \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"Qwen/Qwen3-4B-Instruct-2507",
       "messages":[{"role":"user","content":"你好"}]}'`)}</pre><p class="inline-note">令牌用量来自模型响应；模型未返回 usage 时显示「—」。共享模型的 GPU 占用无法精确归因给每位用户。</p></div>`)}</div>`;
}
function render(){
 if(!data)return;
 const page=currentPage();
 $('#crumb').textContent=pageNames[page];
 document.querySelectorAll('[data-page]').forEach(el=>el.classList.toggle('active',el.dataset.page===page));
 const useFleet=fleetState.nodes.length>0;
 const stale=useFleet?fleetState.nodes.some(n=>!n.online):(data.cluster.errors.length || !data.cluster.sampled_at || Date.now()/1000-data.cluster.sampled_at>35);
 $('#connection-label').textContent=stale?'采样异常':'实时连接';
 $('.live-label .status-dot').style.background=stale?'var(--amber)':'var(--mint)';
 const sampleTime=useFleet?fleetState.sampled_at:data.cluster.sampled_at;
 $('#sample-time').textContent=sampleTime?'最近采样 '+new Date(sampleTime*1000).toLocaleTimeString('zh-CN')+' · 每 10 秒更新':'等待首次采样';
 if(page==='security'){renderSecurity();return}
 const warning=stale?'<div class="notice danger">⚠ '+esc(useFleet?'部分节点不可达；离线节点只展示最后采样，不能执行变更':(data.cluster.errors.join('；')||'数据已过期，请检查集群连接'))+'</div>':'';
 content.innerHTML=warning+({overview,resources,models,nodes,clients,keys,activity,connect}[page])();
}
async function refresh(){
 if(refreshing||!csrf||mustChangePassword)return;
 refreshing=true;
 try{const [o,l,m,f]=await Promise.all([api('/api/overview'),api('/api/calls'),api('/api/gpu-management'),api('/api/fleet')]);data=o;logs=l;migState=m;fleetState=f;if(!modal.open)render()}catch(e){if(csrf)toast(e.message,true)}finally{refreshing=false}
}
function openModal(title,body){newKey='';$('#modal-content').innerHTML=`<div class="modal-header"><h2>${esc(title)}</h2><button class="close-modal" aria-label="关闭">×</button></div><div class="modal-body">${body}</div>`;if(!modal.open)modal.showModal();$('.close-modal',modal).onclick=()=>closeModal()}
function closeModal(){modal.close();newKey='';$('#modal-content').innerHTML='';if(data)render()}
function formError(message){let el=$('.form-error',modal);if(el)el.textContent=message;else toast(message,true)}
async function busy(button,fn){button.disabled=true;try{await fn()}catch(e){formError(e.message)}finally{if(button.isConnected)button.disabled=false}}
function newClient(){
 openModal('新建用户 / ComfyUI',`<form id="client-form"><label>名称<input name="name" maxlength="64" placeholder="例如：设计组 / ComfyUI-01" required autofocus></label><label>备注<textarea name="note" maxlength="300" placeholder="使用者、设备或用途"></textarea></label><p class="inline-note">这是用于密钥授权和调用归属的客户端身份，不是新的管理后台账号。</p><p class="form-error"></p><div class="modal-footer"><button type="button" class="secondary" data-action="close">取消</button><button class="primary" type="submit">创建用户</button></div></form>`);
 $('#client-form').onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',e.target),async()=>{const f=new FormData(e.target);await post('/api/clients',{name:f.get('name'),note:f.get('note')});closeModal();await refresh();toast('用户已创建，可继续发放密钥')})};
}
function newKeyDialog(clientId=''){
 const clients=data.clients.filter(c=>c.enabled);
 if(!clients.length){toast('请先创建一个用户');newClient();return}
 openModal('创建 API Key',`<form id="key-form"><label>所属用户<select name="client_id">${clients.map(c=>`<option value="${c.id}" ${c.id===clientId?'selected':''}>${esc(c.name)}</option>`).join('')}</select></label><label>密钥名称<input name="name" maxlength="64" placeholder="例如：ComfyUI 本机访问" required></label><label>允许调用的模型</label>${allModels().map(m=>`<label class="checkbox"><input type="checkbox" name="models" value="${m.id}" checked>${esc(m.name)} ${pill(m)}</label>`).join('')}<div class="form-grid" style="margin-top:18px"><label>每分钟请求数<input type="number" name="rpm" min="1" max="600" value="30" required></label><label>最大并发<input type="number" name="concurrency" min="1" max="16" value="2" required></label></div><label>有效天数<input type="number" name="days" min="1" max="365" value="30" required></label><p class="form-error"></p><div class="modal-footer"><button type="button" class="secondary" data-action="close">取消</button><button class="primary" type="submit">生成密钥</button></div></form>`);
 $('#key-form').onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',e.target),async()=>{const f=new FormData(e.target);const result=await post('/api/keys',{client_id:f.get('client_id'),name:f.get('name'),models:f.getAll('models'),rpm:Number(f.get('rpm')),concurrency:Number(f.get('concurrency')),days:Number(f.get('days'))});openModal('密钥已生成',`<div class="notice warning">完整密钥仅此一次显示。请复制后妥善保存，不要放入公开工作流或代码仓库。</div><div class="key-secret" id="new-key-secret">${esc(result.api_key)}</div><label>Base URL<code style="display:block;padding:10px">${esc(location.origin+'/v1')}</code></label><div class="modal-footer"><button class="secondary" data-action="copy-key">复制密钥</button><button class="primary" data-action="close">我已保存</button></div>`);newKey=result.api_key;await refresh()})};
}
function confirmDialog(title,text,fn){openModal(title,`<p>${esc(text)}</p><p class="form-error"></p><div class="modal-footer"><button class="secondary" data-action="close">取消</button><button class="danger-button" id="confirm-action">确认操作</button></div>`);$('#confirm-action').onclick=e=>busy(e.target,async()=>{await fn();closeModal();await refresh();toast('操作已完成')})}
function assignDialog(id=''){
 const stopped=data.cluster.models.filter(m=>m.state==='stopped');
 if(!stopped.length){toast('请先暂停一个模型，再调整分配');return}
 openModal('分配 GPU 给模型',`<form id="assign-form"><label>模型服务<select name="model_id">${stopped.map(m=>`<option value="${m.id}" ${id===m.id?'selected':''}>${esc(m.name)}</option>`).join('')}</select></label><label>物理 GPU<select name="gpu_uuid">${data.cluster.gpus.map((g,i)=>`<option value="${esc(g.uuid)}">GPU ${i} · ${esc(g.name)}</option>`).join('')}</select></label><label>GPU 配额<input readonly value="1 × 1g.16gb（16032 MiB）"></label><div class="notice">修改物理 GPU 约束。具体 MIG 实例由 HAMi 在启动时分配；此操作不启动模型，也不重新切割硬件。</div><p class="form-error"></p><div class="modal-footer"><button type="button" class="secondary" data-action="close">取消</button><button class="primary" type="submit">预览分配</button></div></form>`);
 $('#assign-form').onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',e.target),async()=>{const f=new FormData(e.target);await operation(f.get('model_id'),'assign',f.get('gpu_uuid'))})};
}
async function operation(id,action,gpu=null){
 const plan=await post('/api/plans',{model_id:id,action,gpu_uuid:gpu});
 openModal(actionNames[action]+' · 确认',`<p><strong>${esc(plan.model_name)}</strong></p><div class="notice ${action==='stop'?'warning':''}">${esc(plan.impact)}</div>${gpu?'<p class="mono">'+esc(gpu)+'</p>':''}<p>资源请求：${num(plan.cpu_request,2)} CPU / ${gb(plan.memory_request)} GiB 内存</p><p class="inline-note">预览有效期 2 分钟。执行前会重新检查服务版本与资源，状态变化时需重新预览。</p><p class="form-error"></p><div class="modal-footer"><button class="secondary" data-action="close">取消</button><button class="${action==='stop'?'danger-button':'primary'}" id="execute-plan">确认${actionNames[action]}</button></div>`);
 $('#execute-plan').onclick=e=>busy(e.target,async()=>{await post('/api/plans/'+encodeURIComponent(plan.plan_id)+'/execute');closeModal();await refresh();toast('已提交至集群，请等待状态更新')});
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-action]');if(!b||b.disabled)return;
 try{
  const action=b.dataset.action,id=b.dataset.id;
  if(action==='forgot-password')forgotPassword();
  else if(action==='security-logout'){try{await post('/api/logout')}finally{showLogin()}}
  else if(action==='close')closeModal();
  else if(action==='fleet-mig')fleetMigDialog();
  else if(action==='fleet-replicas')replicaDialog(id);
  else if(action==='fleet-service')await previewFleet({kind:'lifecycle',node_id:b.dataset.node,service_id:id,action:b.dataset.operation});
  else if(action==='fleet-guide')fleetGuide();
  else if(action==='cnd-deploy')cndDeployDialog();
  else if(action==='gpu-role')gpuRoleDialog(id);
  else if(action==='mig-partition')migLayoutDialog(id);
  else if(action==='mig-clear'||action==='mig-full')await previewMig(id,action==='mig-clear'?'clear':'full',[]);
  else if(action==='refresh'){await refresh();toast('状态已刷新')}
  else if(action==='new-client')newClient();
  else if(action==='new-key')newKeyDialog(id);
  else if(action==='assign')assignDialog(id);
  else if(action==='model-start'||action==='model-stop')await operation(id,action.split('-')[1]);
  else if(action==='revoke-key')confirmDialog('撤销 API Key','撤销后此密钥的新请求将被拒绝，已开始的请求可能继续完成。此操作不可恢复。',()=>post('/api/keys/'+id+'/revoke'));
  else if(action==='disable-client')confirmDialog('停用用户','此用户全部 API Key 的新请求将被拒绝，历史记录保留。',()=>post('/api/clients/'+id+'/disable'));
  else if(action==='copy-key'){await navigator.clipboard.writeText(newKey);toast('密钥已复制')}
  else if(action==='copy-base'){await navigator.clipboard.writeText(location.origin+'/v1');toast('接口地址已复制')}
 }catch(error){toast(error.message,true)}
});
$('#login-form').onsubmit=async e=>{e.preventDefault();const b=$('button',e.target);b.disabled=true;$('#login-error').textContent='';try{const f=new FormData(e.target);const r=await post('/api/login',{username:f.get('username'),password:f.get('password')});csrf=r.csrf;mustChangePassword=r.must_change_password;$('input[name=password]',e.target).value='';showWorkspace()}catch(error){$('#login-error').textContent=error.message}finally{b.disabled=false}};
$('#logout').onclick=async()=>{try{await post('/api/logout')}finally{showLogin()}};
modal.addEventListener('close',()=>{newKey=''});
window.addEventListener('hashchange',()=>{if(data&&!modal.open)render()});
setInterval(()=>{$('#clock').textContent=new Date().toLocaleDateString('zh-CN',{month:'2-digit',day:'2-digit'})+' / '+new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})},1000);
setInterval(refresh,10000);
(async()=>{try{const s=await api('/api/session');csrf=s.csrf;mustChangePassword=s.must_change_password;showWorkspace()}catch{showLogin()}})();

function gpuRoleDialog(uuid){
 const card=migState.gpus.find(g=>g.uuid===uuid);if(!card)return;
 openModal('设置 GPU 用途',`<form id="gpu-role-form"><p class="serial">${esc(uuid)}</p><label>用途<select name="role"><option value="unassigned">未指定用途</option><option value="nim">NIM 专用卡（禁止页面切割）</option><option value="shared">共享算力卡（允许申请 MIG 维护）</option></select></label><p>这是用途标记及切割保护，不会启动或迁移模型，也不会自动修改 HAMi 的调度规则。改为共享卡仍需服务器策略授权和维护窗口。</p><p class="form-error"></p><button class="primary" type="submit">保存用途</button></form>`);
 const form=$('#gpu-role-form');$('[name=role]',form).value=card.role||'unassigned';form.onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',form),async()=>{await post('/api/gpu-roles',{gpu_uuid:uuid,role:new FormData(form).get('role')});closeModal();await refresh();toast('GPU 用途已保存')})};
}
function migLayoutDialog(uuid){
 const card=migState.gpus.find(g=>g.uuid===uuid);if(!card)return;
 openModal('切割 / 重建 MIG',`<form id="mig-layout-form"><p class="serial">${esc(uuid)}</p><div class="notice warning">该卡原有分区将全部销毁后重建。请先停止相关任务及 GPU 管理器。不能跨卡合并显存。</div><p><strong>当前状态：</strong>${esc(migCurrentLabel(card))}</p>${migQuantityFields(card,'profile-')}<p class="form-error"></p><button class="primary" type="submit">检查并预览方案</button></form>`);
 const form=$('#mig-layout-form');wireMigQuantity(form,card,'profile-');form.onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',form),async()=>{const profiles=selectedMigProfiles(card,'profile-',form);await previewMig(uuid,'partition',profiles)})};
}
async function previewMig(uuid,mode,profiles){
 const plan=await post('/api/mig/plans',{gpu_uuid:uuid,mode,profiles});
 const title={partition:'切割 / 重建 MIG',clear:'释放全部 MIG 分区',full:'合并为整卡'}[mode];
 openModal(title+' · 最终确认',`<form id="mig-confirm-form"><p><strong>${esc(plan.gpu_name)}</strong></p><div class="notice warning">${esc(plan.impact)}</div><p>新布局：${mode==='full'?'关闭 MIG，恢复整卡':mode==='clear'?'保留 MIG 模式，释放所有实例':esc(plan.layout.map(x=>x.name).join(' + '))}</p><p>确认方案有效期 120 秒。操作失败可能只完成部分步骤，需查看实际设备状态；不会自动重启。</p><label>输入完整 UUID 确认<input name="confirm_gpu_uuid" autocomplete="off" placeholder="${esc(uuid)}" required></label><p class="form-error"></p><button class="danger-button" type="submit">确认变更该卡</button></form>`);
 const form=$('#mig-confirm-form');form.onsubmit=e=>{e.preventDefault();busy($('button[type=submit]',form),async()=>{const confirm_gpu_uuid=new FormData(form).get('confirm_gpu_uuid');if(confirm_gpu_uuid!==uuid)throw Error('请输入完整目标 GPU UUID');const result=await post('/api/mig/plans/'+encodeURIComponent(plan.plan_id)+'/execute',{confirm_gpu_uuid});closeModal();await refresh();toast(result.ok?'GPU 布局已更新；新实例 UUID 请以页面为准':result.error||'操作未完全成功，请核查实际状态',!result.ok)})};
}
