#!/usr/bin/python3 -I
"""Unprivileged SSH/local worker. Fixed JSON protocol; no arbitrary shell or Docker exec."""
import base64
import copy
import csv
import fcntl
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

CONFIG = Path.home() / '.config/gpu-harbor/node.json'
STATE = Path(os.getenv('GPU_HARBOR_NODE_STATE', str(Path.home() / '.local/share/gpu-harbor-node')))
DISCOVERY = Path('/usr/local/libexec/gpu-harbor-discovery.py')
IDENTIFIER = re.compile(r'[a-z][a-z0-9-]{0,47}')
RESOURCE = re.compile(r'(?:GPU|MIG)-[a-fA-F0-9-]{36}')


def error(message):
    raise ValueError(message)


def config():
    if not CONFIG.is_file():
        error('节点配置文件不存在')
    st = CONFIG.stat()
    if st.st_uid not in [0, os.getuid()] or st.st_mode & 0o022 or CONFIG.is_symlink():
        error('节点配置所有者或权限不安全')
    value = json.loads(CONFIG.read_text())
    if not isinstance(value.get('services', {}), dict) or not isinstance(value.get('templates', {}), dict):
        error('节点服务配置格式错误')
    return value


def state():
    p = STATE / 'replicas.json'
    return json.loads(p.read_text()) if p.exists() else {}


def save_state(value):
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = STATE / ('replicas.' + str(os.getpid()) + '.tmp')
    tmp.write_text(json.dumps(value)); tmp.chmod(0o600)
    tmp.replace(STATE / 'replicas.json')


def command(*args, timeout=30):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        error('节点命令失败；请检查 Docker/GPU 权限及实际状态')
    return p.stdout


