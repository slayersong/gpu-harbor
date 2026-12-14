import json
from types import SimpleNamespace

import pytest
from test_console import rig
from test_node_worker import GPU, MIG, worker


IMAGE = 'tgcr-gz.turing-agi.com/public/qwen/qwen3.5-35b-a3b:latest'
MODEL = 'qwen/qwen3.5-35b-a3b'
IMAGE_ID = 'sha256:' + 'a' * 64


def test_catalog_accepts_only_matching_nvidia_registry(monkeypatch):
    monkeypatch.setattr(worker, 'config', lambda: {'allow_cnd_deploy': True})
    monkeypatch.setattr(worker.os, 'access', lambda *_: True)
    records = [dict(model_name=MODEL, image_ref=img, builder=builder, region='china') for img,builder in
               [(IMAGE,'nvidia'),('nvcr.io/test:latest','nvidia'),(IMAGE,'other')]]
    seen = []
    def run(args, **kwargs):
        seen.append(args)
        return SimpleNamespace(stdout=json.dumps(records),returncode=0)
    monkeypatch.setattr(worker.subprocess, 'run', run)
    result = worker.cnd_catalog({'source':'tgcr','query':'qwen'})
    assert [r['image'] for r in result['models']] == [IMAGE]
    assert seen[0][-2:] == ['--','qwen']
    with pytest.raises(ValueError):
        worker.cnd_catalog({'source':'ngc','query':'qwen'})


def test_cnd_start_uses_exact_mig_loopback_and_registers_model(monkeypatch):
    monkeypatch.setattr(worker, 'cnd_source', lambda _: 'tgcr')
    monkeypatch.setattr(worker, 'snapshot', lambda: {'gpus':[{'uuid':GPU,'mode':'Enabled','pending_mode':'Enabled'}],
                                                      'resources':[{'id':MIG,'gpu_uuid':GPU,'memory_mib':16000,'services':[]}],
                                                      'services':[]})
    monkeypatch.setattr(worker, 'command', lambda *a: json.dumps([{'RepoTags':[IMAGE]}]))
    monkeypatch.setattr(worker, 'state', lambda: {})
    saved, calls = {}, []
    monkeypatch.setattr(worker, 'save_state', saved.update)
    def docker(path, payload):
        calls.append((path,payload))
        if path.startswith('/containers/create'): return {'Id':'example'}
        assert saved
        return {}
    monkeypatch.setattr(worker, 'docker_api', docker)
    result = worker.cnd_start({'source':'tgcr','model':MODEL,'image':IMAGE,'image_id':IMAGE_ID,'resource_id':MIG,'alias':'qwen-test'})
    assert result['ok'] and saved[result['service_id']]['alias']=='qwen-test'
    definition = calls[0][1]
    assert definition['Image']==IMAGE_ID
    assert definition['HostConfig']['DeviceRequests'][0]['DeviceIDs']==[MIG]
    assert definition['HostConfig']['PortBindings']['8000/tcp'][0]['HostIp']=='127.0.0.1'


def test_local_nim_guide_is_authenticated(rig):
    client, *_ = rig
    page = client.get('/guide/nim-china-deployment')
    assert page.status_code == 200
    assert '丽蟾云' in page.text and 'github.com' not in page.text
    client.cookies.clear()
    assert client.post('/api/fleet/cnd/search', json={'source':'tgcr','node_id':'horde'},
                       headers={'X-Harbor-Client':'console'}).status_code == 401
