import copy
import json
import os
import time
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

os.environ['CONSOLE_TEST'] = '1'
os.environ['CONSOLE_ALLOWED_HOSTS'] = 'testserver'

import httpx
import pytest
from fastapi.testclient import TestClient
from gpuconsole.cluster import Cluster, MODELS
from gpuconsole.main import create_app


class FakeCluster(Cluster):
    def __init__(self):
        super().__init__()
        self.commands = []
        self.state = {'sampled_at': time.time(), 'errors': [],
            'gpus': [{'uuid': 'GPU-test', 'memory_total_mib': 32623}],
            'migs': [{'uuid': 'MIG-test-1', 'parent': 'GPU-test', 'model': None}, {'uuid': 'MIG-test-2', 'parent': 'GPU-test', 'model': None}],
            'node': {'ready': True, 'cpu_reserved': 4, 'cpu_total': 16, 'memory_reserved': 8*1024**3, 'memory_total': 32*1024**3},
            'models': [{**v, 'id': k, 'state': 'ready', 'replicas': 1, 'ready': 1, 'resource_version': '123', 'memory_request': 8*1024**3, 'cpu_request': 1, 'gpu_uuid': None, '_upstream': 'http://model-internal:8000'} for k, v in MODELS.items()]}

    async def refresh(self):
        return self.public_state()

    async def kubectl(self, *args):
        self.commands.append(args)
        return ''