def discovery():
    spec = importlib.util.spec_from_file_location('harbor_hardware', DISCOVERY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mig_call(request):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(180); s.connect('/run/gpu-harbor-mig.sock')
        s.sendall(json.dumps(request).encode()); s.shutdown(socket.SHUT_WR)
        chunks, size = [], 0
        while chunk := s.recv(65536):
            size += len(chunk)
            if size > 2 * 1024 * 1024:
                error('MIG 响应过大')
            chunks.append(chunk)
    result = json.loads(b''.join(chunks))
    if 'error' in result and 'ok' not in result:
        error(result['error'])
    return result


def inspect(name):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', name):
        error('容器名称无效')
    return json.loads(command('/usr/bin/docker', 'inspect', '--type=container', name))[0]


def definitions(cfg):
    result = copy.deepcopy(cfg.get('services', {}))
    for sid, item in state().items():
        if sid in result:
            error('节点服务ID冲突')
        result[sid] = item
    for sid, item in result.items():
        if not IDENTIFIER.fullmatch(sid) or not isinstance(item, dict):
            error('服务ID无效')
    return result


def gpu_refs(container):
    ids = []
    for request in container.get('HostConfig', {}).get('DeviceRequests') or []:
        ids.extend(request.get('DeviceIDs') or (['all'] if request.get('Count') == -1 else []))
    if ids:
        return sorted(set(ids))
    for env in container.get('Config', {}).get('Env') or []:
        if env.startswith('NVIDIA_VISIBLE_DEVICES='):
            ids.extend(x for x in env.split('=', 1)[1].split(',') if x and x not in ['none', 'void'])
    return sorted(set(ids))


def allocation_active(container):
    s = container.get('State', {})
    return bool(s.get('Running') or s.get('Restarting') or s.get('Paused') or s.get('Status') in ['running', 'restarting', 'paused'])


def resolve_refs(refs, cards):
    indices = {str(g['index']): g['uuid'] for g in cards if 'index' in g}
    return sorted(set(indices.get(ref, ref) for ref in refs))


def matches_resource(resource, refs):
    return bool({'all', resource['id'], resource['gpu_uuid']}.intersection(refs) or any(r.isdigit() for r in refs))


def allocation_error(resource, services, exclude=None):
    assigned = [x for x in resource.get('services', []) if x != exclude]
    if assigned:
        names = [next((s['name'] for s in services if s['id'] == sid), sid) for sid in assigned]
        return '资源已分配给运行中的服务：' + '、'.join(names)
    if resource.get('blockers'):
        return '；'.join(resource['blockers'])
    return None


def bound_resources(refs, resources):
    if not refs:
        error('未识别原GPU绑定，不能自动启动，请重新分配资源')
    selected = []
    for ref in refs:
        targets = resources if ref == 'all' else [r for r in resources if r['id'] == ref]
        if not targets:
            error('原GPU/MIG绑定已失效，请重新分配资源')
        selected.extend(targets)
    return list({r['id']: r for r in selected}.values())


def annotate_allocations(cards, resources, services, containers, scan_errors, reservations, visibility_only=()):
    known = {s['container'] for s in services}
    for resource in resources:
        related = [s for s in services if matches_resource(resource, s['gpu_refs'])]
        # A Docker stop releases the allocation; an unchanged DeviceRequest is
        # only a retained binding that must be checked again on the next start.
        resource['services'] = [s['id'] for s in related if s.get('running') is True]
        resource['inactive_bindings'] = [s['id'] for s in related if s.get('running') is False]
        resource['blockers'] = list(scan_errors)
        if any(s.get('running') is None for s in services):
            resource['blockers'].append('有已登记服务状态无法确认')
        resource['visible_containers'] = []
        card = next(g for g in cards if g['uuid'] == resource['gpu_uuid'])
        pids = {p['pid'] for p in card.get('processes', []) if p.get('pid')}
        mapped = set()
        for c in containers:
            mapped.update(c['pids'])
            if matches_resource(resource, c['gpu_refs']) and c['name'] not in known:
                if pids.intersection(c['pids']):
                    resource['blockers'].append('外部容器正在使用该GPU：' + c['name'])
                elif c['name'] in visibility_only:
                    resource['visible_containers'].append(c['name'])
                else:
                    resource['blockers'].append('外部容器GPU分配待确认：' + c['name'])
        unknown = pids - mapped
        if unknown:
            resource['blockers'].append('存在未登记GPU进程 PID ' + ','.join(sorted(unknown)))
        for reservation in reservations:
            if matches_resource(resource, [reservation.get('resource_id', '')]):
                resource['blockers'].append('外部资源预留：' + str(reservation.get('reason', '其他调度器管理')))
        resource['allocation_state'] = 'allocated' if resource['services'] else 'blocked' if resource['blockers'] else 'free'
    for service in services:
        if service.get('running') is None:
            service['allocation_state'] = 'unknown'
            service['can_start'] = False
            service['start_block_reason'] = '无法确认容器状态'
            continue
        try:
            targets = bound_resources(service['gpu_refs'], resources)
            reason = next((reason for r in targets if (reason := allocation_error(r, services, service['id']))), None)
            service['allocation_state'] = ('conflict' if reason else 'allocated') if service['running'] and targets else 'released' if targets else 'unbound'
            service['can_start'] = not service['running'] and bool(targets) and bool(service.get('allow_start')) and not reason
            service['start_block_reason'] = reason
        except ValueError as exc:
            service['allocation_state'] = 'invalid_binding'
            service['can_start'] = False
            service['start_block_reason'] = str(exc)
    return resources


def runtime_usage(cards):
    result, failures = [], []
    try:
        for cid in command('/usr/bin/docker', 'ps', '-q').split():
            c = inspect(cid)
            if not allocation_active(c):
                continue
            refs = resolve_refs(gpu_refs(c), cards)
            if not refs:
                continue
            pids = set(re.findall(r'\b\d+\b', command('/usr/bin/docker', 'top', cid, '-eo', 'pid')))
            result.append({'name': c['Name'].lstrip('/'), 'gpu_refs': refs, 'pids': pids})
    except Exception:
        failures.append('无法核对运行中容器的GPU使用情况')
    return result, failures


def secret(item):
    if not item.get('api_key_file'):
        return None
    p = Path(item['api_key_file'])
    st = p.stat()
    if st.st_uid not in [0, os.getuid()] or st.st_mode & 0o077:
        error('上游密钥文件必须限制为所有者访问')
    raw = p.read_text().strip()
    if p.suffix == '.json':
        raw = json.loads(raw)[item.get('api_key_field', 'api_key')]
    if not isinstance(raw, str) or '\n' in raw or '\r' in raw:
        error('上游密钥格式错误')
    return raw


def model_request(item, path, body=None):
    port = item.get('port')
    if type(port) is not int or not 1024 <= port <= 65535:
        error('模型端口无效')
    headers = {'Content-Type': 'application/json'}
    key = secret(item)
    if key:
        headers['Authorization'] = 'Bearer ' + key
    request = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=None if body is None else json.dumps(body).encode(), headers=headers)
    # Do not inherit HTTP_PROXY or follow redirects to another endpoint.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(request, timeout=180 if body is not None else 3)


def live_endpoint(item, container):
    value = dict(item)
    if item.get('created_by_harbor') and container['State'].get('Running'):
        bindings = container.get('NetworkSettings', {}).get('Ports', {}).get(str(item.get('container_port', 8000)) + '/tcp')
        if bindings:
            value['port'] = int(bindings[0]['HostPort'])
    return value


