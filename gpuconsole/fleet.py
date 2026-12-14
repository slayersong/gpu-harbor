"""Multi-node control and streaming inference over authenticated SSH stdio."""
import asyncio
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import time

import httpx

WORKER = '/usr/local/libexec/gpu-harbor-node.py'
NAME = re.compile(r'[a-z][a-z0-9-]{0,47}')


class FleetStream(httpx.AsyncByteStream):
    def __init__(self, process, release):
        self.process, self.release, self.closed = process, release, False

    async def __aiter__(self):
        try:
            while line := await asyncio.wait_for(self.process.stdout.readline(), 180):
                event = json.loads(line)
                if event.get('end'):
                    return
                if 'chunk' not in event:
                    raise RuntimeError('节点流式响应中断')
                yield base64.b64decode(event['chunk'], validate=True)
            raise RuntimeError('节点响应提前结束')
        finally:
            await self.aclose()

    async def aclose(self):
        if self.closed:
            return
        self.closed = True
        self.release()
        if self.process.returncode is None:
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(self.process.wait(), 3)
            except TimeoutError:
                self.process.kill(); await self.process.wait()


class Fleet:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.lock = asyncio.Lock()
        self.refresh_lock = asyncio.Lock()
        self.cached, self.cached_at = None, 0
        self.inflight, self.round_robin = {}, {}

    def nodes(self):
        path = Path(os.getenv('NODES_CONFIG', str(self.directory / 'nodes.json')))
        if not path.exists():
            return []
        st = path.stat()
        if st.st_uid not in [0, os.getuid()] or st.st_mode & 0o022:
            raise ValueError('节点注册文件权限不安全')
        nodes = json.loads(path.read_text()).get('nodes', [])
        if not isinstance(nodes, list) or len(nodes) > 32:
            raise ValueError('最多登记32个节点')
        seen = set()
        for n in nodes:
            if not isinstance(n, dict):
                raise ValueError('节点条目必须是对象')
            if not NAME.fullmatch(n.get('id', '')) or n['id'] in seen:
                raise ValueError('节点ID无效或重复')
            seen.add(n['id'])
            if n.get('transport') not in ['local', 'ssh']:
                raise ValueError('节点连接类型无效')
            self.argv(n)
        return nodes

    def argv(self, node):
        if node.get('transport') == 'local':
            return ['/usr/bin/python3', '-I', WORKER]
        host, user = node.get('host', ''), node.get('user', '')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.:-]{0,252}', host) or not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_-]{0,63}', user):
            raise ValueError('SSH主机或用户名无效')
        port = node.get('port', 22)
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('SSH端口无效')
        key, hosts = node.get('identity_file', ''), node.get('known_hosts_file', '')
        if not Path(key).is_absolute() or not Path(hosts).is_absolute():
            raise ValueError('SSH私钥和known_hosts需要服务器上的绝对路径')
        return ['/usr/bin/ssh', '-F', '/dev/null', '-T', '-p', str(port), '-i', key,
                '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
                '-o', 'UserKnownHostsFile=' + hosts, '-o', 'ConnectTimeout=10',
                '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes', '-o', 'PermitLocalCommand=no',
                user + '@' + host, '/usr/bin/python3 -I ' + WORKER]

    def node(self, node_id):
        node = next((n for n in self.nodes() if n['id'] == node_id), None)
        if not node:
            raise ValueError('节点不存在')
        return node

    def registry_fingerprint(self):
        return hashlib.sha256(json.dumps(self.nodes(), sort_keys=True).encode()).hexdigest()

    async def spawn(self, node_id):
        node = self.node(node_id)
        if node['transport'] == 'ssh':
            for field in ['identity_file', 'known_hosts_file']:
                p = Path(node[field]); st = p.stat()
                mask = 0o077 if field == 'identity_file' else 0o022
                if st.st_uid not in [0, os.getuid()] or st.st_mode & mask:
                    raise ValueError('SSH私钥或known_hosts文件权限不安全')
        environment = dict(os.environ)
        if node['transport'] == 'local':
            environment['GPU_HARBOR_NODE_STATE'] = str(self.directory / 'node-state')
        return await asyncio.create_subprocess_exec(*self.argv(node), env=environment,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=2 * 1024 * 1024)

    async def call(self, node_id, request, timeout=300):
        try:
            p = await self.spawn(node_id)
        except OSError:
            raise ValueError('节点连接工具或SSH凭证文件不可用')
        data = json.dumps(request, ensure_ascii=False).encode() + b'\n'
        if len(data) > 2 * 1024 * 1024:
            p.kill(); await p.wait(); raise ValueError('节点请求过大')
        try:
            async def exchange():
                p.stdin.write(data); await p.stdin.drain(); p.stdin.close()
                chunks, size = [], 0
                while chunk := await p.stdout.read(65536):
                    size += len(chunk)
                    if size > 2 * 1024 * 1024:
                        raise ValueError('节点响应过大')
                    chunks.append(chunk)
                await p.wait()
                return b''.join(chunks)
            output = await asyncio.wait_for(exchange(), timeout)
            result = json.loads(output)
            if result.get('error') and 'ok' not in result:
                raise ValueError(result['error'])
            if p.returncode:
                raise ValueError('节点worker执行失败')
            return result
        except (json.JSONDecodeError, OSError):
            raise ValueError('节点连接/认证失败，或worker未安装')
        except (TimeoutError, asyncio.CancelledError):
            if p.returncode is None:
                p.kill(); await p.wait()
            # A remote mutation may continue after SSH disconnect. Never retry blindly.
            raise ValueError('节点操作超时或连接中断，请核查实际状态，勿重复执行')
        finally:
            if p.returncode is None:
                p.kill(); await p.wait()

    async def snapshot(self, force=False):
        async with self.refresh_lock:
            if not force and self.cached is not None and time.monotonic() - self.cached_at < 8:
                return copy.deepcopy(self.cached)
            nodes = self.nodes()
            gate = asyncio.Semaphore(8)
            async def one(n):
                async with gate:
                    base = {'id': n['id'], 'name': n.get('name', n['id']), 'transport': n['transport']}
                    try:
                        result = await self.call(n['id'], {'op': 'snapshot'})
                        fields = ['gpus', 'resources', 'services', 'templates', 'host_memory_total', 'host_memory_available', 'mig_available', 'sampled_at', 'cnd_available']
                        return {**{k: v for k, v in result.items() if k in fields}, **base, 'online': True, 'error': None}
                    except Exception:
                        old = next((x for x in (self.cached or {}).get('nodes', []) if x['id'] == n['id']), {})
                        services = [{**x, 'state': 'offline', 'running': None} for x in old.get('services', [])]
                        return {**old, **base, 'online': False, 'error': '节点不可达，请检查SSH、worker及权限',
                                'services': services, 'gpus': old.get('gpus', []), 'resources': old.get('resources', []), 'templates': old.get('templates', [])}
            result = {'nodes': await asyncio.gather(*(one(n) for n in nodes)), 'sampled_at': time.time()}
            self.cached, self.cached_at = result, time.monotonic()
            return copy.deepcopy(result)

    async def catalog(self):
        pools = {}
        snap = await self.snapshot()
        for node in snap['nodes']:
            for service in node['services']:
                alias = service.get('alias')
                if not alias or not NAME.fullmatch(alias) or not service.get('served_name'):
                    continue
                model_id = 'nim:' + alias
                pool = pools.setdefault(model_id, {'id': model_id, 'name': alias, 'served_name': alias,
                    'publisher': 'NVIDIA NIM', 'parameters': '', 'replicas': [], 'state': 'stopped', 'upstream_name': service['served_name']})
                pool['replicas'].append({'node_id': node['id'], **service})
                if pool['upstream_name'] != service['served_name']:
                    pool['state'] = 'error'
                    pool['error'] = '同一别名绑定了不同上游模型ID'
                if service['state'] == 'ready' and pool['state'] != 'error':
                    pool['state'] = 'ready'
                elif service['state'] == 'offline' and pool['state'] == 'stopped':
                    pool['state'] = 'offline'
        return pools

    async def proxy(self, model_id, body, path):
        catalog = await self.catalog()
        pool = catalog.get(model_id)
        replicas = [r for r in (pool or {}).get('replicas', []) if r['state'] == 'ready' and pool['state'] == 'ready']
        if not replicas:
            raise ValueError('该模型没有可用副本')
        cursor = self.round_robin.get(model_id, 0)
        ordered = replicas[cursor % len(replicas):] + replicas[:cursor % len(replicas)]
        target = min(ordered, key=lambda x: self.inflight.get((x['node_id'], x['id']), 0))
        self.round_robin[model_id] = cursor + 1
        identity = (target['node_id'], target['id'])
        self.inflight[identity] = self.inflight.get(identity, 0) + 1
        released = False
        def release():
            nonlocal released
            if not released:
                released = True; self.inflight[identity] = max(0, self.inflight.get(identity, 0) - 1)
        p = None
        try:
            p = await self.spawn(target['node_id'])
            request = {'op': 'proxy', 'service_id': target['id'], 'path': path, 'body': body}
            p.stdin.write(json.dumps(request, ensure_ascii=False).encode() + b'\n'); await p.stdin.drain(); p.stdin.close()
            header = json.loads(await asyncio.wait_for(p.stdout.readline(), 180))
            if 'status' not in header:
                raise ValueError('模型节点拒绝请求')
            response = httpx.Response(header['status'], headers={'content-type': header.get('content_type', 'application/json')},
                                      stream=FleetStream(p, release))
            return response
        except BaseException:
            release()
            if p and p.returncode is None:
                p.kill(); await p.wait()
            raise
