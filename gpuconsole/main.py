import asyncio
import contextlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .cluster import Cluster, MODELS
from .courses import register_courses
from .mig import MigManager, ensure_shared, gpu_role, validate_uuid
from .local_docs import GUIDES, document_page
from .fleet import Fleet
from .fleet_api import register_fleet
from .video import SCOPE as VIDEO_SCOPE, VideoQueue, register_video
from .store import SESSION_IDLE_SECONDS, Store, digest, verify_password

ROOT = Path(__file__).resolve().parent.parent


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(min_length=6, max_length=128)
    confirm_password: str = Field(min_length=6, max_length=128)


class GpuRole(BaseModel):
    gpu_uuid: str = Field(max_length=80)
    role: str = Field(max_length=20)


class MigPlan(BaseModel):
    gpu_uuid: str = Field(max_length=80)
    mode: str = Field(max_length=20)
    profiles: list[int] = Field(default_factory=list, max_length=16)


class MigConfirmation(BaseModel):
    confirm_gpu_uuid: str = Field(max_length=80)


class ClientInput(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    note: str = Field(default='', max_length=300)


class KeyInput(BaseModel):
    client_id: str
    name: str = Field(min_length=1, max_length=64)
    models: list[str] = Field(min_length=1, max_length=10)
    rpm: int = Field(default=30, ge=1, le=600)
    concurrency: int = Field(default=2, ge=1, le=16)
    days: int = Field(default=30, ge=1, le=365)


class KeyAlias(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class PlanInput(BaseModel):
    model_id: str
    action: str
    gpu_uuid: str | None = None


def create_app(directory=None, cluster=None, transport=None, poll=True, mig_manager=None, fleet_manager=None):
    store = Store(directory or os.getenv('CONSOLE_DATA', str(ROOT / 'data')))
    store.init_admin()
    video = VideoQueue(store)
    fleet = fleet_manager or Fleet(store.directory)
    cluster = cluster or Cluster()
    plans = {}
    mig = mig_manager or MigManager()
    mig_plans = {}
    login_attempts = defaultdict(deque)
    active = defaultdict(int)
    counters = defaultdict(deque)
    gate = asyncio.Lock()

    async def collector():
        while True:
            try:
                state = await cluster.refresh()
                if state['sampled_at'] and not state['errors']:
                    payload = {'memory_used_mib': sum(g.get('memory_used_mib') or 0 for g in state['gpus']), 'gpu_utilization': next((g.get('utilization') for g in state['gpus']), None), 'temperature': next((g.get('temperature') for g in state['gpus']), None)}
                    store.execute('INSERT OR REPLACE INTO metrics VALUES(?,?)', (state['sampled_at'], json.dumps(payload)))
                    store.execute('DELETE FROM metrics WHERE ts<?', (time.time() - 86400,))
                    # Retain request metadata 30 days; never store prompt or response contents.
                    store.execute('DELETE FROM calls WHERE finished IS NOT NULL AND started<?', (time.time() - 30 * 86400,))
            except Exception:
                pass
            await asyncio.sleep(10)

    @asynccontextmanager
    async def lifespan(app):
        app.state.http = httpx.AsyncClient(transport=transport, trust_env=False, timeout=httpx.Timeout(180, connect=8), follow_redirects=False)
        task = asyncio.create_task(collector()) if poll else None
        async with video.worker():
            yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await app.state.http.aclose()

    app = FastAPI(title='GPU Harbor', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.cluster = store, cluster
    hosts = os.getenv('CONSOLE_ALLOWED_HOSTS', '127.0.0.1,localhost,[::1]').split(',')
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware('http')
    async def headers(request, call_next):
        if request.method in ['POST', 'PUT', 'PATCH', 'DELETE'] and request.url.path.startswith('/api/'):
            origin = request.headers.get('origin')
            if origin and urlsplit(origin).netloc != request.headers.get('host'):
                return JSONResponse({'detail': '请求来源不匹配'}, status_code=403)
            if request.headers.get('x-harbor-client') != 'console':
                return JSONResponse({'detail': '缺少管理请求标识'}, status_code=403)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        return response

    def admin(request: Request):
        raw = request.cookies.get('harbor_session', '')
        sessions = store.rows('SELECT * FROM sessions WHERE token=? AND expires>?', (digest(raw), time.time()))
        if not sessions:
            raise HTTPException(401, '请先登录管理后台')
        session = sessions[0]
        if session['auth_version'] != int(store.setting('auth_version')):
            raise HTTPException(401, '会话已失效，请重新登录')
        if request.method != 'GET' and not hmac.compare_digest(request.headers.get('x-csrf-token', ''), session['csrf']):
            raise HTTPException(403, '会话验证失败，请刷新页面')
        if store.setting('must_change_password') == '1' and request.url.path not in ['/api/session', '/api/password', '/api/logout']:
            raise HTTPException(403, '首次登录或升级后必须先修改管理员密码')
        return session

    register_fleet(app, store, admin, fleet)

    @app.get('/guide/{slug}', response_class=HTMLResponse)
    def local_guide(slug: str, request: Request):
        if slug not in GUIDES:
            raise HTTPException(404, '说明文档不存在')
        try:
            admin(request)
        except HTTPException as exc:
            if exc.status_code in (401, 403):
                return RedirectResponse('/?guide=' + slug, status_code=303)
            raise
        try:
            return HTMLResponse(document_page(slug))
        except FileNotFoundError:
            raise HTTPException(404, '说明文档不存在')


    @app.get('/healthz')
    def health():
        return {'status': 'ok', 'version': '0.4.7'}

    @app.post('/api/login')
    def login(body: Login, request: Request):
        ip = request.client.host
        now = time.time()
        attempts = login_attempts[ip]
        while attempts and attempts[0] < now - 300:
            attempts.popleft()
        if len(attempts) >= 8:
            raise HTTPException(429, '尝试次数过多，请 5 分钟后再试')
        attempts.append(now)
        session = store.login_session(body.username, body.password)
        if not session:
            raise HTTPException(401, '账号或密码不正确')
        attempts.clear()
        raw, csrf = session
        response = JSONResponse({'username': body.username, 'csrf': csrf, 'must_change_password': store.setting('must_change_password') == '1'})
        set_session_cookie(response, raw)
        store.audit('admin.login', {})
        return response

    def set_session_cookie(response: Response, token: str):
        response.set_cookie('harbor_session', token, httponly=True, samesite='strict',
                            secure=os.getenv('CONSOLE_SECURE_COOKIE') == '1', max_age=SESSION_IDLE_SECONDS)

    @app.get('/api/session')
    def session(request: Request, response: Response, s=Depends(admin)):
        # The UI calls this on opening the console. Background polling must not extend the session.
        now = time.time()
        updated = store.execute(
            "UPDATE sessions SET expires=MAX(expires, ?) WHERE token=? AND expires>? "
            "AND auth_version=CAST((SELECT value FROM settings WHERE name='auth_version') AS INTEGER)",
            (now + SESSION_IDLE_SECONDS, s['token'], now),
        )
        if not updated:
            raise HTTPException(401, '会话已失效，请重新登录')
        set_session_cookie(response, request.cookies['harbor_session'])
        return {'username': store.setting('admin_name'), 'csrf': s['csrf'], 'must_change_password': store.setting('must_change_password') == '1'}

    @app.post('/api/password')
    def change_password(body: PasswordChange, request: Request, s=Depends(admin)):
        now = time.time()
        attempts = login_attempts['password:' + request.client.host]
        while attempts and attempts[0] < now - 300:
            attempts.popleft()
        if len(attempts) >= 8:
            raise HTTPException(429, '尝试次数过多，请 5 分钟后再试')
        attempts.append(now)
        if body.new_password != body.confirm_password:
            raise HTTPException(400, '两次输入的新密码不一致')
        try:
            removed = store.change_password(body.new_password, body.current_password, s['token'])
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        attempts.clear()
        plans.clear()
        mig_plans.clear()
        response = JSONResponse({'ok': True, 'bootstrap_file_removed': removed})
        response.delete_cookie('harbor_session')
        return response

    @app.post('/api/logout')
    def logout(s=Depends(admin)):
        store.execute('DELETE FROM sessions WHERE token=?', (s['token'],))
        response = JSONResponse({'ok': True})
        response.delete_cookie('harbor_session')
        return response

    @app.get('/api/overview')
    def overview(s=Depends(admin)):
        history = store.rows('SELECT ts,payload FROM metrics WHERE ts>? ORDER BY ts', (time.time() - 3600,))
        return {'cluster': cluster.public_state(), **store.activity(), 'history': [{'ts': h['ts'], **json.loads(h['payload'])} for h in history], 'server_time': time.time()}

    @app.get('/api/gpu-management')
    async def gpu_management(s=Depends(admin)):
        status = await mig.status()
        cards = status['gpus'] or cluster.state.get('gpus', [])
        return {**status, 'gpus': [{**g, 'role': gpu_role(store, g['uuid'])} for g in cards]}

    @app.post('/api/gpu-roles')
    async def set_gpu_role(body: GpuRole, s=Depends(admin)):
        try:
            validate_uuid(body.gpu_uuid)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        if body.role not in ['nim', 'shared', 'unassigned']:
            raise HTTPException(400, 'GPU 用途无效')
        async with mig.lock:
            status = await mig.status()
            cards = status['gpus'] or cluster.state.get('gpus', [])
            if not any(g['uuid'] == body.gpu_uuid for g in cards):
                raise HTTPException(404, 'GPU 不存在')
            store.execute('INSERT INTO settings(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value',
                          ('gpu_role:' + body.gpu_uuid, body.role))
            mig_plans.clear()
            store.audit('gpu.role_changed', body.model_dump())
        return {'ok': True}

    @app.post('/api/mig/plans')
    async def make_mig_plan(body: MigPlan, s=Depends(admin)):
        async with mig.lock:
            try:
                ensure_shared(store, body.gpu_uuid, cluster)
                plan = await mig.call({'action': 'plan', **body.model_dump()})
            except ValueError as exc:
                raise HTTPException(409, str(exc))
            now = time.time()
            for key in list(mig_plans):
                if mig_plans[key]['expires'] < now:
                    del mig_plans[key]
            if len(mig_plans) >= 32:
                raise HTTPException(429, '待确认方案过多，请稍后重试')
            plan_id = secrets.token_urlsafe(24)
            mig_plans[plan_id] = {'plan': plan, 'session': s['token'], 'expires': now + 120}
            return {**plan, 'plan_id': plan_id, 'expires_in': 120}

    @app.post('/api/mig/plans/{plan_id}/execute')
    async def execute_mig_plan(plan_id: str, body: MigConfirmation, s=Depends(admin)):
        async with mig.lock:
            item = mig_plans.get(plan_id)
            if not item or item['session'] != s['token'] or item['expires'] < time.time():
                raise HTTPException(409, '预览已过期或不属于当前会话')
            if body.confirm_gpu_uuid != item['plan']['gpu_uuid']:
                raise HTTPException(400, '请输入完整目标 GPU UUID 确认')
            mig_plans.pop(plan_id)
            plan = item['plan']
            try:
                ensure_shared(store, plan['gpu_uuid'], cluster)
                result = await mig.call({'action': 'apply', **{k: plan[k] for k in ['gpu_uuid', 'mode', 'profiles', 'fingerprint']}})
            except ValueError as exc:
                store.audit('gpu.mig_failed', {'gpu_uuid': plan['gpu_uuid'], 'mode': plan['mode']})
                raise HTTPException(409, str(exc))
            finally:
                mig.cached = None
            store.audit('gpu.mig_applied' if result.get('ok') else 'gpu.mig_partial_failure',
                        {'gpu_uuid': plan['gpu_uuid'], 'mode': plan['mode'], 'profiles': plan['profiles'], 'steps': result.get('steps', [])})
            return result

    @app.post('/api/clients')
    def create_client(body: ClientInput, s=Depends(admin)):
        name = body.name.strip()
        if not name:
            raise HTTPException(400, '名称不能为空')
        if store.rows('SELECT id FROM clients WHERE name=?', (name,)):
            raise HTTPException(409, '此用户名称已存在')
        client_id = secrets.token_hex(8)
        store.execute('INSERT INTO clients(id,name,note,created) VALUES(?,?,?,?)', (client_id, name, body.note, time.time()))
        store.audit('client.created', {'client_id': client_id, 'name': name})
        return {'id': client_id}

    @app.post('/api/clients/{client_id}/disable')
    def disable_client(client_id: str, s=Depends(admin)):
        if not store.execute('UPDATE clients SET enabled=0 WHERE id=?', (client_id,)):
            raise HTTPException(404, '用户不存在')
        store.audit('client.disabled', {'client_id': client_id})
        return {'ok': True}

    @app.post('/api/keys')
    async def create_key(body: KeyInput, s=Depends(admin)):
        catalog = {**MODELS, **await fleet.catalog()}
        if any(m not in catalog and not (m == VIDEO_SCOPE and video.enabled) for m in body.models):
            raise HTTPException(400, '模型授权无效')
        if not store.rows('SELECT id FROM clients WHERE id=? AND enabled=1', (body.client_id,)):
            raise HTTPException(400, '用户不存在或已停用')
        key_id, raw = store.issue_key(body.client_id, body.name, sorted(set(body.models)), body.rpm, body.concurrency, body.days)
        return {'id': key_id, 'api_key': raw, 'message': '此密钥仅显示一次。关闭后无法再次查看。'}

    @app.patch('/api/keys/{key_id}')
    def rename_key(key_id: str, body: KeyAlias, s=Depends(admin)):
        name = body.name.strip()
        if not name:
            raise HTTPException(400, '密钥名称不能为空')
        if not store.execute('UPDATE api_keys SET name=? WHERE id=?', (name, key_id)):
            raise HTTPException(404, '密钥不存在')
        store.audit('key.renamed', {'key_id': key_id, 'name': name})
        return {'id': key_id, 'name': name}

    @app.post('/api/keys/{key_id}/revoke')
    def revoke_key(key_id: str, s=Depends(admin)):
        if not store.execute('UPDATE api_keys SET revoked=? WHERE id=? AND revoked IS NULL', (time.time(), key_id)):
            raise HTTPException(404, '密钥不存在或已撤销')
        store.audit('key.revoked', {'key_id': key_id})
        return {'ok': True}

    @app.get('/api/calls')
    def calls(s=Depends(admin)):
        return {'calls': store.rows('''SELECT r.*,c.name client_name,k.name key_name FROM calls r
            LEFT JOIN clients c ON c.id=r.client_id LEFT JOIN api_keys k ON k.id=r.key_id ORDER BY started DESC LIMIT 200'''),
                'audit': store.rows('SELECT * FROM audit ORDER BY ts DESC LIMIT 100')}

    @app.post('/api/plans')
    async def make_plan(body: PlanInput, s=Depends(admin)):
        try:
            plan = await cluster.plan(body.model_id, body.action, body.gpu_uuid)
        except ValueError as e:
            raise HTTPException(409, str(e))
        now = time.time()
        for key in list(plans):
            if plans[key]['expires'] < now:
                del plans[key]
        plan_id = secrets.token_urlsafe(24)
        plans[plan_id] = {'plan': plan, 'expires': now + 120, 'session': s['token']}
        return {**plan, 'plan_id': plan_id, 'expires_in': 120}

    @app.post('/api/plans/{plan_id}/execute')
    async def run_plan(plan_id: str, s=Depends(admin)):
        item = plans.pop(plan_id, None)
        if not item or item['expires'] < time.time() or item['session'] != s['token']:
            raise HTTPException(409, '操作预览已过期，请重新生成')
        try:
            state = await cluster.execute(item['plan'])
        except ValueError as e:
            raise HTTPException(409, str(e))
        except Exception:
            store.audit('model.operation_failed', {'model_id': item['plan']['model_id'], 'action': item['plan']['action']})
            raise HTTPException(503, '集群操作失败，请刷新并检查实际状态后重试')
        store.audit('model.' + item['plan']['action'], item['plan'])
        return {'ok': True, 'cluster': state}

    def api_key(request):
        header = request.headers.get('authorization', '')
        if not header.startswith('Bearer ') or len(header) > 256:
            raise HTTPException(401, 'API Key 无效')
        rows = store.rows('SELECT k.* FROM api_keys k JOIN clients c ON k.client_id=c.id WHERE k.hash=? AND k.revoked IS NULL AND k.expires>? AND c.enabled=1', (digest(header[7:]), time.time()))
        if not rows:
            raise HTTPException(401, 'API Key 无效或已过期')
        return rows[0]

    async def course_catalog():
        scopes = set(MODELS) | set(await fleet.catalog())
        if video.enabled:
            scopes.add(VIDEO_SCOPE)
        return scopes

    register_courses(app, store, admin, course_catalog)
    register_video(app, video, api_key, admin, store.course_scopes)

    @app.get('/v1/models')
    async def api_models(request: Request):
        key = api_key(request)
        catalog = {**MODELS, **await fleet.catalog()}
        scopes = store.course_scopes(key['id'], json.loads(key['models']))
        return {'object': 'list', 'data': [{'id': catalog[m]['served_name'], 'object': 'model', 'owned_by': catalog[m]['publisher']} for m in scopes if m in catalog]}

    async def proxy(request: Request, endpoint):
        key = api_key(request)
        chunks = []
        size = 0
        async for part in request.stream():
            size += len(part)
            if size > 1024 * 1024:
                raise HTTPException(413, '请求体不能超过 1MiB')
            chunks.append(part)
        try:
            body = json.loads(b''.join(chunks))
            if not isinstance(body, dict):
                raise ValueError()
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400, '请求必须为 JSON 对象')
        catalog = {**MODELS, **await fleet.catalog()}
        model_id = next((m for m, v in catalog.items() if body.get('model') in [m, v['served_name']]), None)
        if model_id not in store.course_scopes(key['id'], json.loads(key['models'])):
            raise HTTPException(403, '此 API Key 未获该模型授权')
        if not isinstance(body.get('stream', False), bool):
            raise HTTPException(400, 'stream 必须为布尔值')
        if body.get('n', 1) != 1:
            raise HTTPException(400, '本版每次请求仅支持生成一个结果（n=1）')
        for field in ['max_tokens', 'max_completion_tokens']:
            if field in body and (not isinstance(body[field], int) or isinstance(body[field], bool) or not 1 <= body[field] <= 4096):
                raise HTTPException(400, field + ' 须为 1～4096 的整数')
        if 'max_tokens' not in body and 'max_completion_tokens' not in body:
            body['max_tokens'] = 512
        body['model'] = catalog[model_id]['served_name']
        now = time.time()
        async with gate:
            q = counters[key['id']]
            while q and q[0] < now - 60:
                q.popleft()
            if len(q) >= key['rpm']:
                raise HTTPException(429, '请求频率超限', headers={'Retry-After': '60'})
            if active[key['id']] >= key['concurrency']:
                raise HTTPException(429, '并发请求数超限', headers={'Retry-After': '3'})
            if sum(active.values()) >= 32:
                raise HTTPException(429, '网关当前繁忙，请稍后重试', headers={'Retry-After': '3'})
            q.append(now)
            active[key['id']] += 1
        call_id = secrets.token_hex(12)
        started = time.monotonic()
        store.execute('INSERT INTO calls(id,key_id,client_id,model,started,stream) VALUES(?,?,?,?,?,?)', (call_id, key['id'], key['client_id'], model_id, now, int(body.get('stream', False))))
        finished = False

        def finish(status, usage=None, error=None):
            nonlocal finished
            if not finished:
                finished = True
                active[key['id']] = max(0, active[key['id']] - 1)
                store.finish_call(call_id, status, started, usage, error)

        model = catalog[model_id] if model_id.startswith('nim:') else cluster.model(model_id)
        if not model or model['state'] != 'ready':
            finish(503, error='model_not_ready')
            return JSONResponse({'error': {'message': '模型尚未就绪，请联系管理员启动服务', 'type': 'service_unavailable'}}, status_code=503)
        try:
            if model_id.startswith('nim:'):
                response = await fleet.proxy(model_id, body, endpoint)
            else:
                credential_path = Path(os.getenv('NIM_CREDENTIALS', '/home/horde/k8s-setup/nim-mig/api-keys.json'))
                credentials = json.loads(credential_path.read_text())
                upstream_key = next(m['api_key'] for m in credentials['models'] if m['service'] == MODELS[model_id]['deployment'])
                req = app.state.http.build_request('POST', model['_upstream'] + endpoint, json=body, headers={'Authorization': 'Bearer ' + upstream_key})
                response = await app.state.http.send(req, stream=True)
        except asyncio.CancelledError:
            finish(499, error='client_disconnected')
            raise
        except Exception:
            finish(502, error='upstream_unreachable')
            return JSONResponse({'error': {'message': '模型服务暂时不可达', 'type': 'upstream_error'}}, status_code=502)
        if response.status_code >= 400:
            await response.aclose()
            finish(response.status_code, error='upstream_rejected')
            return JSONResponse({'error': {'message': '模型服务拒绝了此请求，请检查参数或联系管理员', 'type': 'upstream_error'}}, status_code=response.status_code)
        if body.get('stream'):
            async def stream():
                usage, buffer = {}, b''
                try:
                    async for chunk in response.aiter_bytes():
                        buffer += chunk
                        while b'\n' in buffer:
                            line, buffer = buffer.split(b'\n', 1)
                            if line.startswith(b'data: '):
                                try:
                                    value = json.loads(line[6:])
                                    if value.get('usage'):
                                        usage = value['usage']
                                except (ValueError, AttributeError):
                                    pass
                        if len(buffer) > 1024 * 1024:
                            buffer = b''
                        yield chunk
                    finish(200, usage)
                except asyncio.CancelledError:
                    finish(499, usage, 'client_disconnected')
                    raise
                except Exception:
                    finish(502, usage, 'upstream_stream_error')
                    yield b'data: {"error":{"message":"Upstream stream interrupted"}}\n\n'
                finally:
                    await response.aclose()
                    finish(499, usage, 'stream_closed')
            return StreamingResponse(stream(), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no'})
        try:
            raw = await response.aread()
            value = json.loads(raw)
            finish(200, value.get('usage'))
            return JSONResponse(value)
        except Exception:
            finish(502, error='invalid_upstream_response')
            return JSONResponse({'error': {'message': '模型响应格式异常'}}, status_code=502)
        finally:
            await response.aclose()

    @app.post('/v1/chat/completions')
    async def chat(request: Request):
        return await proxy(request, '/v1/chat/completions')

    @app.post('/v1/completions')
    async def completion(request: Request):
        return await proxy(request, '/v1/completions')

    app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')

    @app.get('/')
    def index():
        return FileResponse(ROOT / 'static' / 'index.html')

    return app


app = create_app() if os.getenv('CONSOLE_TEST') != '1' else None
