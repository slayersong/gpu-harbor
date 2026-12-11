import copy
import importlib.util
import json
from pathlib import Path

import pytest
from scripts import mig_helper

spec=importlib.util.spec_from_file_location('node_worker',Path(__file__).parents[1]/'scripts/node_worker.py')
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
GPU='GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
GPU2='GPU-11111111-2222-3333-4444-555555555555'
MIG='MIG-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'


def container(name='nim',resource=GPU):
    return {'Id':'container-'+name,'Name':'/'+name,'Created':'date','Image':'sha256:cached',
            'State':{'Running':True,'Status':'running','Pid':123,'StartedAt':'start','FinishedAt':'finish'},
            'Config':{'Image':'public-image:tag','Hostname':'old','Env':['AUTH_SECRET=keep-on-node','NVIDIA_VISIBLE_DEVICES=all','NIM_MODEL_PROFILE=old-profile'],
                      'Labels':{},'Volumes':{'/cache':{}}},
            'HostConfig':{'Memory':8*1024*1024,'NetworkMode':'default','DeviceRequests':[{'DeviceIDs':[resource],'Capabilities':[['gpu']]}],
                          'PortBindings':{'8000/tcp':[{'HostIp':'127.0.0.1','HostPort':'18084'}]},'Binds':['/cache:/cache']},
            'Mounts':[{'Type':'bind','Source':'/models','Destination':'/models','RW':False,'Propagation':'rprivate'},
                      {'Type':'volume','Name':'persistent-cache','Destination':'/cache','RW':True}]}


def setup_batch(monkeypatch):
    services={'one':{'container':'nim1','allow_stop':True},'two':{'container':'nim2','allow_stop':True}}
    containers={'nim1':container('nim1',GPU),'nim2':container('nim2',GPU2)}
    def service(sid,name,gpu):
        return {'id':sid,'name':name,'container':name,'running':True,'gpu_refs':[gpu],'fingerprint':'stable','state':'ready'}
    snap={'mig_available':True,'gpus':[{'uuid':g,'supported':True,'mode':'Enabled','pending_mode':'Enabled','migs':[],
          'profiles':[],'policy':{'allow_changes':True,'maintenance':True}} for g in [GPU,GPU2]],
          'services':[service('one','nim1',GPU),service('two','nim2',GPU2)]}
    monkeypatch.setattr(worker,'config',lambda:{'services':services})
    monkeypatch.setattr(worker,'definitions',lambda cfg:services)
    monkeypatch.setattr(worker,'snapshot',lambda:copy.deepcopy(snap))
    monkeypatch.setattr(worker,'inspect',lambda name:copy.deepcopy(containers[name]))
    monkeypatch.setattr(worker,'discovery',lambda:mig_helper)
    commands=[]
    def command(*args,**kwargs):
        commands.append(args)
        if args[1:]==('ps','-q'):return 'id1\nid2\n'
        if args[1]=='inspect':return json.dumps([containers['nim1' if args[2]=='id1' else 'nim2']])
        return ''
    monkeypatch.setattr(worker,'command',command)
    return services,snap,commands


def test_nim_cards_allowed_after_confirmation_stops_before_mig(monkeypatch):
    _,_,commands=setup_batch(monkeypatch)
    operations=[{'gpu_uuid':g,'mode':'full','profiles':[]} for g in [GPU,GPU2]]
    plan=worker.batch_plan({'operations':operations})
    assert len(plan['affected_services'])==2
    calls=[]
    def mig(req):
        calls.append((req['action'],req['gpu_uuid'],len([x for x in commands if x[1]=='stop'])))
        return {'fingerprint':'live'} if req['action']=='plan' else {'ok':True}
    monkeypatch.setattr(worker,'mig_call',mig)
    result=worker.batch_apply({'operations':operations,'fingerprint':plan['fingerprint']})
    assert result['ok'] and result['stopped_services']==['one','two']
    assert all(stops==2 for _,_,stops in calls)
    assert [gpu for action,gpu,_ in calls if action=='apply']==[GPU,GPU2]