def container_fingerprint(item, container):
    value = {'item': item, 'id': container['Id'], 'image': container.get('Image'),
             'state': {k: container.get('State', {}).get(k) for k in ['Status', 'Running', 'Pid', 'StartedAt', 'FinishedAt']}, 'gpu': gpu_refs(container)}
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def snapshot():
    cfg = config(); items = definitions(cfg)
    try:
        hardware = mig_call({'action': 'status'})
        cards, mig_available = hardware['gpus'], True
    except Exception:
        cards, mig_available = discovery().inventory(), False
    try:
        metrics = command('/usr/bin/nvidia-smi', '--query-gpu=uuid,utilization.gpu,temperature.gpu,power.draw', '--format=csv,noheader,nounits')
        for row in csv.reader(metrics.splitlines()):
            card = next((g for g in cards if g['uuid'] == row[0].strip()), None)
            if card:
                for name, value in zip(['utilization', 'temperature', 'power_w'], row[1:]):
                    card[name] = float(value) if re.fullmatch(r'[\d.]+', value.strip()) else None
    except Exception:
        pass
    services = []
    for sid, item in items.items():
        try:
            container = inspect(item['container'])
            item = live_endpoint(item, container)
            running = allocation_active(container)
            ready = False
            if running and item.get('served_name') and item.get('port'):
                try:
                    discovered = discover_served_name(item)
                    ready = bool(discovered)
                    if discovered:
                        item['served_name'] = discovered
                except Exception:
                    pass
            services.append({'id': sid, 'container': item['container'], 'name': item.get('name', sid),
                             'served_name': item.get('served_name'), 'alias': item.get('alias'),
                             'state': 'ready' if ready else ('starting' if item.get('served_name') else 'running') if running else 'stopped',
                             'running': running, 'gpu_refs': resolve_refs(gpu_refs(container), cards),
                             'allow_start': bool(item.get('allow_start')), 'allow_stop': bool(item.get('allow_stop')),
                             'fingerprint': container_fingerprint(item, container), 'error': None})
        except Exception:
            services.append({'id': sid, 'name': item.get('name', sid), 'container': item.get('container'),
                             'state': 'unknown', 'running': None, 'gpu_refs': [], 'served_name': item.get('served_name'),
                             'alias': item.get('alias'), 'error': '容器不可读取'})
    resources = []
    for card in cards:
        # Non-MIG GPUs are still valid whole-card model resources.
        if card['mode'] != 'Enabled' and (not card.get('supported') or card['mode'] == card.get('pending_mode')):
            resources.append({'id': card['uuid'], 'gpu_uuid': card['uuid'], 'kind': 'gpu', 'memory_mib': card.get('memory_total_mib')})
        for m in card.get('migs', []):
            p = next((p for p in card.get('profiles', []) if p['name'] == m['profile']), None)
            resources.append({'id': m['uuid'], 'gpu_uuid': card['uuid'], 'kind': 'mig', 'profile': m['profile'],
                              'memory_mib': p['memory_gib'] * 1024 if p else None})
    containers, scan_errors = runtime_usage(cards)
    annotate_allocations(cards, resources, services, containers, scan_errors, cfg.get('external_reservations', []), cfg.get('visibility_only_containers', []))
    templates = [{'id': sid, 'name': x.get('name', sid), 'alias': x.get('alias'), 'served_name': x.get('served_name'),
                  'allow_create': bool(x.get('allow_create')), 'min_memory_mib': x.get('min_memory_mib'),
                  'resource_kinds': x.get('resource_kinds', []), 'gpu_products': x.get('gpu_products', [])}
                 for sid, x in cfg.get('templates', {}).items()]
    mem = dict(re.findall(r'^(MemTotal|MemAvailable):\s+(\d+)', Path('/proc/meminfo').read_text(), re.M))
    return {'gpus': cards, 'resources': resources, 'services': services, 'templates': templates,
            'host_memory_total': int(mem['MemTotal']) * 1024, 'host_memory_available': int(mem['MemAvailable']) * 1024,
            'mig_available': mig_available, 'sampled_at': time.time(),
            'cnd_available': cfg.get('allow_cnd_deploy') is True and os.access(NIM_CLI, os.X_OK)}


def lifecycle_plan(request):
    cfg = config(); sid = request.get('service_id'); item = definitions(cfg).get(sid)
    action = request.get('action')
    if item is None or action not in ['start', 'stop'] or not item.get('allow_' + action):
        error('节点策略不允许此服务操作')
    c = inspect(item['container'])
    active = allocation_active(c)
    if action == 'stop' and not active:
        error('服务已经暂停')
    if action == 'start':
        if active:
            error('服务已运行或正在重启')
        snap = snapshot()
        refs = resolve_refs(gpu_refs(c), snap['gpus'])
        for resource in bound_resources(refs, snap['resources']):
            reason = allocation_error(resource, snap['services'], sid)
            if reason:
                error(reason)
    return {'service_id': sid, 'action': action, 'container': item['container'],
            'fingerprint': container_fingerprint(item, c)}


