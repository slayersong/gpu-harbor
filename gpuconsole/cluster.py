import asyncio
import copy
import csv
import io
import json
import os
import re
import time

import httpx


MODELS = {
    'qwen3-4b': {'deployment': 'nim-qwen3-4b', 'name': 'Qwen3 4B', 'served_name': 'Qwen/Qwen3-4B-Instruct-2507', 'publisher': 'Qwen', 'parameters': '4B', 'description': '中文对话 · 指令遵循', 'color': 'mint'},
    'phi4-mini': {'deployment': 'nim-phi4-mini', 'name': 'Phi-4 Mini', 'served_name': 'microsoft/Phi-4-mini-instruct', 'publisher': 'Microsoft', 'parameters': '3.8B', 'description': '轻量推理 · 英文与代码', 'color': 'violet'},
}


def quantity(value, memory=False):
    value = str(value or 0)
    units = {'Ki': 1024, 'Mi': 1024 ** 2, 'Gi': 1024 ** 3, 'Ti': 1024 ** 4, 'K': 1000, 'M': 10 ** 6, 'G': 10 ** 9}
    for unit, factor in units.items():
        if value.endswith(unit):
            return float(value[:-len(unit)]) * factor
    if value.endswith('m'):
        return float(value[:-1]) / 1000
    return float(value)


def pod_requests(pod):
    def resources(containers):
        return [(quantity(c.get('resources', {}).get('requests', {}).get('cpu', 0)), quantity(c.get('resources', {}).get('requests', {}).get('memory', 0), True)) for c in containers]
    regular = resources(pod.get('spec', {}).get('containers', []))
    init = resources(pod.get('spec', {}).get('initContainers', []))
    return (max(sum(x[0] for x in regular), max((x[0] for x in init), default=0)), max(sum(x[1] for x in regular), max((x[1] for x in init), default=0)))