def test_protected_card_and_unapproved_dependency_fail_before_stop(monkeypatch):
    services,snap,commands=setup_batch(monkeypatch)
    req={'operations':[{'gpu_uuid':GPU,'mode':'full'}]}
    services['one']['allow_stop']=False
    with pytest.raises(ValueError,match='未授权暂停'):worker.batch_plan(req)
    services['one']['allow_stop']=True;snap['gpus'][0]['policy']['allow_changes']=False
    with pytest.raises(ValueError,match='不能先停止'):worker.batch_plan(req)
    assert not any(x[1]=='stop' for x in commands)


def test_batch_does_not_resume_stopped_services_after_hardware_failure(monkeypatch):
    _,_,commands=setup_batch(monkeypatch)
    req={'operations':[{'gpu_uuid':GPU,'mode':'full'},{'gpu_uuid':GPU2,'mode':'full'}]}
    plan=worker.batch_plan(req)
    def mig(request):
        if request['action']=='plan':raise ValueError('unknown GPU holder')
        raise AssertionError('apply must not run')
    monkeypatch.setattr(worker,'mig_call',mig)
    result=worker.batch_apply({**req,'fingerprint':plan['fingerprint']})
    assert not result['ok'] and result['stopped_services']==['one','two']
    assert not any(x[1]=='start' for x in commands)


def test_device_request_takes_precedence_over_image_default_env():
    assert worker.gpu_refs(container(resource=MIG))==[MIG]


def test_clone_payload_preserves_cached_image_mounts_env_and_limits(monkeypatch):
    source=container()
    monkeypatch.setattr(worker,'inspect',lambda name:copy.deepcopy(source))
    payload,_=worker.replica_payload({'container':'nim','container_port':8000,'auto_profile':True},{'id':MIG},'new-replica',{})
    assert payload['Image']=='sha256:cached'
    assert payload['HostConfig']['Memory']==source['HostConfig']['Memory']
    assert payload['HostConfig']['DeviceRequests'][0]['DeviceIDs']==[MIG]
    assert payload['Env']==['AUTH_SECRET=keep-on-node']
    assert payload['HostConfig']['PortBindings']=={'8000/tcp':[{'HostIp':'127.0.0.1','HostPort':''}]}
    assert {x['Source'] for x in payload['HostConfig']['Mounts']}=={'/models','persistent-cache'}
    assert 'Binds' not in payload['HostConfig']


@pytest.mark.parametrize('field,value',[('Privileged',True),('AutoRemove',True),('NetworkMode','custom-net'),('ContainerIDFile','/tmp/id')])
def test_unsupported_clone_configuration_rejected(monkeypatch,field,value):
    source=container();source['HostConfig'][field]=value
    monkeypatch.setattr(worker,'inspect',lambda name:source)
    with pytest.raises(ValueError):worker.replica_payload({'container':'nim'},{'id':MIG},'new',{})


def test_lifecycle_fingerprint_ignores_health_log_timestamps():
    item={'container':'nim'};a=container();b=copy.deepcopy(a)
    a['State']['Health']={'Log':[{'Start':'old'}]};b['State']['Health']={'Log':[{'Start':'new'}]}
    assert worker.container_fingerprint(item,a)==worker.container_fingerprint(item,b)
    b['State']['Running']=False
    assert worker.container_fingerprint(item,a)!=worker.container_fingerprint(item,b)


def test_replica_start_failure_keeps_managed_record(monkeypatch):
    template={'container':'nim','alias':'demo','served_name':'org/model','allow_create':True}
    monkeypatch.setattr(worker,'config',lambda:{'templates':{'template':template}})
    monkeypatch.setattr(worker,'replica_plan',lambda req:{'template_id':'template','resource':{'id':MIG},'fingerprint':'fingerprint'})
    monkeypatch.setattr(worker,'replica_payload',lambda *args:({'Image':'sha256:cached'},{}))
    monkeypatch.setattr(worker,'state',lambda:{})
    saved=[];monkeypatch.setattr(worker,'save_state',lambda value:saved.append(copy.deepcopy(value)))
    def api(path,body):
        if '/create' in path:return {'Id':'created'}
        raise ValueError('start failure')
    monkeypatch.setattr(worker,'docker_api',api)
    result=worker.replica_apply({'fingerprint':'fingerprint'})
    assert not result['ok'] and result['service_id'] in saved[0]
    assert 'AUTH_SECRET' not in json.dumps(result)


