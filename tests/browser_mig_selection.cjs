const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),path=require('node:path');
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROME?{executablePath:process.env.PLAYWRIGHT_CHROME}:{}),args:['--no-proxy-server']});
 const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const a='GPU-11111111-2222-3333-4444-555555555555',b='GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee';
 const profiles=[{id:5,name:'1g.16gb',memory_gib:15.66,max_instances:2,starts:[0,3],size:3},{id:0,name:'2g.32gb',memory_gib:31.41,max_instances:1,starts:[0],size:6}];
 const gpus=[{uuid:a,index:0,name:'NVIDIA Test 32GB',supported:true,profiles},{uuid:b,index:1,name:'NVIDIA Test 80GB',supported:true,profiles:[{id:19,name:'1g.10gb',memory_gib:9.75,max_instances:7,starts:[0,1,2,3,4,5,6],size:1}]}].map(g=>({...g,mode:'Disabled',migs:[],memory_total_mib:32768,memory_used_mib:0}));
 let plans=[];
 await page.route('http://gpu-harbor.test/**',async r=>{
  const p=new URL(r.request().url()).pathname;
  if(p==='/api/session')return r.fulfill({json:{csrf:'mock',must_change_password:false}});
  if(p==='/api/fleet')return r.fulfill({json:{sampled_at:Date.now()/1000,nodes:[{id:'test',name:'隔离测试节点',online:true,gpus,resources:[],services:[],templates:[]}],models:[]}});
  if(p==='/api/overview')return r.fulfill({json:{cluster:{migs:[],errors:[],stale:false,sampled_at:Date.now()/1000},stats:{total:0},history:[]}});
  if(p==='/api/calls')return r.fulfill({json:{calls:[],audit:[]}});
  if(p==='/api/gpu-management')return r.fulfill({json:{gpus,available:true}});
  if(p==='/api/fleet/plans'){const body=r.request().postDataJSON();plans.push(body);return r.fulfill({json:{plan_id:'mock',targets:body.operations.map(o=>'test/'+o.gpu_uuid),tasks:[],affected_services:[]}})}
  if(p.startsWith('/api/'))throw Error('Unexpected management call '+p);
  return r.fulfill({path:path.join(__dirname,'../static',p.startsWith('/static/')?p.slice(8):'index.html')});
 });
 try{
  await page.goto('http://gpu-harbor.test/#resources');await page.locator('[data-gpu-target]').first().waitFor();
  await page.locator('[data-gpu-target]').nth(0).check();await page.locator('[data-gpu-target]').nth(1).check();await page.locator('[data-action=fleet-mig]').click();
  const f=page.locator('#fleet-mig-form'),small=f.locator('[name=p-0-5]'),large=f.locator('[name=p-0-0]'),other=f.locator('[name=p-1-19]'),submit=f.locator('[type=submit]');
  assert.equal(await f.locator('input[type=number]').count(),0);
  assert.deepEqual(await small.locator('option').evaluateAll(xs=>xs.map(x=>x.value)),['0','1','2']);
  assert.deepEqual(await large.locator('option').evaluateAll(xs=>xs.map(x=>x.value)),['0','1']);
  assert.equal(await other.locator('option').count(),8);assert(await submit.isDisabled());
  await small.selectOption('2');assert(await large.locator('option[value="1"]').evaluate(e=>e.disabled));assert(await submit.isDisabled());
  await other.selectOption('7');assert(!(await submit.isDisabled()));
  assert.match(await f.locator('.mig-selection-summary').first().innerText(),/2 个 MIG 实例/);
  await small.selectOption('0');assert(!(await large.locator('option[value="1"]').evaluate(e=>e.disabled)));await large.selectOption('1');assert(await small.locator('option[value="1"]').evaluate(e=>e.disabled));
  await large.selectOption('0');await small.selectOption('2');
  if(process.env.MIG_UI_SCREENSHOT)await page.screenshot({path:process.env.MIG_UI_SCREENSHOT,fullPage:true});
  await submit.click();await page.getByRole('button',{name:'确认变更',exact:true}).waitFor();assert.equal(plans.length,1);assert.deepEqual(plans[0].operations[0].profiles,[5,5]);assert.equal(plans[0].operations[1].profiles.length,7);
  await page.getByRole('button',{name:'取消',exact:true}).click();await page.locator('[data-action=fleet-mig]').click();
  await f.locator('[name=mode-0]').selectOption('full');await f.locator('[name=mode-1]').selectOption('clear');assert.equal(await f.locator('[data-mig-quantities]:visible').count(),0);assert(!(await submit.isDisabled()));
  await submit.click();await page.getByRole('button',{name:'确认变更',exact:true}).waitFor();assert(plans[1].operations.every(o=>o.profiles.length===0));
  await page.getByRole('button',{name:'取消',exact:true}).click();
  await page.evaluate(uuid=>migLayoutDialog(uuid),a);const old=page.locator('#mig-layout-form');assert.equal(await old.locator('input[type=number]').count(),0);await old.locator('[name=profile-5]').selectOption('2');assert(await old.locator('[name=profile-0] option[value="1"]').evaluate(e=>e.disabled));
  // Fragmented placements can fail even when summed memory/capacity looks sufficient.
  assert.equal(await page.evaluate(()=>migCountsFit([{id:1,max_instances:2,size:2,starts:[0,3]}],{1:2})),true);
  assert.equal(await page.evaluate(()=>migCountsFit([{id:1,max_instances:2,size:2,starts:[0,1]}],{1:2})),false);
  assert.deepEqual(errors,[]);console.log('PASS MIG selection browser: per-GPU driver limits, quantity dropdowns, mixed-layout exclusions, summaries, multi-card payloads, full/clear modes, legacy dialog. All APIs mocked; no execution.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e.stack);process.exit(1)});
