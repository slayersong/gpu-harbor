import copy

import pytest
from test_console import rig
from test_mig import helper, card, enable
from test_node_worker import worker, setup_batch, GPU, container


@pytest.mark.parametrize('mode,current,ids', [
    ('full', [], []),
    ('partition', ['1g.16gb','1g.16gb'], [5,5]),
    ('clear', [], []),
])
def test_root_refuses_noop_before_holders_or_commands(monkeypatch, mode, current, ids):
    gpu=card()
    if mode!='full':gpu['mode']=gpu['pending_mode']='Enabled'
    gpu['migs']=[{'profile':p,'uuid':str(i)} for i,p in enumerate(current)]
    enable(monkeypatch,gpu)
    monkeypatch.setattr(helper,'holders',lambda _:pytest.fail('must reject before handles check'))
    monkeypatch.setattr(helper,'command',lambda *a,**kw:pytest.fail('must not execute hardware commands'))
    with pytest.raises(helper.Refused,match='无需变更'):
        helper.prepare({'gpu_uuid':gpu['uuid'],'mode':mode,'profiles':ids})


@pytest.mark.parametrize('mode,profiles,migs',[
    ('full',[],[]),('partition',[5,5],[{'profile':'1g.16gb'},{'profile':'1g.16gb'}]),('clear',[],[]),
])
def test_worker_refuses_noop_before_stopping_models(monkeypatch,mode,profiles,migs):
    _,snap,commands=setup_batch(monkeypatch)
    gpu=snap['gpus'][0];gpu['migs']=migs
    if mode=='full':gpu['mode']=gpu['pending_mode']='Disabled'
    gpu['profiles']=card()['profiles']
    monkeypatch.setattr(worker,'mig_call',lambda _:pytest.fail('no hardware call'))
    with pytest.raises(ValueError,match='无需变更'):
        worker.batch_apply({'operations':[{'gpu_uuid':GPU,'mode':mode,'profiles':profiles}],'fingerprint':'anything'})
    assert not any(c[1]=='stop' for c in commands)


def test_layout_comparison_counts_profiles_and_does_not_treat_large_mig_as_full():
    gpu=card();gpu['mode']=gpu['pending_mode']='Enabled';gpu['migs']=[{'profile':'2g.32gb'}]
    assert helper.is_current_layout(gpu,'partition',[0])
    assert not helper.is_current_layout(gpu,'full',[])
    assert not helper.is_current_layout(gpu,'partition',[5,5])
    gpu['pending_mode']='Disabled'
    assert not helper.is_current_layout(gpu,'partition',[0])


def test_visibility_only_container_is_not_automatically_stopped_but_real_process_blocks(monkeypatch):
    _,snap,commands=setup_batch(monkeypatch)
    original=worker.config
    monkeypatch.setattr(worker,'config',lambda:{**original(),'visibility_only_containers':['outer']})
    base_command=worker.command
    def command(*args,**kwargs):
        if args[1]=='ps':return 'outer-id'
        if args[1]=='inspect':
            import json
            return json.dumps([container('outer',GPU)])
        if args[1]=='top':return 'PID\n555'
        return base_command(*args,**kwargs)
    monkeypatch.setattr(worker,'command',command)
    req={'operations':[{'gpu_uuid':GPU,'mode':'full'}]}
    assert worker.batch_plan(req)['affected_services'][0]['id']=='one'
    snap['gpus'][0]['processes']=[{'pid':'555'}]
    with pytest.raises(ValueError,match='正在使用'):worker.batch_plan(req)
    assert not any(c[1]=='stop' for c in commands)


def test_local_docs_are_authenticated_allowlisted_and_have_no_repository_redirect(rig):
    c,headers,*_=rig
    for slug in ['multi-node-model-pool','mig-quantity-selector','resource-allocation','mig-maintenance-state']:
        response=c.get('/guide/'+slug)
        assert response.status_code==200
        assert 'github.com' not in response.text and 'slayersong' not in response.text
        assert '返回GPU Harbor' in response.text
    assert c.get('/guide/unknown').status_code==404
    c.cookies.clear()
    redirect=c.get('/guide/multi-node-model-pool', follow_redirects=False)
    assert redirect.status_code==303
    assert redirect.headers['location']=='/?guide=multi-node-model-pool'
    assert c.get('/guide/unknown', follow_redirects=False).status_code==404


@pytest.mark.parametrize('handles,allowed', [
    ([{'pid':'555','name':'coroot-node-agent.service'}],False),
    ([{'pid':'555','name':'model-process'}],True),
    (None,False),
])
def test_foreign_handles_refused_before_pause_but_confirmed_model_handles_allowed(monkeypatch,handles,allowed):
    _,snap,commands=setup_batch(monkeypatch)
    snap['gpus'][0]['device_holders']=handles
    base_command=worker.command
    def command(*args,**kwargs):
        if args[1]=='top':return 'PID\n'+('555' if allowed else '123')
        return base_command(*args,**kwargs)
    monkeypatch.setattr(worker,'command',command)
    req={'operations':[{'gpu_uuid':GPU,'mode':'full'}]}
    if allowed:assert worker.batch_plan(req)['affected_services']
    else:
        with pytest.raises(ValueError,match='句柄'):worker.batch_plan(req)
    assert not any(c[1]=='stop' for c in commands)
