"""Local-host hardware operations via a narrowly scoped root-owned socket helper."""
import asyncio
import json
import os
import re
import time


class MigManager:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.cache_lock = asyncio.Lock()
        self.cached = None
        self.cached_at = 0

    async def call(self, request):
        path = os.getenv('MIG_HELPER_SOCKET', '/run/gpu-harbor-mig.sock')
        async def exchange():
            reader, writer = await asyncio.open_unix_connection(path)
            try:
                writer.write(json.dumps(request).encode())
                await writer.drain()
                writer.write_eof()
                parts, size = [], 0
                while chunk := await reader.read(65536):
                    size += len(chunk)
                    if size > 1024 * 1024:
                        raise ValueError('MIG helper 响应过大')
                    parts.append(chunk)
                result = json.loads(b''.join(parts))
                if 'error' in result and 'ok' not in result:
                    raise ValueError(result['error'])
                return result
            finally:
                writer.close()
                await writer.wait_closed()
        try:
            return await asyncio.wait_for(exchange(), timeout=180)
        except (OSError, json.JSONDecodeError):
            raise ValueError('MIG 管理组件未安装或连接失败；可查看 GPU，不可执行切割')
        except TimeoutError:
            raise ValueError('MIG 操作超时，请核查硬件实际状态后重新预览，勿重复执行')

    async def status(self):
        async with self.cache_lock:
            if self.cached is not None and time.monotonic() - self.cached_at < 8:
                return self.cached
            try:
                value = {**await self.call({'action': 'status'}), 'available': True, 'error': None}
            except ValueError as exc:
                # Read-only discovery remains available without installing any root service.
                # This never reads the protected policy or invokes mutation/handle checks.
                try:
                    from scripts.mig_helper import inventory
                    cards = await asyncio.to_thread(inventory)
                except Exception:
                    cards = []
                value = {'available': False, 'gpus': cards, 'error': str(exc)}
            self.cached, self.cached_at = value, time.monotonic()
            return value


def gpu_role(store, uuid):
    return store.setting('gpu_role:' + uuid) or 'unassigned'


def validate_uuid(uuid):
    if not re.fullmatch(r'GPU-[0-9a-fA-F-]{36}', uuid):
        raise ValueError('GPU UUID 无效')


def ensure_shared(store, uuid, cluster):
    validate_uuid(uuid)
    if gpu_role(store, uuid) != 'shared':
        raise ValueError('请先将该卡标记为共享算力卡；NIM 专用卡受保护')
    for model in cluster.state.get('models', []):
        if model.get('replicas') and model.get('gpu_uuid') in [None, uuid]:
            raise ValueError('已有模型申请该卡或自动分配 GPU，请先停止相关模型并进入维护窗口')