def lifecycle_apply(request):
    plan = lifecycle_plan(request)
    if plan['fingerprint'] != request.get('fingerprint'):
        error('容器状态或策略已变化，请重新预览')
    command('/usr/bin/docker', plan['action'], plan['container'], timeout=90)
    after = inspect(plan['container'])
    if allocation_active(after) != (plan['action'] == 'start'):
        error('容器状态尚未达到预期，请刷新确认实际状态')
    return {'ok': True, 'container': plan['container']}


def batch_plan(request):
    operations = request.get('operations', [])
    if not isinstance(operations, list) or not 1 <= len(operations) <= 16:
        error('每个节点需选择1～16张卡')
    for operation in operations:
        if not isinstance(operation, dict) or set(operation) - {'gpu_uuid', 'mode', 'profiles'}:
            error('GPU操作包含未允许的字段')
        profiles = operation.get('profiles', [])
        if not isinstance(profiles, list) or len(profiles) > 16 or any(type(x) is not int for x in profiles):
            error('MIG规格列表格式无效')
    ids = [x.get('gpu_uuid') for x in operations]
    if len(set(ids)) != len(ids):
        error('不能重复选择同一张卡')
    cfg = config(); defs = definitions(cfg); snap = snapshot()
    if not snap['mig_available']:
        error('该节点的 MIG 特权组件尚未连接')
    affected, layouts = {}, []
    library = discovery()
    for op in operations:
        card = next((g for g in snap['gpus'] if g['uuid'] == op.get('gpu_uuid')), None)
        if not card or not card.get('supported'):
            error('目标GPU不存在或不支持MIG')
        if not all(card.get('policy', {}).get(x) for x in ['allow_changes', 'maintenance']):
            error('服务器策略未授权该卡维护，不能先停止模型')
        if op.get('mode') not in ['partition', 'clear', 'full'] or card['mode'] != card['pending_mode']:
            error('操作无效或模式存在pending变更')
        layout = library.arrange(op.get('profiles', []), card['profiles']) if op['mode'] == 'partition' else []
        if op['mode'] != 'partition' and op.get('profiles'):
            error('释放/整卡操作不能附带分区规格')
        if library.is_current_layout(card, op['mode'], op.get('profiles', [])):
            error('当前已是目标模式和布局，无需变更；未停止任何模型')
        related = {card['uuid'], *[m['uuid'] for m in card.get('migs', [])]}
        for service in snap['services']:
            if service.get('running') is None:
                error('有已登记服务不可读取，无法安全确认依赖')
            if service['running'] and (related.intersection(service['gpu_refs']) or 'all' in service['gpu_refs'] or any(x.isdigit() for x in service['gpu_refs'])):
                if not defs[service['id']].get('allow_stop'):
                    error('受影响服务 '+service['name']+' 未授权暂停')
                affected[service['id']] = service
        layouts.append({**op, 'layout': layout, 'before_migs': card.get('migs', [])})
    selected = set(ids)
    for g in snap['gpus']:
        if g['uuid'] in selected:
            selected.update(m['uuid'] for m in g.get('migs', []))
    registered = {s['container'] for s in snap['services']}
    for cid in command('/usr/bin/docker', 'ps', '-q').split():
        c = json.loads(command('/usr/bin/docker', 'inspect', cid))[0]
        refs = gpu_refs(c)
        if c['Name'].lstrip('/') not in registered and (selected.intersection(refs) or 'all' in refs or any(x.isdigit() for x in refs)):
            if c['Name'].lstrip('/') not in cfg.get('visibility_only_containers', []):
                error('目标卡存在未接入的GPU容器，不能自动暂停；请先登记或人工处理')
            pids = set(re.findall(r'\b\d+\b', command('/usr/bin/docker', 'top', cid, '-eo', 'pid')))
            if any(str(p.get('pid')) in pids for g in snap['gpus'] if g['uuid'] in ids for p in g.get('processes', [])):
                error('仅可见性容器正在使用目标GPU，不能自动暂停')
    # Separate expected model handles from unrelated monitoring/driver daemons.
    # Reject unrelated holders BEFORE stopping models, not halfway through apply.
    stoppable_pids = set()
    for service in affected.values():
        stoppable_pids.update(re.findall(r'\b\d+\b', command('/usr/bin/docker', 'top', service['container'], '-eo', 'pid')))
    holder_state = {}
    for card in snap['gpus']:
        if card['uuid'] not in ids:
            continue
        handles = card.get('device_holders', [])
        if handles is None:
            error('无法确认GPU设备句柄，不能先停止模型')
        foreign = [h for h in handles if str(h['pid']) not in stoppable_pids]
        if foreign:
            error('维护前需先释放非模型GPU设备句柄：' + '、'.join(h['name'] + ' (PID ' + str(h['pid']) + ')' for h in foreign) + '；未停止任何模型')
        holder_state[card['uuid']] = handles
    fingerprint = hashlib.sha256(json.dumps({'operations': layouts, 'affected': affected, 'holders': holder_state, 'cfg': cfg}, sort_keys=True).encode()).hexdigest()
    return {'operations': operations, 'layouts': layouts, 'affected_services': list(affected.values()), 'fingerprint': fingerprint}


