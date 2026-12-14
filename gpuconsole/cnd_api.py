"""Admin-only catalog and background deployments on enrolled GPU nodes."""
import asyncio
import json
from pathlib import Path
import secrets
import time
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field


Source = Literal['lichan', 'tgcr', 'turingcm']


class CatalogRequest(BaseModel):
    node_id: str = Field(max_length=48)
    source: Source = 'lichan'
    query: str = Field(default='', max_length=120)
    include_other_regions: bool = False


class ImageRequest(CatalogRequest):
    model: str = Field(min_length=1, max_length=160)
    image: str = Field(min_length=1, max_length=320)


class DeployRequest(ImageRequest):
    resource_id: str = Field(pattern=r'^(GPU|MIG)-[a-fA-F0-9-]{36}$')
    alias: str = Field(pattern=r'^[a-z][a-z0-9-]{0,47}$')


def register_cnd(app, store, admin, fleet):
    path = Path(store.directory) / 'cnd-jobs.json'
    jobs = json.loads(path.read_text()) if path.exists() else []
    tasks = set()
    for job in jobs:
        if job['status'] in ('pulling', 'starting'):
            job.update(status='interrupted', detail='后台重启。请核查节点镜像和模型列表后再重试。')

    def save():
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(jobs, ensure_ascii=False))
        tmp.chmod(0o600)
        tmp.replace(path)

    async def run(job, body):
        args = body.model_dump()
        node_id = args.pop('node_id')
        try:
            pulled = await fleet.call(node_id, {**args, 'op': 'cnd_pull'}, timeout=3120)
            job.update(status='starting', detail='镜像已下载，正在复查资源并启动')
            save()
            async with fleet.lock:
                result = await fleet.call(node_id, {**args, 'op': 'cnd_start', 'image_id': pulled['image_id']})
                fleet.cached = None
            job.update(status='started' if result['ok'] else 'failed',
                       detail=result.get('error') or '容器已登记，模型加载状态见模型列表',
                       container=result.get('container'))
        except ValueError as exc:
            job.update(status='failed', detail=str(exc))
        except Exception:
            job.update(status='failed', detail='部署中断，请在模型列表和目标节点核查实际状态')
        finally:
            save()
            store.audit('fleet.cnd_deployment', {'node_id': node_id, 'alias': job['alias'], 'status': job['status']})

    @app.post('/api/fleet/cnd/search')
    async def search(body: CatalogRequest, s=Depends(admin)):
        args = body.model_dump()
        node = args.pop('node_id')
        try:
            return await fleet.call(node, {**args, 'op': 'cnd_catalog'})
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post('/api/fleet/cnd/access')
    async def access(body: ImageRequest, s=Depends(admin)):
        args = body.model_dump()
        node = args.pop('node_id')
        try:
            return await fleet.call(node, {**args, 'op': 'cnd_access'})
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get('/api/fleet/cnd/jobs')
    def job_list(s=Depends(admin)):
        return {'jobs': jobs[:20]}

    @app.post('/api/fleet/cnd/jobs', status_code=202)
    async def deploy(body: DeployRequest, s=Depends(admin)):
        async with fleet.lock:
            try:
                fleet.node(body.node_id)
                if any(j['status'] in ('pulling', 'starting') and
                       (j['node_id'] == body.node_id or j['alias'] == body.alias) for j in jobs):
                    raise ValueError('该节点或模型别名已有部署任务，请等待任务完成')
                catalog = await fleet.catalog()
                if 'nim:' + body.alias in catalog:
                    raise ValueError('模型别名已存在，请使用其他别名')
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            job = {'id': secrets.token_hex(8), 'node_id': body.node_id, 'source': body.source,
                   'model': body.model, 'alias': body.alias, 'created': time.time(),
                   'status': 'pulling', 'detail': '正在核对镜像源、检查资源并下载镜像'}
            jobs.insert(0, job)
            retained = [j for j in jobs if j['status'] in ('pulling', 'starting')]
            completed = [j for j in jobs if j['status'] not in ('pulling', 'starting')][:20]
            jobs[:] = sorted(retained + completed, key=lambda j: j['created'], reverse=True)
            save()
            task = asyncio.create_task(run(job, body))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        return job