def setup_replica(monkeypatch):
    template={'container':'template','alias':'demo','served_name':'org/model','allow_create':True,
              'min_memory_mib':15000,'resource_kinds':['mig'],'gpu_products':['GPU']}
    snap={'gpus':[{'uuid':GPU,'name':'GPU','processes':[]}],
          'resources':[{'id':MIG,'gpu_uuid':GPU,'kind':'mig','memory_mib':16032,'services':[]}]}
    monkeypatch.setattr(worker,'config',lambda:{'templates':{'template':template}})
    monkeypatch.setattr(worker,'snapshot',lambda:copy.deepcopy(snap))
    monkeypatch.setattr(worker,'inspect',lambda name:container('template'))
    monkeypatch.setattr(worker,'command',lambda *args,**kwargs:'')
    return template,snap


def test_replica_plan_checks_resource_and_keeps_secrets_on_node(monkeypatch):
    setup_replica(monkeypatch)
    result=worker.replica_plan({'template_id':'template','resource_id':MIG})
    assert result['resource_id']==MIG and result['host_memory_bytes']==8*1024*1024
    assert result['host_available_bytes']>result['host_memory_bytes']
    assert 'keep-on-node' not in json.dumps(result)


@pytest.mark.parametrize('field,value',[('min_memory_mib',20000),('resource_kinds',['gpu']),('gpu_products',['wrong']),('allow_create',False)])
def test_replica_rejects_incompatible_template_before_creating(monkeypatch,field,value):
    template,_=setup_replica(monkeypatch);template[field]=value
    with pytest.raises(ValueError):worker.replica_plan({'template_id':'template','resource_id':MIG})


def test_replica_rejects_occupied_resource_and_unknown_gpu_process(monkeypatch):
    _,snap=setup_replica(monkeypatch);snap['resources'][0]['services']=['busy']
    with pytest.raises(ValueError,match='已分配'):worker.replica_plan({'template_id':'template','resource_id':MIG})
    snap['resources'][0]['services']=[];snap['resources'][0]['blockers']=['存在未登记的非容器GPU占用']
    with pytest.raises(ValueError,match='非容器'):worker.replica_plan({'template_id':'template','resource_id':MIG})


def test_dynamic_port_is_refreshed_after_replica_restart():
    item={'created_by_harbor':True,'container_port':8000,'port':12345}
    c=container();c['NetworkSettings']={'Ports':{'8000/tcp':[{'HostPort':'54321'}]}}
    assert worker.live_endpoint(item,c)['port']==54321
    assert item['port']==12345


def test_proxy_does_not_allow_arbitrary_http_paths(monkeypatch):
    monkeypatch.setattr(worker,'config',lambda:{})
    monkeypatch.setattr(worker,'definitions',lambda cfg:{'nim':{'served_name':'org/model'}})
    with pytest.raises(ValueError,match='接口无效'):worker.proxy({'service_id':'nim','path':'/admin'})


def test_gpu_without_mig_support_remains_whole_card_resource(monkeypatch):
    monkeypatch.setattr(worker,'config',lambda:{'services':{},'templates':{}})
    monkeypatch.setattr(worker,'definitions',lambda cfg:{})
    def unavailable(request):raise ValueError('not installed')
    monkeypatch.setattr(worker,'mig_call',unavailable)
    class Discovery:
        def inventory(self):
            return [{'uuid':GPU,'name':'Non-MIG GPU','mode':'N/A','pending_mode':'N/A','supported':False,'migs':[],'memory_total_mib':24000}]
    monkeypatch.setattr(worker,'discovery',lambda:Discovery())
    monkeypatch.setattr(worker,'command',lambda *args,**kwargs:'')
    snap=worker.snapshot()
    assert snap['resources'][0]['id']==GPU and snap['resources'][0]['kind']=='gpu'
    assert snap['resources'][0]['services']==[] and snap['resources'][0]['allocation_state']=='free'


def test_batch_rejects_injected_hardware_actions_before_any_command(monkeypatch):
    calls=[]
    monkeypatch.setattr(worker,'mig_call',lambda request:calls.append(request))
    with pytest.raises(ValueError,match='未允许'):
        worker.batch_plan({'operations':[{'gpu_uuid':GPU,'mode':'full','action':'apply'}]})
    with pytest.raises(ValueError,match='格式无效'):
        worker.batch_plan({'operations':[{'gpu_uuid':GPU,'mode':'partition','profiles':'5,5'}]})
    assert not calls
