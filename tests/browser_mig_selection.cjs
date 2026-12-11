const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),path=require('node:path');
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROME?{executablePath:process.env.PLAYWRIGHT_CHROME}:{}),args:['--no-proxy-server']});
 const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const a='GPU-11111111-2222-3333-4444-555555555555',b='GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee';
 const profiles=[{id:5,name:'1g.16gb',memory_gib:15.66,max_instances:2,starts:[0,3],size:3},{id:0,name:'2g.32gb',memory_gib:31.41,max_instances:1,starts:[0],size:6}];
 const gpus=[{uuid:a,index:0,name:'NVIDIA Test 32GB',mode:'Disabled',pending_mode:'Disabled',migs:[]},{uuid:b,index:1,name:'NVIDIA Test 32GB',mode:'Enabled',pending_mode:'Enabled',migs:[{profile:'1g.16gb'},{profile:'1g.16gb'}]}].map(g=>({...g,supported:true,profiles,memory_total_mib:32768,memory_used_mib:0,policy:{allow_changes:true,maintenance:true}}));
 let plans=[],executed=0;
 await page.route('http://gpu-harbor.test/**',async r=>{
  const p=new URL(r.request().url()).pathname;
  if(p==='/api/session')return r.fulfill({json:{csrf:'mock',must_change_password:false}});
  if(p==='/api/fleet')return r.fulfill({json:{sampled_at:Date.now()/1000,nodes:[{id:'test',name:'隔离测试节点',online:true,gpus,resources:[],services:[],templates:[]}],models:[]}});
  if(p==='/api/overview')return r.fulfill({json:{cluster:{migs:[],errors:[],stale:false,sampled_at:Date.now()/1000},stats:{total:0},history:[]}});
  if(p==='/api/calls')return r.fulfill({json:{calls:[],audit:[]}});
  if(p==='/api/gpu-management')return r.fulfill({json:{gpus,available:true}});
  if(p==='/api/fleet/plans'){const body=r.request().postDataJSON();plans.push(body);return r.fulfill({json:{plan_id:'mock',targets:body.operations.map(o=>'test/'+o.gpu_uuid),tasks:[],affected_services:[{node_id:'test',name:'测试NIM',gpu_refs:[a]}]}})}
  if(p==='/api/fleet/plans/mock/execute'){const body=r.request().postDataJSON();assert(body.stop_services);assert.equal(body.confirmation,'确认变更');executed++;return r.fulfill({json:{ok:true,message:'模拟完成',results:[]}})}
  if(p.startsWith('/api/'))throw Error('Unexpected API '+p);
  return r.fulfill({path:path.join(__dirname,'../static',p.startsWith('/static/')?p.slice(8):'index.html')});
 });
 try{
  await page.goto('http://gpu-harbor.test/#resources');await page.locator('[data-gpu-target]').first().waitFor();
  assert.match(await page.locator('#content').innerText(),/整卡模式（MIG 已关闭）/);
  await page.locator('[data-gpu-target]').nth(0).check();await page.locator('[data-gpu-target]').nth(1).check();await page.locator('[data-action=fleet-mig]').click();
  const f=page.locator('#fleet-mig-form'),first=f.locator('[name=p-0-layout]'),second=f.locator('[name=p-1-layout]'),submit=f.locator('[type=submit]');
  assert.equal(await f.locator('input[type=number]').count(),0);assert.equal(await f.locator('[name=mode-0] option[value=full]').count(),0);assert.equal(await f.locator('[name=mode-0] option[value=clear]').count(),0);
  assert.equal(await first.locator('option[value="5,5"]').count(),1);assert.equal(await second.locator('option[value="5,5"]').count(),0);assert(await submit.isDisabled());
  await first.selectOption('5,5');assert(await submit.isDisabled());await second.selectOption('0');assert(!(await submit.isDisabled()));
  if(process.env.MIG_UI_SCREENSHOT)await page.screenshot({path:process.env.MIG_UI_SCREENSHOT,fullPage:true});
  await submit.click();await page.getByRole('button',{name:'确认暂停并变更',exact:true}).waitFor();assert.match(await page.locator('#modal-content').innerText(),/测试NIM/);assert.deepEqual(plans[0].operations[0].profiles,[5,5]);assert.deepEqual(plans[0].operations[1].profiles,[0]);
  await page.getByRole('button',{name:'取消',exact:true}).click();assert.equal(executed,0);
  await page.locator('[data-action=fleet-mig]').click();await first.selectOption('5');await f.locator('[name=mode-1]').selectOption('full');await submit.click();await page.getByRole('button',{name:'确认暂停并变更',exact:true}).click();await page.locator('.close-modal').click();assert.equal(executed,1);assert.deepEqual(plans[1].operations[1].profiles,[]);
  const checks=await page.evaluate(()=>{
   const seven={mode:'Disabled',pending_mode:'Disabled',profiles:[{id:19,name:'1g.10gb',memory_gib:9.75,max_instances:7,starts:[0,1,2,3,4,5,6],size:1}]};
   const empty={...seven,mode:'Enabled',pending_mode:'Enabled',migs:[]},pending={...seven,pending_mode:'Enabled'};
   return {max:Math.max(...migLayoutChoices(seven).map(c=>c.ids.length)),emptyModes:migTargetModes(empty),pendingModes:migTargetModes(pending),fragment:migCountsFit([{id:1,max_instances:2,size:2,starts:[0,1]}],{1:2})};
  });assert.equal(checks.max,7);assert(!checks.emptyModes.includes('clear'));assert.deepEqual(checks.pendingModes,[]);assert.equal(checks.fragment,false);
  await page.locator('[data-action=fleet-guide]').count();await page.evaluate(()=>fleetGuide());const link=page.locator('#modal-content a');assert.equal(await link.getAttribute('href'),'/guide/multi-node-model-pool');assert(!((await page.locator('body').innerText()).includes('github.com')));assert.deepEqual(errors,[]);
  console.log('PASS browser: current mode shown, identical layouts excluded, different per-GPU capacities, pending/empty restrictions, pause confirmation/cancel/confirmed execution, local guide link. All APIs mocked.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e.stack);process.exit(1)});