def batch_apply(request):
    plan = batch_plan(request)
    if request.get('fingerprint') != plan['fingerprint']:
        error('节点布局、容器或策略变化，请重新预览')
    stopped, results = [], []
    try:
        # Validate all dependencies before stopping the first one. Never auto-restart
        # services after a layout change because their original MIG UUIDs may be invalid.
        for service in plan['affected_services']:
            command('/usr/bin/docker', 'stop', service['container'], timeout=90)
            stopped.append(service['id'])
        for op in plan['operations']:
            hardware_plan = mig_call({'action': 'plan', **op})
            result = mig_call({'action': 'apply', **op, 'fingerprint': hardware_plan['fingerprint']})
            results.append({'gpu_uuid': op['gpu_uuid'], **result})
            if not result.get('ok'):
                break
        return {'ok': len(results) == len(plan['operations']) and all(x.get('ok') for x in results), 'stopped_services': stopped, 'results': results}
    except Exception:
        return {'ok': False, 'stopped_services': stopped, 'results': results,
                'error': '操作中止，部分服务可能已暂停；请核查布局和设备占用，不会自动重启服务或回滚硬件'}


class DockerConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(90); self.sock.connect('/var/run/docker.sock')


def docker_api(path, body):
    conn = DockerConnection('localhost', timeout=90)
    try:
        conn.request('POST', path, json.dumps(body).encode(), {'Content-Type': 'application/json'})
        response = conn.getresponse(); raw = response.read(1024 * 1024)
        if response.status >= 400:
            error('Docker操作失败；请检查节点实际容器状态')
        return json.loads(raw) if raw else {}
    finally:
        conn.close()


def replica_payload(template, resource, name, cfg):
    source = inspect(template['container'])
    host = copy.deepcopy(source['HostConfig'])
    if host.get('AutoRemove') or host.get('Privileged') or host.get('ContainerIDFile') or host.get('NetworkMode') not in ['default', 'bridge', 'host']:
        error('模板使用不支持的网络/特权/自动删除配置；需单独适配')
    if (source['Config'].get('Labels') or {}).get('com.docker.compose.project'):
        error('Compose模板需先独立迁出管理，避免编排器覆盖')
    payload = copy.deepcopy(source['Config'])
    payload['Image'] = source['Image']  # use cached immutable image, never pull
    payload['Hostname'] = name
    env = [v for v in payload.get('Env', []) if not v.startswith(('NVIDIA_VISIBLE_DEVICES=', 'CUDA_VISIBLE_DEVICES='))]
    if template.get('auto_profile'):
        env = [v for v in env if not v.startswith('NIM_MODEL_PROFILE=')]
    payload['Env'] = env
    host['DeviceRequests'] = [{'Driver': 'nvidia', 'DeviceIDs': [resource['id']], 'Capabilities': [['gpu']]}]
    host.pop('Binds', None); host.pop('Mounts', None)
    mounts = []
    for m in source.get('Mounts', []):
        if m['Type'] not in ['volume', 'bind']:
            error('模板含不支持的挂载类型')
        mount = {'Type': m['Type'], 'Source': m.get('Name') if m['Type'] == 'volume' else m['Source'],
                 'Target': m['Destination'], 'ReadOnly': not m.get('RW', True)}
        if m['Type'] == 'bind' and m.get('Propagation'):
            mount['BindOptions'] = {'Propagation': m['Propagation']}
        mounts.append(mount)
    host['Mounts'] = mounts
    if host.get('NetworkMode') == 'host':
        error('新副本需要独立回环端口，不支持host网络模板克隆')
    port = str(template.get('container_port', 8000)) + '/tcp'
    host['PublishAllPorts'] = False
    host['PortBindings'] = {port: [{'HostIp': '127.0.0.1', 'HostPort': ''}]}
    payload['ExposedPorts'] = {port: {}}
    payload['HostConfig'] = host
    payload['Labels'] = {**(payload.get('Labels') or {}), 'gpu-harbor.replica': 'true'}
    return payload, source


