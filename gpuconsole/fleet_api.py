import secrets
import time

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field


class FleetPlan(BaseModel):
    kind: str
    node_id: str | None = None
    service_id: str | None = None
    action: str | None = None
    operations: list[dict] = Field(default_factory=list, max_length=32)
    allocations: list[dict] = Field(default_factory=list, max_length=32)


class FleetConfirm(BaseModel):
    targets: list[str] = Field(max_length=64)
    stop_services: bool = False
    confirmation: str


def register_fleet(app, store, admin, fleet):
    plans = {}

    @app.get('/api/fleet')
    async def fleet_status(s=Depends(admin)):
        try:
            state = await fleet.snapshot()
            return {**state, 'models': list((await fleet.catalog()).values())}
        except ValueError as exc:
            raise HTTPException(409, str(exc))

    async def build(body):
        tasks, affected, targets = [], [], []
        if body.kind == 'lifecycle':
            if not body.node_id or not body.service_id or body.action not in ['start', 'stop']:
                raise ValueError('请选择节点、服务和启停操作')
            plan = await fleet.call(body.node_id, {'op': 'lifecycle_plan', 'service_id': body.service_id, 'action': body.action})
            if plan.get('service_id') != body.service_id or plan.get('action') != body.action:
                raise ValueError('节点返回的服务操作与预览请求不符')
            tasks.append({**plan, 'node_id': body.node_id, 'op': 'lifecycle_apply'})
            targets.append(body.node_id + '/' + body.service_id)
            if body.action == 'stop':
                affected.append({'node_id': body.node_id, 'name': plan['container']})
        elif body.kind == 'mig_batch':
            if not body.operations:
                raise ValueError('请至少选择一张GPU')
            grouped = {}
            for op in body.operations:
                if set(op) - {'node_id', 'gpu_uuid', 'mode', 'profiles'}:
                    raise ValueError('GPU操作字段无效')
                node_id = op.get('node_id')
                target = str(node_id) + '/' + str(op.get('gpu_uuid'))
                if target in targets:
                    raise ValueError('不能重复选择GPU')
                targets.append(target)
                grouped.setdefault(node_id, []).append({k: v for k, v in op.items() if k != 'node_id'})
            for node_id, operations in grouped.items():
                plan = await fleet.call(node_id, {'op': 'batch_plan', 'operations': operations})
                if plan.get('operations') != operations:
                    raise ValueError('节点返回的GPU操作与预览请求不符')
                tasks.append({**plan, 'node_id': node_id, 'op': 'batch_apply'})
                affected.extend({'node_id': node_id, 'name': x['name'], 'container': x['container'], 'gpu_refs': x['gpu_refs']}
                                for x in plan['affected_services'])
        elif body.kind == 'replicas':
            if not body.allocations:
                raise ValueError('请选择副本的目标资源')
            requested_memory, available = {}, {}
            aliases = set()
            for allocation in body.allocations:
                if set(allocation) != {'node_id', 'template_id', 'resource_id'}:
                    raise ValueError('副本资源字段无效')
                node_id = allocation['node_id']
                target = node_id + '/' + allocation['resource_id']
                if target in targets:
                    raise ValueError('同一资源不能重复分配')
                targets.append(target)
                plan = await fleet.call(node_id, {'op': 'replica_plan', **{k: v for k, v in allocation.items() if k != 'node_id'}})
                if plan.get('resource_id') != allocation['resource_id'] or plan.get('template_id') != allocation['template_id']:
                    raise ValueError('节点返回的副本资源与预览请求不符')
                tasks.append({**plan, 'node_id': node_id, 'op': 'replica_apply'})
                aliases.add((plan.get('alias'), plan.get('served_name')))
                requested_memory[node_id] = requested_memory.get(node_id, 0) + plan['host_memory_bytes']
                available[node_id] = min(available.get(node_id, plan['host_available_bytes']), plan['host_available_bytes'])
            if len(aliases) != 1 or not next(iter(aliases))[0]:
                raise ValueError('批量副本必须使用相同模型别名和上游模型ID')
            if any(requested_memory[n] > available[n] for n in requested_memory):
                raise ValueError('批量副本的主机内存上限合计超过节点可用内存')
        else:
            raise ValueError('不支持的多节点操作')
        return {'kind': body.kind, 'tasks': tasks, 'affected_services': affected, 'targets': targets,
                'registry_fingerprint': fleet.registry_fingerprint()}

    @app.post('/api/fleet/plans')
    async def preview_fleet(body: FleetPlan, s=Depends(admin)):
        async with fleet.lock:
            try:
                plan = await build(body)
            except ValueError as exc:
                raise HTTPException(409, str(exc))
            now = time.time()
            for key in list(plans):
                if plans[key]['expires'] < now:
                    del plans[key]
            if len(plans) >= 32:
                raise HTTPException(429, '待确认方案过多')
            token = secrets.token_urlsafe(24)
            plans[token] = {'plan': plan, 'request': body, 'session': s['token'], 'expires': now + 120}
            return {**plan, 'plan_id': token, 'expires_in': 120}

    @app.post('/api/fleet/plans/{plan_id}/execute')
    async def apply_fleet(plan_id: str, body: FleetConfirm, s=Depends(admin)):
        async with fleet.lock:
            item = plans.get(plan_id)
            if not item or item['session'] != s['token'] or item['expires'] < time.time():
                raise HTTPException(409, '方案过期或不属于当前会话')
            plan = item['plan']
            if body.confirmation != '确认变更' or sorted(body.targets) != sorted(plan['targets']):
                raise HTTPException(400, '请逐项确认目标并输入“确认变更”')
            if plan['affected_services'] and not body.stop_services:
                raise HTTPException(400, '必须明确确认暂停列出的NIM/模型服务')
            plans.pop(plan_id)
            try:
                if fleet.registry_fingerprint() != plan['registry_fingerprint']:
                    raise ValueError('节点注册配置变化，请重新预览')
                # Revalidate ALL nodes before any stop or creation begins.
                current = await build(item['request'])
                if [t['fingerprint'] for t in current['tasks']] != [t['fingerprint'] for t in plan['tasks']]:
                    raise ValueError('容器、资源或节点策略变化，请重新预览')
            except ValueError as exc:
                raise HTTPException(409, str(exc))
            results = []
            for task in plan['tasks']:
                try:
                    result = await fleet.call(task['node_id'], {k: v for k, v in task.items() if k != 'node_id'})
                except Exception:
                    result = {'ok': False, 'error': '节点操作中断，需核查实际状态；不自动重试'}
                results.append({'node_id': task['node_id'], **result})
                if not result.get('ok'):
                    break
            fleet.cached = None
            ok = len(results) == len(plan['tasks']) and all(x.get('ok') for x in results)
            store.audit('fleet.operation_completed' if ok else 'fleet.operation_partial',
                        {'kind': plan['kind'], 'targets': plan['targets'], 'ok': ok})
            return {'ok': ok, 'results': results,
                    'message': '操作已提交；模型副本需等待实际就绪' if ok else '部分操作未完成，请核查各节点；服务不会自动恢复或盲目重试'}
