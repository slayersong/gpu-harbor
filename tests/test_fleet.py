import asyncio
import base64
import copy
import hashlib
import json
import os
import time

os.environ['CONSOLE_TEST'] = '1'
os.environ['CONSOLE_ALLOWED_HOSTS'] = 'testserver'

import httpx
import pytest
from fastapi.testclient import TestClient
from gpuconsole.fleet import Fleet
from gpuconsole.main import create_app
from test_console import FakeCluster

GPU = 'GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'


class Pipe:
    def __init__(self, process):
        self.process, self.data = process, b''
    def write(self, data):
        self.data += data
    async def drain(self):
        pass
    def close(self):
        request = json.loads(self.data)
        assert request['path'] in ['/v1/chat/completions', '/v1/completions']
        value = {'choices': [{'message': {'content': self.process.node}}], 'usage': {'prompt_tokens': 3, 'completion_tokens': 1}}
        if request['body'].get('stream'):
            raw = b'data: ' + json.dumps(value).encode() + b'\n\ndata: [DONE]\n\n'
        else:
            raw = json.dumps(value).encode()
        events = [{'status': 200, 'content_type': 'text/event-stream' if request['body'].get('stream') else 'application/json'},
                  {'chunk': base64.b64encode(raw).decode()}, {'end': True}]
        for event in events:
            self.process.stdout.feed_data(json.dumps(event).encode() + b'\n')
        self.process.stdout.feed_eof()


class Process:
    def __init__(self, node):
        self.node, self.returncode = node, 0
        self.stdout = asyncio.StreamReader()
        self.stdin = Pipe(self)
    async def wait(self):
        return 0
    def kill(self):
        self.returncode = 0
    def terminate(self):
        self.returncode = 0


class FakeFleet(Fleet):
    def __init__(self, directory):
        super().__init__(directory)
        self.calls, self.dispatched, self.offline = [], [], set()
        self.revision, self.fail_apply = 1, False
    def nodes(self):
        return [{'id': x, 'name': x, 'transport': 'local'} for x in ['a', 'b']]
    async def spawn(self, node_id):
        self.dispatched.append(node_id)
        return Process(node_id)
    async def call(self, node_id, request):
        self.calls.append((node_id, request))
        if node_id in self.offline:
            raise ValueError('offline')
        op = request['op']
        if op == 'snapshot':
            return {'gpus': [{'uuid': GPU, 'name': 'GPU'}], 'resources': [], 'templates': [], 'mig_available': True,
                    'services': [{'id': 'nim', 'container': 'nim-'+node_id, 'name': 'NIM '+node_id, 'state': 'ready', 'running': True,
                                  'gpu_refs': [GPU], 'alias': 'demo', 'served_name': 'org/model', 'allow_start': True, 'allow_stop': True}]}
        if op == 'lifecycle_plan':
            return {'service_id': request['service_id'], 'action': request['action'], 'container': 'nim-'+node_id, 'fingerprint': str(self.revision)}
        if op == 'batch_plan':
            return {'operations': request['operations'], 'layouts': request['operations'], 'fingerprint': str(self.revision),
                    'affected_services': [{'id': 'nim', 'name': 'NIM '+node_id, 'container': 'nim-'+node_id, 'gpu_refs': [GPU]}]}
        if op == 'replica_plan':
            return {**{k:v for k,v in request.items() if k!='op'}, 'alias': 'demo', 'served_name': 'org/model',
                    'fingerprint': str(self.revision), 'host_memory_bytes': 8, 'host_available_bytes': 12}
        if op.endswith('_apply'):
            return {'ok': not self.fail_apply, 'stopped_services': ['nim']}
        raise AssertionError(op)


@pytest.fixture
def fleet_rig(tmp_path):
    fleet = FakeFleet(tmp_path)
    app = create_app(tmp_path, FakeCluster(), poll=False, fleet_manager=fleet)
    with TestClient(app) as client:
        auth = client.post('/api/login', json={'username':'admin','password':'admin'}, headers={'X-Harbor-Client':'console'}).json()
        headers = {'X-Harbor-Client':'console','X-CSRF-Token':auth['csrf']}
        password = 'A unique fleet password!'
        assert client.post('/api/password', headers=headers, json={'current_password':'admin','new_password':password,'confirm_password':password}).status_code==200
        auth = client.post('/api/login', json={'username':'admin','password':password}, headers={'X-Harbor-Client':'console'}).json()
        headers['X-CSRF-Token'] = auth['csrf']
        yield client, headers, fleet, app.state.store


def key(client, headers, models):
    cid=client.post('/api/clients',headers=headers,json={'name':'client-'+str(time.time())}).json()['id']
    response=client.post('/api/keys',headers=headers,json={'client_id':cid,'name':'ComfyUI','models':models})
    assert response.status_code==200,response.text
    return response.json()['api_key']


def test_fleet_gateway_shared_alias_scopes_round_robin_and_sse(fleet_rig):
    c, headers, fleet, store = fleet_rig
    token=key(c,headers,['nim:demo'])
    auth={'Authorization':'Bearer '+token}
    assert c.get('/v1/models',headers=auth).json()['data'][0]['id']=='demo'
    body={'model':'demo','messages':[{'role':'user','content':'do not persist this prompt'}]}
    first=c.post('/v1/chat/completions',headers=auth,json=body)
    second=c.post('/v1/chat/completions',headers=auth,json=body)
    assert first.status_code==second.status_code==200
    assert [first.json()['choices'][0]['message']['content'],second.json()['choices'][0]['message']['content']]==['a','b']
    streamed=c.post('/v1/chat/completions',headers=auth,json={**body,'stream':True})
    assert streamed.status_code==200 and '[DONE]' in streamed.text
    legacy=key(c,headers,['qwen3-4b'])
    assert c.post('/v1/chat/completions',headers={'Authorization':'Bearer '+legacy},json=body).status_code==403
    assert all(v==0 for v in fleet.inflight.values())
    calls=store.rows('SELECT * FROM calls')
    assert len(calls)==3 and all(x['status']==200 for x in calls)
    assert 'do not persist this prompt' not in json.dumps(calls)