def replica_plan(request):
    cfg = config(); template = cfg.get('templates', {}).get(request.get('template_id'))
    if not template or not template.get('allow_create'):
        error('该模板未授权创建副本')
    if not IDENTIFIER.fullmatch(template.get('alias', '')) or not template.get('served_name'):
        error('模板必须配置有效模型别名和上游模型ID')
    resource_id = request.get('resource_id', '')
    if not isinstance(resource_id, str) or not RESOURCE.fullmatch(resource_id):
        error('GPU/MIG资源ID无效')
    snap = snapshot(); resource = next((r for r in snap['resources'] if r['id'] == resource_id), None)
    if not resource:
        error('目标资源不存在')
    reason = allocation_error(resource, snap.get('services', []))
    if reason:
        error(reason)
    parent = next(g for g in snap['gpus'] if g['uuid'] == resource['gpu_uuid'])
    if resource['kind'] not in template.get('resource_kinds', []) or parent['name'] not in template.get('gpu_products', []):
        error('模板未声明该GPU型号/整卡或MIG类型已经验证可用')
    minimum = template.get('min_memory_mib')
    if not isinstance(minimum, (int, float)) or minimum <= 0 or resource.get('memory_mib') is None or resource['memory_mib'] < minimum:
        error('模板显存要求未配置或目标资源显存不足')
    payload, source = replica_payload(template, resource, 'harbor-preview', cfg)
    available = int(re.search(r'MemAvailable:\s+(\d+)', Path('/proc/meminfo').read_text())[1]) * 1024
    if not source['HostConfig'].get('Memory') or source['HostConfig']['Memory'] > available:
        error('模板未设置主机内存上限或节点可用内存不足')
    fingerprint = hashlib.sha256(json.dumps({'template': template, 'source_id': source['Id'], 'payload': payload, 'resource': resource}, sort_keys=True).encode()).hexdigest()
    return {'template_id': request['template_id'], 'resource_id': resource_id, 'resource': resource,
            'host_memory_bytes': source['HostConfig']['Memory'], 'host_available_bytes': available,
            'alias': template.get('alias'), 'served_name': template.get('served_name'), 'fingerprint': fingerprint}


def replica_apply(request):
    plan = replica_plan(request)
    if request.get('fingerprint') != plan['fingerprint']:
        error('模板或资源状态变化，请重新预览')
    cfg = config(); template = cfg['templates'][plan['template_id']]
    sid = 'r-' + os.urandom(8).hex(); name = 'gpu-harbor-' + sid
    payload, _ = replica_payload(template, plan['resource'], name, cfg)
    created = docker_api('/containers/create?name=' + name, payload)
    # Persist the allowlist before starting; failed starts remain inspectable.
    entries = state()
    item = {k: v for k, v in template.items() if k in ['name', 'served_name', 'alias', 'api_key_file', 'api_key_field']}
    entries[sid] = {**item, 'container': name, 'container_port': int(template.get('container_port', 8000)),
                    'allow_start': True, 'allow_stop': True, 'created_by_harbor': True}
    save_state(entries)
    try:
        docker_api('/containers/' + created['Id'] + '/start', {})
        c = inspect(name)
        port = c['NetworkSettings']['Ports'][str(template.get('container_port', 8000)) + '/tcp'][0]['HostPort']
        entries[sid]['port'] = int(port); save_state(entries)
        return {'ok': True, 'service_id': sid, 'container': name, 'ready': False}
    except Exception:
        return {'ok': False, 'service_id': sid, 'container': name, 'error': '副本已创建但启动/端口发现失败；保留容器供检查'}


# Fixed catalog sources. Only images returned by the selected source are accepted.
CND_HOSTS = {
    'lichan': {'io.chancloud.com'},
    'tgcr': {'tgcr.turing-agi.com', 'tgcr-gz.turing-agi.com'},
    'turingcm': {'resource.turingcm.com'},
}
NIM_CLI = '/usr/local/bin/nim'
CND_IMAGE = re.compile(r'[a-z0-9.-]+/(?:[a-z0-9_.-]+/)*[a-z0-9_.-]+:[a-zA-Z0-9_.-]{1,128}')
CND_MODEL = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._/-]{0,159}')


def cnd_source(request):
    if config().get('allow_cnd_deploy') is not True:
        error('该节点尚未开启国内 NIM 部署')
    source = request.get('source')
    if not isinstance(source, str) or source not in CND_HOSTS:
        error('不支持的国内镜像源')
    if not os.access(NIM_CLI, os.X_OK):
        error('节点未安装 NIM CLI')
    return source