@pytest.fixture
def rig(tmp_path, monkeypatch):
    credentials = tmp_path / 'nim.json'
    credentials.write_text(json.dumps({'models': [{'service': m['deployment'], 'api_key': 'internal-secret'} for m in MODELS.values()]}))
    monkeypatch.setenv('NIM_CREDENTIALS', str(credentials))
    cluster = FakeCluster()
    requests = []

    def upstream(request):
        requests.append(request)
        assert request.headers['Authorization'] == 'Bearer internal-secret'
        value = json.loads(request.content)
        if value.get('messages', [{}])[0].get('content') == 'network-error':
            raise httpx.ConnectError('test', request=request)
        if value.get('stream'):
            return httpx.Response(200, headers={'content-type': 'text/event-stream'}, content=b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\ndata: {"choices":[],"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\ndata: [DONE]\n\n')
        return httpx.Response(200, json={'choices': [{'message': {'content': 'hello'}}], 'usage': {'prompt_tokens': 3, 'completion_tokens': 1}})

    app = create_app(tmp_path / 'db', cluster, httpx.MockTransport(upstream), poll=False)
    with TestClient(app) as client:
        creds = {'username': 'admin', 'password': 'admin'}
        response = client.post('/api/login', json=creds, headers={'X-Harbor-Client': 'console'})
        assert response.status_code == 200
        headers = {'X-Harbor-Client': 'console', 'X-CSRF-Token': response.json()['csrf']}
        password = 'Test-console-password-2026'
        changed = client.post('/api/password', json={'current_password': 'admin', 'new_password': password, 'confirm_password': password}, headers=headers)
        assert changed.status_code == 200
        response = client.post('/api/login', json={'username': 'admin', 'password': password}, headers={'X-Harbor-Client': 'console'})
        headers['X-CSRF-Token'] = response.json()['csrf']
        yield client, headers, app.state.store, cluster, requests


def make_key(rig, models=None, rpm=30):
    client, headers, store, _, _ = rig
    user = client.post('/api/clients', json={'name': 'test-'+str(time.time()), 'note': ''}, headers=headers).json()['id']
    response = client.post('/api/keys', json={'client_id': user, 'name': 'ComfyUI', 'models': models or ['qwen3-4b'], 'rpm': rpm, 'concurrency': 1, 'days': 1}, headers=headers)
    assert response.status_code == 200
    return response.json()


def request(key, **extra):
    return {'headers': {'Authorization': 'Bearer '+key['api_key']}, 'json': {'model': 'Qwen/Qwen3-4B-Instruct-2507', 'messages': [{'role': 'user', 'content': 'hello'}], **extra}}


def test_course_reopens_same_llm_key(rig):
    client, admin, _, _, _ = rig
    student, other = make_key(rig), make_key(rig)
    route = '/v1/chat/completions'
    course = {'name': 'Class 1', 'key_ids': [student['id']], 'scopes': ['qwen3-4b']}
    response = client.post('/api/courses', json=course, headers=admin)
    assert response.status_code == 200, response.text
    status = '/api/courses/'+response.json()['id']+'/status'
    for enabled in (False, True, False, True):
        assert client.post(status, json={'enabled': enabled}, headers=admin).status_code == 200
        assert client.post(route, **request(student)).status_code == (200 if enabled else 403)
        models = client.get('/v1/models', headers=request(student)['headers']).json()['data']
        assert bool(models) == enabled
    assert client.post(route, **request(other)).status_code == 200


def test_rename_class_key_preserves_bearer_and_course_membership(rig):
    client, admin, store, _, _ = rig
    key = make_key(rig)
    response = client.post('/api/courses', headers=admin, json={
        'name': 'Grade 1 Class 2', 'key_ids': [key['id']], 'scopes': ['qwen3-4b']})
    assert response.status_code == 200, response.text
    course_id = response.json()['id']
    route = '/api/keys/'+key['id']
    assert client.patch(route, json={'name': 'Grade 1 Class 2 LLM'}).status_code == 403
    result = client.patch(route, headers=admin, json={'name': ' Grade 1 Class 2 LLM '})
    assert result.json() == {'id': key['id'], 'name': 'Grade 1 Class 2 LLM'}
    assert store.rows('SELECT key_id FROM course_keys WHERE course_id=?', (course_id,)) == [{'key_id': key['id']}]
    assert client.post('/v1/chat/completions', **request(key)).status_code == 403
    assert client.post(f'/api/courses/{course_id}/status', json={'enabled': True}, headers=admin).status_code == 200
    assert client.post('/v1/chat/completions', **request(key)).status_code == 200


def test_auth_csrf_and_origin(rig):
    c, headers, store, _, _ = rig
    assert c.post('/api/clients', json={'name': 'bad'}).status_code == 403
    assert c.post('/api/clients', json={'name': 'bad'}, headers={'X-Harbor-Client': 'console'}).status_code == 403
    assert c.post('/api/clients', json={'name': 'bad'}, headers={**headers, 'Origin': 'http://evil.example'}).status_code == 403
    c.cookies.clear()
    assert c.get('/api/overview').status_code == 401


def test_key_scopes_hash_revocation_and_client_isolation(rig):
    c, headers, store, _, seen = rig
    key = make_key(rig)
    listed = c.get('/v1/models', headers=request(key)['headers']).json()['data']
    assert [x['id'] for x in listed] == ['Qwen/Qwen3-4B-Instruct-2507']
    assert c.get('/api/overview', headers=request(key)['headers']).status_code == 200  # browser still has admin cookie
    row = store.rows('SELECT * FROM api_keys')[0]
    assert key['api_key'] not in json.dumps(row)
    forbidden = request(key, model='microsoft/Phi-4-mini-instruct')
    assert c.post('/v1/chat/completions', **forbidden).status_code == 403
    assert c.post('/v1/chat/completions', **request(key)).status_code == 200
    assert json.loads(seen[0].content)['model'] == 'Qwen/Qwen3-4B-Instruct-2507'
    assert c.post('/api/keys/'+key['id']+'/revoke', headers=headers, json={}).status_code == 200
    assert c.get('/v1/models', headers=request(key)['headers']).status_code == 401
    c.cookies.clear()
    assert c.get('/api/overview', headers=request(key)['headers']).status_code == 401


def test_stopped_model_rpm_and_activity(rig):
    c, _, store, cluster, _ = rig
    cluster.state['models'][0]['state'] = 'stopped'
    key = make_key(rig, rpm=1)
    assert c.post('/v1/chat/completions', **request(key)).status_code == 503
    assert c.post('/v1/chat/completions', **request(key)).status_code == 429
    state = store.activity()
    assert state['stats']['active_clients'] == 1
    assert state['stats']['inflight'] == 0
    assert state['stats']['failed'] == 1
    assert store.rows('SELECT input_tokens FROM calls')[0]['input_tokens'] is None


def test_stream_usage_and_upstream_failure_releases_slot(rig):
    c, _, store, _, _ = rig
    key = make_key(rig)
    response = c.post('/v1/chat/completions', **request(key, stream=True))
    assert response.status_code == 200 and '[DONE]' in response.text
    row = store.rows('SELECT * FROM calls')[0]
    assert row['input_tokens'] == 3 and row['output_tokens'] == 1
    bad = request(key, messages=[{'role': 'user', 'content': 'network-error'}])
    assert c.post('/v1/chat/completions', **bad).status_code == 502
    assert c.post('/v1/chat/completions', **request(key)).status_code == 200
    assert store.activity()['stats']['inflight'] == 0


def test_preview_is_required_single_use_and_resource_checked(rig):
    c, h, _, cluster, _ = rig
    m = cluster.state['models'][0]
    m.update(state='stopped', replicas=0)
    cluster.state['node']['memory_reserved'] = 30*1024**3
    assert c.post('/api/plans', json={'model_id': m['id'], 'action': 'start'}, headers=h).status_code == 409
    assert not cluster.commands
    response = c.post('/api/plans', json={'model_id': m['id'], 'action': 'assign', 'gpu_uuid': 'GPU-test'}, headers=h)
    assert response.status_code == 200
    plan = response.json()['plan_id']
    m['resource_version'] = '124'
    assert c.post('/api/plans/'+plan+'/execute', json={}, headers=h).status_code == 409
    assert not cluster.commands
    response = c.post('/api/plans', json={'model_id': m['id'], 'action': 'assign', 'gpu_uuid': 'GPU-test'}, headers=h)
    plan = response.json()['plan_id']
    assert c.post('/api/plans/'+plan+'/execute', json={}, headers=h).status_code == 200
    assert len(cluster.commands) == 1
    patch = json.loads(cluster.commands[0][-1])
    assert patch['spec']['template']['metadata']['annotations']['nvidia.com/use-gpuuuid'] == 'GPU-test'
    assert c.post('/api/plans/'+plan+'/execute', json={}, headers=h).status_code == 409


def test_disable_user_and_expired_keys(rig):
    c, h, store, _, _ = rig
    key = make_key(rig)
    client_id = store.rows('SELECT client_id FROM api_keys WHERE id=?', (key['id'],))[0]['client_id']
    assert c.post('/api/clients/'+client_id+'/disable', json={}, headers=h).status_code == 200
    assert c.get('/v1/models', headers=request(key)['headers']).status_code == 401
    another = make_key(rig)
    store.execute('UPDATE api_keys SET expires=? WHERE id=?', (time.time()-1, another['id']))
    assert c.get('/v1/models', headers=request(another)['headers']).status_code == 401


def test_loading_model_can_be_stopped(rig):
    c, h, _, cluster, _ = rig
    cluster.state['models'][0].update(state='starting', ready=0, replicas=1)
    result = c.post('/api/plans', json={'model_id': 'qwen3-4b', 'action': 'stop'}, headers=h)
    assert result.status_code == 200
    assert c.post('/api/plans/'+result.json()['plan_id']+'/execute', headers=h, json={}).status_code == 200
    assert json.loads(cluster.commands[0][-1])['spec']['replicas'] == 0


def test_inflight_concurrency_is_enforced(rig):
    c, _, _, _, _ = rig
    key = make_key(rig)
    entered, release = threading.Event(), threading.Event()

    async def slow_upstream(req):
        entered.set()
        for _ in range(500):
            if release.is_set():
                break
            await asyncio.sleep(.01)
        return httpx.Response(200, json={'choices': []})

    c.app.state.http._transport = httpx.MockTransport(slow_upstream)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(c.post, '/v1/chat/completions', **request(key))
        try:
            assert entered.wait(3)
            assert c.post('/v1/chat/completions', **request(key)).status_code == 429
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200
