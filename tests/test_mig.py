import asyncio
import copy
import importlib.util
from pathlib import Path

import pytest

from test_console import rig

UUID = 'GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
OTHER = 'GPU-11111111-2222-3333-4444-555555555555'
spec = importlib.util.spec_from_file_location('hardware_helper', Path(__file__).parents[1] / 'scripts/mig_helper.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def card():
    return {'uuid': UUID, 'name': 'Test GPU', 'minor': '0', 'mode': 'Disabled', 'pending_mode': 'Disabled',
            'supported': True, 'display_active': 'Disabled', 'processes': [], 'migs': [],
            'profiles': [{'name': '1g.16gb', 'id': 5, 'starts': [0, 3], 'size': 3, 'max_instances': 2},
                         {'name': '2g.32gb', 'id': 0, 'starts': [0], 'size': 6, 'max_instances': 1}]}


def enable(monkeypatch, gpu=None):
    gpu = gpu or card()
    monkeypatch.setattr(helper, 'policy', lambda: {'gpus': {UUID: {'allow_changes': True, 'maintenance': True}}})
    monkeypatch.setattr(helper, 'inventory', lambda: [copy.deepcopy(gpu)])
    monkeypatch.setattr(helper, 'holders', lambda g: [])
    return gpu


def test_profile_parser_and_physical_placement_constraints():
    rows = '| 0 MIG 1g.16gb 5 2/2 15.66 No 42 |\n| 0 MIG 2g.32gb 0 1/1 31.41 No 84 |\n| 0 MIG 1g.16gb+gfx 35 2/2 15.66 No 42 |'
    pos = 'GPU 0 Profile ID 5 Placements: {0,3}:3\nGPU 0 Profile ID 0 Placement : {0}:6\nGPU 0 Profile ID 35 Placements: {0,3}:3'
    profiles = helper.parse_profiles(rows, pos)
    assert [p['id'] for p in profiles] == [5, 0]
    assert [x['start'] for x in helper.arrange([5, 5], profiles)] == [0, 3]
    for layout in [[5, 5, 5], [5, 0], [999], [], [True]]:
        with pytest.raises(helper.Refused):
            helper.arrange(layout, profiles)


def test_policy_and_maintenance_fail_closed(monkeypatch):
    enable(monkeypatch)
    for settings in [{}, {'allow_changes': True}, {'maintenance': True}]:
        monkeypatch.setattr(helper, 'policy', lambda: {'gpus': {UUID: settings}})
        with pytest.raises(helper.Refused):
            helper.prepare({'gpu_uuid': UUID, 'mode': 'partition', 'profiles': [5, 5]})


@pytest.mark.parametrize('field,value', [('processes', [{'pid': '123', 'type': 'C'}]), ('display_active', 'Enabled'), ('pending_mode', 'Enabled'), ('supported', False)])
def test_busy_unsupported_or_pending_cards_cannot_change(monkeypatch, field, value):
    gpu = card(); gpu[field] = value
    enable(monkeypatch, gpu)
    with pytest.raises(helper.Refused):
        helper.prepare({'gpu_uuid': UUID, 'mode': 'partition', 'profiles': [5]})


def test_handles_and_bad_uuid_cannot_change(monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(helper, 'holders', lambda _: ['777'])
    with pytest.raises(helper.Refused, match='句柄'):
        helper.prepare({'gpu_uuid': UUID, 'mode': 'partition', 'profiles': [5]})
    with pytest.raises(helper.Refused, match='UUID'):
        helper.prepare({'gpu_uuid': UUID + '; reboot', 'mode': 'full'})


def test_apply_checks_fingerprint_and_scopes_commands_to_one_card(monkeypatch):
    gpu = enable(monkeypatch)
    request = {'gpu_uuid': UUID, 'mode': 'partition', 'profiles': [5, 5]}
    plan = helper.prepare(request)
    commands = []
    def command(*args, **kwargs):
        commands.append(args)
        if '-mig' in args:
            gpu['mode'] = gpu['pending_mode'] = 'Enabled'
        if '-cgi' in args:
            gpu['migs'] = [{'uuid': 'MIG-new1'}, {'uuid': 'MIG-new2'}]
        return ''
    monkeypatch.setattr(helper, 'command', command)
    with pytest.raises(helper.Refused, match='变化'):
        helper.apply({**request, 'fingerprint': 'stale'})
    assert not commands
    result = helper.apply({**request, 'fingerprint': plan['fingerprint']})
    assert result['ok']
    assert commands == [(helper.SMI, '-i', UUID, '-mig', '1'), (helper.SMI, 'mig', '-i', UUID, '-cgi', '5:0,5:3', '-C')]
    assert all(OTHER not in cmd for cmd in commands)


def test_pending_enable_stops_before_creating_instances(monkeypatch):
    gpu = enable(monkeypatch)
    req = {'gpu_uuid': UUID, 'mode': 'partition', 'profiles': [5]}
    plan = helper.prepare(req)
    commands = []
    def command(*args, **kwargs):
        commands.append(args)
        gpu['pending_mode'] = 'Enabled'
        return ''
    monkeypatch.setattr(helper, 'command', command)
    result = helper.apply({**req, 'fingerprint': plan['fingerprint']})
    assert not result['ok'] and result['needs_inspection']
    assert not any('-cgi' in cmd for cmd in commands)


def test_driver_failure_reports_partial_state_without_automatic_rollback(monkeypatch):
    gpu = card(); gpu['mode'] = gpu['pending_mode'] = 'Enabled'; gpu['migs'] = [{'uuid': 'MIG-old'}]
    enable(monkeypatch, gpu)
    req = {'gpu_uuid': UUID, 'mode': 'full', 'profiles': []}
    plan = helper.prepare(req)
    commands = []
    def command(*args, **kwargs):
        commands.append(args)
        if '-mig' in args:
            raise helper.Refused('driver busy')
        return ''
    monkeypatch.setattr(helper, 'command', command)
    result = helper.apply({**req, 'fingerprint': plan['fingerprint']})
    assert result['ok'] is False
    assert result['steps'] == ['destroy_compute_instances', 'destroy_gpu_instances']
    assert len(commands) == 3


def test_role_and_plan_api_requires_shared_uuid_confirmation_and_single_use(rig, monkeypatch):
    from gpuconsole.mig import MigManager
    c, headers, store, cluster, _ = rig
    cluster.state['gpus'] = [{'uuid': UUID}, {'uuid': OTHER}]
    for model in cluster.state['models']:
        model['replicas'] = 0
    calls = []
    async def fake(self, req):
        calls.append(req)
        if req['action'] == 'status':
            return {'gpus': [{'uuid': UUID}, {'uuid': OTHER}]}
        if req['action'] == 'plan':
            return {**req, 'fingerprint': 'test-fingerprint', 'layout': [], 'gpu_name': 'Test GPU'}
        return {'ok': True, 'steps': []}
    monkeypatch.setattr(MigManager, 'call', fake)
    req = {'gpu_uuid': UUID, 'mode': 'partition', 'profiles': [5, 5]}
    assert c.post('/api/mig/plans', json=req, headers=headers).status_code == 409
    assert c.post('/api/gpu-roles', json={'gpu_uuid': UUID, 'role': 'nim'}, headers=headers).status_code == 200
    assert c.post('/api/mig/plans', json=req, headers=headers).status_code == 409
    assert c.post('/api/gpu-roles', json={'gpu_uuid': UUID, 'role': 'shared'}, headers=headers).status_code == 200
    assert c.post('/api/mig/plans', json=req).status_code == 403
    result = c.post('/api/mig/plans', json=req, headers=headers)
    assert result.status_code == 200
    url = '/api/mig/plans/' + result.json()['plan_id'] + '/execute'
    assert c.post(url, json={'confirm_gpu_uuid': OTHER}, headers=headers).status_code == 400
    assert c.post(url, json={'confirm_gpu_uuid': UUID}, headers=headers).json()['ok'] is True
    assert c.post(url, json={'confirm_gpu_uuid': UUID}, headers=headers).status_code == 409
    assert sum(x['action'] == 'apply' for x in calls) == 1
    assert c.get('/api/gpu-management').json()['gpus'][0]['role'] == 'shared'


def test_role_change_invalidates_mig_plan(rig, monkeypatch):
    from gpuconsole.mig import MigManager
    c, headers, store, cluster, _ = rig
    cluster.state['gpus'] = [{'uuid': UUID}]
    for model in cluster.state['models']:
        model['replicas'] = 0
    async def fake(self, req):
        return {'gpus': [{'uuid': UUID}]} if req['action'] == 'status' else {**req, 'fingerprint': 'x'}
    monkeypatch.setattr(MigManager, 'call', fake)
    c.post('/api/gpu-roles', headers=headers, json={'gpu_uuid': UUID, 'role': 'shared'})
    plan = c.post('/api/mig/plans', headers=headers, json={'gpu_uuid': UUID, 'mode': 'full'}).json()
    c.post('/api/gpu-roles', headers=headers, json={'gpu_uuid': UUID, 'role': 'nim'})
    assert c.post('/api/mig/plans/' + plan['plan_id'] + '/execute', headers=headers, json={'confirm_gpu_uuid': UUID}).status_code == 409


def test_uninstalled_helper_has_readonly_inventory(monkeypatch):
    from gpuconsole.mig import MigManager
    from scripts import mig_helper
    async def missing(self, request):
        raise ValueError('socket not installed')
    monkeypatch.setattr(MigManager, 'call', missing)
    monkeypatch.setattr(mig_helper, 'inventory', lambda: [card()])
    result = asyncio.run(MigManager().status())
    assert result['available'] is False
    assert result['gpus'][0]['uuid'] == UUID


def test_registered_running_model_blocks_mig(rig, monkeypatch):
    c, headers, store, cluster, _ = rig
    store.execute('INSERT INTO settings(name,value) VALUES(?,?)', ('gpu_role:' + UUID, 'shared'))
    result = c.post('/api/mig/plans', headers=headers, json={'gpu_uuid': UUID, 'mode': 'full'})
    assert result.status_code == 409 and '已有模型' in result.json()['detail']


@pytest.mark.parametrize('mode', ['full', 'clear'])
def test_release_and_full_card_delete_only_target_instances(monkeypatch, mode):
    gpu = card(); gpu['mode'] = gpu['pending_mode'] = 'Enabled'; gpu['migs'] = [{'uuid': 'MIG-old'}]
    enable(monkeypatch, gpu)
    request = {'gpu_uuid': UUID, 'mode': mode, 'profiles': []}
    plan = helper.prepare(request)
    commands = []
    def command(*args, **kwargs):
        commands.append(args)
        if '-dgi' in args:
            gpu['migs'] = []
        if '-mig' in args:
            gpu['mode'] = gpu['pending_mode'] = 'Disabled'
        return ''
    monkeypatch.setattr(helper, 'command', command)
    result = helper.apply({**request, 'fingerprint': plan['fingerprint']})
    assert result['ok'] and not result['gpu']['migs']
    assert len(commands) == (3 if mode == 'full' else 2)
    assert all(UUID in cmd for cmd in commands)


def test_mig_preview_is_session_bound_and_expires(rig, monkeypatch):
    import time
    from gpuconsole.mig import MigManager
    c, headers, store, cluster, _ = rig
    for model in cluster.state['models']:
        model['replicas'] = 0
    store.execute('INSERT INTO settings(name,value) VALUES(?,?)', ('gpu_role:' + UUID, 'shared'))
    async def fake(self, request):
        assert request['action'] != 'apply'
        return {**request, 'fingerprint': 'test'}
    monkeypatch.setattr(MigManager, 'call', fake)
    body = {'gpu_uuid': UUID, 'mode': 'full'}
    plan = c.post('/api/mig/plans', headers=headers, json=body).json()
    auth = c.post('/api/login', json={'username': 'admin', 'password': 'Test-console-password-2026'}, headers={'X-Harbor-Client': 'console'}).json()
    headers = {**headers, 'X-CSRF-Token': auth['csrf']}
    assert c.post('/api/mig/plans/' + plan['plan_id'] + '/execute', headers=headers, json={'confirm_gpu_uuid': UUID}).status_code == 409
    plan = c.post('/api/mig/plans', headers=headers, json=body).json()
    now = time.time()
    monkeypatch.setattr('gpuconsole.main.time.time', lambda: now + 121)
    assert c.post('/api/mig/plans/' + plan['plan_id'] + '/execute', headers=headers, json={'confirm_gpu_uuid': UUID}).status_code == 409