def cnd_catalog(request):
    source = cnd_source(request)
    query = request.get('query', '')
    if not isinstance(query, str) or len(query) > 120 or query.startswith('-') or any(ord(c) < 32 for c in query):
        error('搜索关键词格式无效')
    args = [NIM_CLI, 'search', '--registry', source, '--json']
    if request.get('include_other_regions') is True:
        args.append('--all-region')
    try:
        proc = subprocess.run([*args, '--', query], text=True, capture_output=True, timeout=35, stdin=subprocess.DEVNULL)
        rows = json.loads(proc.stdout) if not proc.returncode else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        rows = None
    if not isinstance(rows, list):
        error('镜像源目录暂不可用，请重试或切换镜像源')
    matches = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        model, image = row.get('model_name'), row.get('image_ref')
        if (not isinstance(model, str) or not CND_MODEL.fullmatch(model)
                or not isinstance(image, str) or not CND_IMAGE.fullmatch(image)
                or image.split('/', 1)[0] not in CND_HOSTS[source]
                or row.get('builder') != 'nvidia'):
            continue
        matches.append({'model': model, 'image': image, 'region': str(row.get('region') or '')[:32],
                        'description': str(row.get('description') or '')[:360],
                        'two_node': row.get('two_node_spark') is True})
    return {'models': matches[:200], 'truncated': len(matches) > 200}


def cnd_selection(request):
    catalog = cnd_catalog({**request, 'query': request.get('model')})
    match = next((r for r in catalog['models'] if r['model'] == request.get('model') and r['image'] == request.get('image')), None)
    if not match or match['two_node']:
        error('镜像已不在所选目录，或要求双节点，请重新搜索')
    return match


def cnd_resource(request):
    resource_id = request.get('resource_id', '')
    alias = request.get('alias', '')
    if not isinstance(resource_id, str) or not RESOURCE.fullmatch(resource_id):
        error('GPU/MIG资源ID无效')
    if not isinstance(alias, str) or not IDENTIFIER.fullmatch(alias):
        error('模型别名须以小写字母开头，最多48字符，可含数字和连字符')
    snap = snapshot()
    resource = next((r for r in snap['resources'] if r['id'] == resource_id), None)
    if not resource or not resource.get('memory_mib'):
        error('目标GPU/MIG资源不可用')
    parent = next(g for g in snap['gpus'] if g['uuid'] == resource['gpu_uuid'])
    if parent['mode'] != parent['pending_mode']:
        error('目标GPU有待生效的MIG变更')
    reason = allocation_error(resource, snap['services'])
    if reason:
        error(reason)
    if any(s.get('alias') == alias for s in snap['services']):
        error('模型别名已存在，请选择其他别名')
    return resource


def cnd_docker(*args, timeout):
    try:
        result = subprocess.run(['/usr/bin/docker', *args], capture_output=True, text=True,
                                timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        error('镜像仓库操作超时，请核对节点网络和镜像状态')
    if result.returncode:
        err = (result.stderr + result.stdout).lower()
        if '451' in err or 'cnd required' in err:
            error('此镜像标签受到分发区域限制，请选择中国区可用标签')
        if any(x in err for x in ('unauthorized', 'authentication required', 'no basic auth', 'access denied', 'denied:')):
            error('镜像访问被拒绝。请在目标节点确认仓库凭据、模型权限和镜像标签')
        if 'manifest unknown' in err or 'no such manifest' in err:
            error('镜像标签不可用，也可能被仓库隐藏，请检查目录或账号权限')
        error('镜像拉取失败，请检查节点网络、平台架构和 Docker 磁盘')
    return result.stdout


def cnd_access(request):
    image = cnd_selection(request)['image']
    with tempfile.TemporaryDirectory(prefix='harbor-anon-') as directory:
        (Path(directory) / 'config.json').write_text('{"auths": {"unused.invalid": {}}}')
        try:
            result = subprocess.run(['/usr/bin/docker', '--config', directory, 'manifest', 'inspect', image],
                                    capture_output=True, text=True, timeout=18, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return {'status': 'unreachable'}
    if result.returncode == 0:
        return {'status': 'public'}
    message = (result.stderr + result.stdout).lower()
    if '451' in message or 'cnd required' in message:
        return {'status': 'region'}
    if any(x in message for x in ('unauthorized', 'authentication required', 'no basic auth', 'access denied', 'denied:')):
        return {'status': 'denied'}
    if 'manifest unknown' in message or 'no such manifest' in message:
        return {'status': 'missing'}
    return {'status': 'unreachable'}


def cnd_pull(request):
    selection = cnd_selection(request)
    cnd_resource(request)
    image = selection['image']
    cnd_docker('pull', image, timeout=3000)
    image_id = command('/usr/bin/docker', 'image', 'inspect', '--format', '{{.Id}}', image).strip()
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id):
        error('无法锚定已下载镜像的本地 ID')
    return {'image_id': image_id}


def cnd_start(request):
    source = cnd_source(request)
    image = request.get('image', '')
    model = request.get('model', '')
    image_id = request.get('image_id', '')
    if (not isinstance(image, str) or not CND_IMAGE.fullmatch(image) or image.split('/', 1)[0] not in CND_HOSTS[source]
            or not isinstance(model, str) or not CND_MODEL.fullmatch(model)
            or not isinstance(image_id, str) or not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id)):
        error('国内 NIM 镜像记录无效')
    resource = cnd_resource(request)
    metadata = json.loads(command('/usr/bin/docker', 'image', 'inspect', image_id))[0]
    if image not in (metadata.get('RepoTags') or []):
        error('镜像标签在下载后已变化，请重新部署')
    sid = 'cnd-' + os.urandom(8).hex()
    name = 'gpu-harbor-' + sid
    port = '8000/tcp'
    payload = {'Image': image_id, 'ExposedPorts': {port: {}},
               'Env': ['NIM_SERVER_PORT=8000', 'NIM_CACHE_PATH=/opt/nim/.cache'],
               'Labels': {'gpu-harbor.nim-source': source, 'gpu-harbor.nim-image': image},
               'HostConfig': {'DeviceRequests': [{'Driver': 'nvidia', 'DeviceIDs': [resource['id']], 'Capabilities': [['gpu']]}],
                              'PortBindings': {port: [{'HostIp': '127.0.0.1', 'HostPort': ''}]},
                              'Mounts': [{'Type': 'volume', 'Source': name + '-cache', 'Target': '/opt/nim/.cache'}]}}
    created = docker_api('/containers/create?name=' + name, payload)
    entries = state()
    entries[sid] = {'name': model, 'served_name': model, 'alias': request['alias'], 'container': name,
                    'container_port': 8000, 'allow_start': True, 'allow_stop': True,
                    'created_by_harbor': True, 'discover_served_name': True}
    try:
        save_state(entries)
    except OSError:
        # Keep a labeled, stopped container for diagnosis without allocating GPU.
        return {'ok': False, 'container': name, 'error': '容器已创建但登记失败，请核查节点状态'}
    try:
        docker_api('/containers/' + created['Id'] + '/start', {})
        return {'ok': True, 'service_id': sid, 'container': name}
    except Exception:
        return {'ok': False, 'service_id': sid, 'container': name,
                'error': 'NIM 已登记但容器启动失败，可到模型列表查看容器并在节点检查日志'}


