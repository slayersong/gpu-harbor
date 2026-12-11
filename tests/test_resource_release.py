import copy

import pytest
from test_node_worker import worker, container, GPU, MIG

MIG2='MIG-11111111-2222-3333-4444-555555555555'


def service(sid, running, refs):
    return {'id':sid,'name':'Model '+sid,'container':sid,'running':running,'gpu_refs':refs,'allow_start':True}


def resource(rid=GPU):
    return {'id':rid,'gpu_uuid':GPU,'kind':'gpu' if rid==GPU else 'mig','memory_mib':32000 if rid==GPU else 16000}


def annotate(services, resources=None, pids=None, containers=None, reservations=None, errors=None, visibility_only=()):
    resources=resources or [resource()]
    cards=[{'uuid':GPU,'index':0,'processes':[{'pid':p} for p in pids or []]}]
    worker.annotate_allocations(cards,resources,services,containers or [],errors or [],reservations or [],visibility_only)
    return resources


def test_stopped_binding_releases_quota_without_erasing_target():
    services=[service('A',False,[GPU])]
    r=annotate(services)[0]
    assert r['services']==[] and r['inactive_bindings']==['A']
    assert r['allocation_state']=='free'
    assert services[0]['gpu_refs']==[GPU] and services[0]['allocation_state']=='released'
    assert services[0]['can_start']


def test_running_model_reserves_quota_even_before_allocating_vram():
    services=[service('A',True,[GPU]),service('B',False,[GPU])]
    r=annotate(services)[0]
    assert r['allocation_state']=='allocated' and r['services']==['A']
    assert r['inactive_bindings']==['B']
    assert not services[1]['can_start'] and 'Model A' in services[1]['start_block_reason']


def test_stopped_old_model_does_not_stop_new_owner_using_other_mig():
    services=[service('A',True,[MIG]),service('B',False,[MIG]),service('C',False,[MIG2])]
    runtime=[{'name':'A','gpu_refs':[MIG],'pids':{'101'}}]
    resources=annotate(services,[resource(MIG),resource(MIG2)],['101'],runtime)
    assert resources[0]['services']==['A'] and resources[1]['allocation_state']=='free'
    assert not services[1]['can_start'] and services[2]['can_start']


def test_gpu_visibility_alone_is_not_allocation():
    visibility=[{'name':'hami','gpu_refs':['all'],'pids':{'100','101'}}]
    r=annotate([service('A',False,[GPU])],containers=visibility,visibility_only=['hami'])[0]
    assert r['allocation_state']=='free' and r['visible_containers']==['hami']


def test_actual_external_or_unknown_gpu_process_still_blocks():
    external=[{'name':'external','gpu_refs':['all'],'pids':{'101'}}]
    r=annotate([],pids=['101'],containers=external)[0]
    assert r['allocation_state']=='blocked' and 'external' in r['blockers'][0]
    r=annotate([],pids=['999'])[0]
    assert r['allocation_state']=='blocked' and '999' in r['blockers'][0]


def test_unknown_starting_container_blocks_even_before_cuda_allocates_memory():
    c=[{'name':'unknown-nim','gpu_refs':[GPU],'pids':{'101'}}]
    r=annotate([],containers=c)[0]
    assert r['allocation_state']=='blocked' and '待确认' in r['blockers'][0]
    r=annotate([],pids=['101'],containers=c,visibility_only=['unknown-nim'])[0]
    assert r['allocation_state']=='blocked' and '正在使用' in r['blockers'][0]


def test_reservations_and_failed_runtime_scan_fail_closed():
    r=annotate([],reservations=[{'resource_id':GPU,'reason':'Kubernetes pool'}])[0]
    assert r['allocation_state']=='blocked' and 'Kubernetes' in r['blockers'][0]
    r=annotate([],errors=['Docker进程检查失败'])[0]
    assert r['allocation_state']=='blocked'


def test_old_mig_binding_cannot_start_after_repartition():
    services=[service('old',False,[MIG])]
    annotate(services,[resource(MIG2)])
    assert services[0]['allocation_state']=='invalid_binding'
    assert not services[0]['can_start']


@pytest.mark.parametrize('field,value',[('Running',True),('Paused',True),('Restarting',True),('Status','restarting')])
def test_transitional_containers_do_not_release_quota(field,value):
    c={'State':{field:value}}
    assert worker.allocation_active(c)


def lifecycle_setup(monkeypatch, running=False):
    definitions={'A':{'container':'A','allow_start':True,'allow_stop':True},'B':{'container':'B','allow_start':True,'allow_stop':True}}
    containers={'A':container('A'),'B':container('B')}
    for c in containers.values():c['State'].update(Running=False,Status='exited')
    if running:containers['A']['State'].update(Running=True,Status='running')
    monkeypatch.setattr(worker,'config',lambda:{'services':definitions})
    monkeypatch.setattr(worker,'definitions',lambda cfg:definitions)
    monkeypatch.setattr(worker,'inspect',lambda name:copy.deepcopy(containers[name]))
    def snapshot():
        services=[service(k,worker.allocation_active(v),[GPU]) for k,v in containers.items()]
        resources=annotate(services)
        return {'gpus':[{'uuid':GPU,'index':0}],'resources':resources,'services':services}
    monkeypatch.setattr(worker,'snapshot',snapshot)
    calls=[]
    def command(*args,**kwargs):
        calls.append(args)
        containers[args[2]]['State'].update(Running=args[1]=='start',Status='running' if args[1]=='start' else 'exited')
        return ''
    monkeypatch.setattr(worker,'command',command)
    return containers,calls,snapshot


def test_new_owner_blocks_restart_even_if_old_preview_was_free(monkeypatch):
    containers,calls,_=lifecycle_setup(monkeypatch)
    plan=worker.lifecycle_plan({'service_id':'A','action':'start'})
    containers['B']['State'].update(Running=True,Status='running')
    with pytest.raises(ValueError,match='Model B'):
        worker.lifecycle_apply({**plan})
    assert calls==[]


def test_stop_releases_then_start_rechecks_and_reclaims(monkeypatch):
    containers,calls,snapshot=lifecycle_setup(monkeypatch,running=True)
    plan=worker.lifecycle_plan({'service_id':'A','action':'stop'})
    assert worker.lifecycle_apply(plan)['ok']
    assert snapshot()['resources'][0]['allocation_state']=='free'
    plan=worker.lifecycle_plan({'service_id':'B','action':'start'})
    assert worker.lifecycle_apply(plan)['ok']
    assert snapshot()['resources'][0]['services']==['B']
    with pytest.raises(ValueError,match='Model B'):worker.lifecycle_plan({'service_id':'A','action':'start'})


def test_unidentified_binding_cannot_bypass_start_checks():
    services=[service('A',False,[])]
    annotate(services)
    assert not services[0]['can_start']
    with pytest.raises(ValueError,match='未识别原GPU绑定'):
        worker.bound_resources([], [resource()])


def test_unreadable_registered_service_blocks_reassignment():
    services=[service('A',None,[]),service('B',False,[GPU])]
    r=annotate(services)[0]
    assert r['allocation_state']=='blocked'
    assert not services[1]['can_start']