def test_offline_node_retains_metadata_and_is_not_routed(fleet_rig):
    c, headers, fleet, _ = fleet_rig
    assert len(c.get('/api/fleet').json()['nodes'])==2
    fleet.offline.add('a');fleet.cached=None
    # Preserve last known metadata when a previously connected node goes offline.
    # Keep its previous snapshot to emulate the actual refresh cycle.
    fleet.offline.clear();asyncio.run(fleet.snapshot(force=True));fleet.offline.add('a')
    snap=asyncio.run(fleet.snapshot(force=True))
    a=next(n for n in snap['nodes'] if n['id']=='a')
    assert not a['online'] and a['services'][0]['state']=='offline'
    token=key(c,headers,['nim:demo'])
    r=c.post('/v1/chat/completions',headers={'Authorization':'Bearer '+token},json={'model':'demo','messages':[]})
    assert r.status_code==200 and fleet.dispatched[-1]=='b'


def test_mig_batch_explicit_stop_confirmation_targets_and_single_use(fleet_rig):
    c,h,fleet,_=fleet_rig
    request={'kind':'mig_batch','operations':[{'node_id':n,'gpu_uuid':GPU,'mode':'full','profiles':[]} for n in ['a','b']]}
    plan=c.post('/api/fleet/plans',headers=h,json=request).json()
    assert len(plan['affected_services'])==2
    url='/api/fleet/plans/'+plan['plan_id']+'/execute'
    assert c.post(url,headers=h,json={'targets':plan['targets'],'confirmation':'确认变更'}).status_code==400
    assert not any(r['op'].endswith('_apply') for _,r in fleet.calls)
    assert c.post(url,headers=h,json={'targets':plan['targets'][:1],'confirmation':'确认变更','stop_services':True}).status_code==400
    result=c.post(url,headers=h,json={'targets':plan['targets'],'confirmation':'确认变更','stop_services':True})
    assert result.status_code==200 and result.json()['ok']
    assert [n for n,r in fleet.calls if r['op']=='batch_apply']==['a','b']
    assert c.post(url,headers=h,json={'targets':plan['targets'],'confirmation':'确认变更','stop_services':True}).status_code==409


def test_all_nodes_revalidated_before_any_stop_and_partial_failure(fleet_rig):
    c,h,fleet,_=fleet_rig
    body={'kind':'mig_batch','operations':[{'node_id':n,'gpu_uuid':GPU,'mode':'full'} for n in ['a','b']]}
    plan=c.post('/api/fleet/plans',headers=h,json=body).json();fleet.revision+=1
    confirm={'targets':plan['targets'],'confirmation':'确认变更','stop_services':True}
    assert c.post('/api/fleet/plans/'+plan['plan_id']+'/execute',headers=h,json=confirm).status_code==409
    assert not any(r['op'].endswith('_apply') for _,r in fleet.calls)
    plan=c.post('/api/fleet/plans',headers=h,json=body).json();fleet.fail_apply=True
    confirm['targets']=plan['targets']
    result=c.post('/api/fleet/plans/'+plan['plan_id']+'/execute',headers=h,json=confirm).json()
    assert not result['ok'] and len(result['results'])==1


def test_replica_batch_checks_duplicates_and_total_host_memory(fleet_rig):
    c,h,_,_=fleet_rig
    allocations=[{'node_id':'a','template_id':'template','resource_id':'MIG-'+str(i)} for i in [1,2]]
    r=c.post('/api/fleet/plans',headers=h,json={'kind':'replicas','allocations':allocations})
    assert r.status_code==409 and '内存' in r.json()['detail']
    allocations[1]['node_id']='b'
    plan=c.post('/api/fleet/plans',headers=h,json={'kind':'replicas','allocations':allocations}).json()
    assert len(plan['tasks'])==2
    allocations[1]=allocations[0]
    assert c.post('/api/fleet/plans',headers=h,json={'kind':'replicas','allocations':allocations}).status_code==409


def test_ssh_arguments_host_key_verification_and_injection(tmp_path):
    f=Fleet(tmp_path)
    node={'id':'remote','transport':'ssh','host':'10.2.3.4','user':'worker','identity_file':'/private/key','known_hosts_file':'/private/known_hosts'}
    args=f.argv(node)
    assert 'StrictHostKeyChecking=yes' in args and 'BatchMode=yes' in args
    assert args[-1]=='/usr/bin/python3 -I /usr/local/libexec/gpu-harbor-node.py'
    for host in ['-oProxyCommand=bad','host;id','host\nwhoami']:
        with pytest.raises(ValueError):f.argv({**node,'host':host})
    path=tmp_path/'nodes.json';path.write_text(json.dumps({'nodes':[node,node]}));path.chmod(0o600)
    with pytest.raises(ValueError):f.nodes()


def test_inflight_balancing_and_release_on_close(tmp_path):
    async def run():
        f=FakeFleet(tmp_path)
        a=await f.proxy('nim:demo',{'messages':[]},'/v1/chat/completions')
        b=await f.proxy('nim:demo',{'messages':[]},'/v1/chat/completions')
        assert f.dispatched==['a','b']
        assert sum(f.inflight.values())==2
        await a.aclose();await b.aclose()
        assert sum(f.inflight.values())==0
    asyncio.run(run())