class Cluster:
    def __init__(self):
        self.context = os.getenv('KUBE_CONTEXT', 'hami')
        self.namespace = os.getenv('MODEL_NAMESPACE', 'nim-models')
        self.state = {'sampled_at': None, 'errors': ['正在连接服务器'], 'gpus': [], 'migs': [], 'models': [], 'node': None}
        self.lock = asyncio.Lock()
        self.commands_lock = asyncio.Lock()

    async def command(self, *args, timeout=20):
        proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout)
        except (TimeoutError, asyncio.CancelledError):
            proc.kill()
            await proc.wait()
            raise
        if proc.returncode:
            # Never return subprocess stderr (could contain credentials/config) to a browser.
            raise RuntimeError(f'{args[0]} 执行失败，退出码 {proc.returncode}')
        return stdout.decode()

    async def kubectl(self, *args):
        cache = os.path.join(os.getenv('CONSOLE_DATA', str(__import__('pathlib').Path(__file__).resolve().parent.parent / 'data')), 'kube-cache')
        return await self.command(os.getenv('KUBECTL', '/usr/local/bin/kubectl'), '--cache-dir', cache, '--context', self.context, *args)

    async def refresh(self):
        async with self.lock:
            errors = []
            old = self.state
            try:
                node_doc, pod_doc, workloads, gpu_csv, gpu_list = await asyncio.gather(
                    self.kubectl('get', 'nodes', '-o', 'json'), self.kubectl('get', 'pods', '-A', '-o', 'json'),
                    self.kubectl('-n', self.namespace, 'get', 'deployment,service', '-o', 'json'),
                    self.command('nvidia-smi', '--query-gpu=uuid,name,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw', '--format=csv,noheader,nounits'),
                    self.command('nvidia-smi', '-L'))
                nodes = json.loads(node_doc)['items']
                pods = json.loads(pod_doc)['items']
                items = json.loads(workloads)['items']
                gpus = []
                number = lambda x: float(x.strip()) if re.fullmatch(r'[0-9.]+', x.strip()) else None
                for row in csv.reader(io.StringIO(gpu_csv)):
                    gpus.append(dict(zip(['uuid', 'name', 'memory_total_mib', 'memory_used_mib', 'utilization', 'temperature', 'power_w'], [row[0].strip(), row[1].strip(), *[number(v) for v in row[2:]]])))
                migs = []
                parent = None
                for line in gpu_list.splitlines():
                    if line.startswith('GPU '):
                        parent = re.search(r'UUID: ([^)]+)', line).group(1)
                    elif 'MIG ' in line:
                        match = re.search(r'MIG (\S+)\s+Device\s+(\d+): \(UUID: ([^)]+)', line)
                        if match:
                            migs.append({'profile': match[1], 'device': int(match[2]), 'uuid': match[3], 'parent': parent, 'model': None})
                node = nodes[0]
                name = node['metadata']['name']
                alloc = node['status']['allocatable']
                reserved = [pod_requests(p) for p in pods if p['status'].get('phase') not in ['Succeeded', 'Failed'] and p['spec'].get('nodeName') in [name, None]]
                node_state = {'name': name, 'cpu_total': quantity(alloc['cpu']), 'memory_total': quantity(alloc['memory'], True), 'cpu_reserved': sum(p[0] for p in reserved), 'memory_reserved': sum(p[1] for p in reserved), 'ready': any(c['type'] == 'Ready' and c['status'] == 'True' for c in node['status'].get('conditions', []))}
                node_ip = next(a['address'] for a in node['status']['addresses'] if a['type'] == 'InternalIP')
                if not re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', node_ip):
                    raise RuntimeError('节点地址无效')
                model_states = []
                for key, info in MODELS.items():
                    deploy = next(x for x in items if x['kind'] == 'Deployment' and x['metadata']['name'] == info['deployment'])
                    service = next(x for x in items if x['kind'] == 'Service' and x['metadata']['name'] == info['deployment'])
                    model_pods = [p for p in pods if p['metadata']['namespace'] == self.namespace and p['metadata'].get('labels', {}).get('app') == info['deployment'] and p['status'].get('phase') not in ['Succeeded', 'Failed']]
                    running = [p for p in model_pods if not p['metadata'].get('deletionTimestamp')]
                    replicas = deploy['spec'].get('replicas', 0)
                    ready = deploy.get('status', {}).get('readyReplicas', 0)
                    state = 'stopped' if replicas == 0 and not model_pods else 'stopping' if replicas == 0 else 'ready' if ready >= replicas else 'starting'
                    reason = None
                    assigned = []
                    for p in model_pods:
                        annotations = p['metadata'].get('annotations', {})
                        raw = annotations.get('hami.io/vgpu-mig-allocations', '')
                        for m in migs:
                            if m['uuid'] in raw:
                                m['model'] = key
                                assigned.append(m['uuid'])
                        for cs in p.get('status', {}).get('containerStatuses', []):
                            waiting = cs.get('state', {}).get('waiting', {})
                            if waiting.get('reason'):
                                reason = waiting['reason']
                    template = deploy['spec']['template']
                    requests = pod_requests({'spec': template['spec']})
                    model_states.append({**info, 'id': key, 'state': state, 'replicas': replicas, 'ready': ready, 'reason': reason, 'resource_version': deploy['metadata']['resourceVersion'], 'cpu_request': requests[0], 'memory_request': requests[1], 'gpu_request': 1, 'gpu_memory_mib': 16032, 'gpu_uuid': template['metadata'].get('annotations', {}).get('nvidia.com/use-gpuuuid'), 'assigned_migs': list(set(assigned)), 'pods': [{'name': p['metadata']['name'], 'phase': p['status'].get('phase'), 'deleting': bool(p['metadata'].get('deletionTimestamp'))} for p in model_pods], '_upstream': f'http://{node_ip}:{next(p["nodePort"] for p in service["spec"]["ports"] if p["port"] == 8080)}'})
                self.state = {'sampled_at': time.time(), 'errors': errors, 'gpus': gpus, 'migs': migs, 'models': model_states, 'node': node_state}
            except Exception:
                self.state = {**old, 'errors': ['实时采集失败；保留上次采样，所有变更已禁用。']}
            return self.public_state()

    def public_state(self):
        value = copy.deepcopy(self.state)
        for m in value['models']:
            m.pop('_upstream', None)
        return value

    def model(self, model_id):
        return next((m for m in self.state['models'] if m['id'] == model_id), None)

    async def plan(self, model_id, action, gpu_uuid=None):
        if model_id not in MODELS or action not in ['start', 'stop', 'assign']:
            raise ValueError('无效的模型操作')
        await self.refresh()
        if self.state['errors'] or not self.state['sampled_at']:
            raise ValueError('无法确认集群实时状态，已禁止变更')
        model = self.model(model_id)
        if model['state'] == 'stopping' or (model['state'] == 'starting' and action != 'stop'):
            raise ValueError('服务正在切换，请等待完成后再操作')
        if action == 'start' and model['replicas']:
            raise ValueError('模型已处于启动状态')
        if action == 'stop' and not model['replicas']:
            raise ValueError('模型已经停止')
        if action == 'assign' and model['replicas']:
            raise ValueError('请先停止模型，再修改 GPU 分配')
        if action == 'assign' and gpu_uuid not in [g['uuid'] for g in self.state['gpus']]:
            raise ValueError('GPU 不存在或已变化')
        node = self.state['node']
        if action == 'start':
            if not node['ready']:
                raise ValueError('节点尚未 Ready')
            if node['memory_reserved'] + model['memory_request'] > node['memory_total']:
                raise ValueError('节点内存预留不足；请先停止其他服务或调整其资源请求')
            if node['cpu_reserved'] + model['cpu_request'] > node['cpu_total']:
                raise ValueError('节点 CPU 预留不足')
            desired_gpu = model['gpu_uuid']
            candidates = [m for m in self.state['migs'] if not desired_gpu or m['parent'] == desired_gpu]
            active = sum(1 for m in self.state['models'] if m['replicas'] and (not desired_gpu or m['gpu_uuid'] in [None, desired_gpu]))
            if active >= len(candidates):
                raise ValueError('没有可用的 MIG 配额')
        return {'model_id': model_id, 'model_name': model['name'], 'action': action, 'gpu_uuid': gpu_uuid, 'resource_version': model['resource_version'], 'impact': '将停止模型，正在执行的推理可能中断；模型文件与 API Key 保留。' if action == 'stop' else '将启动一个 NIM 实例，占用 1 个 1g.16gb MIG 配额。首次加载可能需要数分钟。' if action == 'start' else '将修改模型的物理 GPU 约束。HAMi 在启动时选择具体 MIG 实例，不重切分硬件。', 'memory_request': model['memory_request'], 'cpu_request': model['cpu_request']}

    async def execute(self, plan):
        async with self.commands_lock:
            current = await self.plan(plan['model_id'], plan['action'], plan.get('gpu_uuid'))
            if current['resource_version'] != plan['resource_version']:
                raise ValueError('模型配置已变化，请重新预览操作')
            model = self.model(plan['model_id'])
            if plan['action'] == 'assign':
                patch = {'metadata': {'resourceVersion': plan['resource_version']}, 'spec': {'template': {'metadata': {'annotations': {'nvidia.com/use-gpuuuid': plan['gpu_uuid'], 'nvidia.com/vgpu-mode': 'mig'}}}}}
                await self.kubectl('-n', self.namespace, 'patch', 'deployment', model['deployment'], '--type=merge', '-p', json.dumps(patch))
            else:
                patch = {'metadata': {'resourceVersion': plan['resource_version']}, 'spec': {'replicas': 0 if plan['action'] == 'stop' else 1}}
                await self.kubectl('-n', self.namespace, 'patch', 'deployment', model['deployment'], '--type=merge', '-p', json.dumps(patch))
            await self.refresh()
            return self.public_state()