def discover_served_name(item):
    with model_request(item, '/v1/models') as response:
        rows = json.loads(response.read(1024 * 1024)).get('data', [])
    ids = [row['id'] for row in rows if isinstance(row.get('id'), str) and row['id']]
    preferred = item['served_name']
    if preferred in ids:
        return preferred
    if item.get('discover_served_name') and len(ids) == 1:
        return ids[0]
    return None


def proxy(request):
    item = definitions(config()).get(request.get('service_id'))
    if not item or not item.get('served_name') or request.get('path') not in ['/v1/chat/completions', '/v1/completions']:
        error('上游模型或接口无效')
    container = inspect(item['container'])
    if not container['State'].get('Running'):
        error('模型容器未运行')
    item = live_endpoint(item, container)
    body = request.get('body')
    if not isinstance(body, dict):
        error('请求正文无效')
    body['model'] = discover_served_name(item) if item.get('discover_served_name') else item['served_name']
    if not body['model']:
        error('NIM尚未就绪或模型ID无法唯一确定')
    try:
        response = model_request(item, request['path'], body)
    except urllib.error.HTTPError as exc:
        print(json.dumps({'status': exc.code, 'content_type': 'application/json'}), flush=True)
        return
    with response:
        print(json.dumps({'status': response.status, 'content_type': response.headers.get('Content-Type', 'application/json')}), flush=True)
        while chunk := response.read1(8192):
            print(json.dumps({'chunk': base64.b64encode(chunk).decode()}), flush=True)
        print(json.dumps({'end': True}), flush=True)


def main():
    if len(sys.argv) != 1:
        error('节点worker不接受命令行参数')
    raw = sys.stdin.buffer.readline(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        error('节点请求过大')
    request = json.loads(raw)
    op = request.get('op')
    if op == 'proxy':
        proxy(request); return
    readonly = {'snapshot': lambda: snapshot(), 'lifecycle_plan': lambda: lifecycle_plan(request),
                'batch_plan': lambda: batch_plan(request), 'replica_plan': lambda: replica_plan(request),
                'cnd_catalog': lambda: cnd_catalog(request), 'cnd_access': lambda: cnd_access(request), 'cnd_pull': lambda: cnd_pull(request)}
    mutations = {'lifecycle_apply': lambda: lifecycle_apply(request), 'batch_apply': lambda: batch_apply(request), 'replica_apply': lambda: replica_apply(request), 'cnd_start': lambda: cnd_start(request)}
    if op in readonly:
        result = readonly[op]()
    elif op in mutations:
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (STATE / 'operations.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = mutations[op]()
    else:
        error('节点操作不受支持')
    print(json.dumps(result))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        message = str(exc) if isinstance(exc, ValueError) else '节点操作失败，请检查节点连接、策略及实际状态'
        print(json.dumps({'error': message}), flush=True); sys.exit(1)
