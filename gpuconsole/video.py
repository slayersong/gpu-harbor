"""Durable video queue with one active job per ComfyUI worker."""

import asyncio
import contextlib
import copy
import hashlib
import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError

log = logging.getLogger(__name__)
SCOPE = 'video:h3'
ACTIVE = ('dispatching', 'running')
LIVE_LIMIT = 100
POLL_SECONDS = 2
PRIMARY_WORKER = 'gpu0'
MAX_SECONDS = 30


@dataclass(frozen=True)
class ComfyWorker:
    port: int
    output_root: Path


class VideoRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    seconds: int = Field(strict=True, ge=2, le=MAX_SECONDS)


class VideoQueue:
    def __init__(self, store):
        self.store = store
        self.config_path = store.directory / 'video-h3.json'
        self.config = None
        self.progress = {}
        self.workers = {}
        if self.config_path.is_file():
            self.config = json.loads(self.config_path.read_text(encoding='utf-8'))
            self.workers[PRIMARY_WORKER] = ComfyWorker(8188, Path(self.config['output_dir']).resolve(strict=True))
            for worker_id, settings in self.config.get('additional_workers', {}).items():
                port = int(settings['port'])
                if worker_id in self.workers or not 1 <= port <= 65535 or any(w.port == port for w in self.workers.values()):
                    raise ValueError(f'Invalid or duplicate ComfyUI worker: {worker_id}')
                self.workers[worker_id] = ComfyWorker(port, Path(settings['output_dir']).resolve(strict=True))
            graph = self.config['workflow']
            for binding in ('prompt', 'frames', 'prefix'):
                node, field = self.config['bindings'][binding]
                if field not in graph[node]['inputs']:
                    raise ValueError(f'Invalid video template binding: {binding}')
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS video_jobs (
                    id TEXT PRIMARY KEY, client_id TEXT NOT NULL, key_id TEXT NOT NULL,
                    idem TEXT, prompt TEXT NOT NULL, request_hash TEXT NOT NULL,
                    seconds INTEGER NOT NULL, status TEXT NOT NULL, created REAL NOT NULL,
                    started REAL, seen REAL, finished REAL, output_file TEXT, error TEXT,
                    UNIQUE(client_id, idem)
                );
                CREATE INDEX IF NOT EXISTS video_jobs_queue ON video_jobs(status, created, id);
                CREATE INDEX IF NOT EXISTS video_jobs_key ON video_jobs(key_id, created);
            """)
            db.execute('BEGIN IMMEDIATE')
            columns = {row['name'] for row in db.execute('PRAGMA table_info(video_jobs)')}
            if 'worker_id' not in columns:
                db.execute("ALTER TABLE video_jobs ADD COLUMN worker_id TEXT DEFAULT 'gpu0'")
            db.execute('DROP INDEX IF EXISTS video_single_active')
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS video_one_active_per_worker ON video_jobs(worker_id)
                          WHERE status IN ('dispatching','running')""")

    @property
    def enabled(self):
        return self.config is not None

    def public(self, row):
        job = {k: row[k] for k in ('id','status','seconds','created','started','finished','error')}
        if row['status'] != 'queued':
            job['worker_id'] = row.get('worker_id')
        if row['status'] == 'queued':
            job['queue_position'] = self.store.rows(
                """SELECT COUNT(*) + 1 position FROM video_jobs WHERE status='queued'
                   AND (created < ? OR (created = ? AND id < ?))""",
                (row['created'],row['created'],row['id']))[0]['position']
        if row['status'] == 'running':
            job['progress'] = self.progress.get(row['id'])
        if row['status'] == 'succeeded':
            job['download_url'] = f"/v1/video/jobs/{row['id']}/download"
        return job

    def submit(self, key, body, idem):
        if not self.enabled:
            raise HTTPException(503, 'Video worker is not configured')
        prompt = body.prompt.strip()
        if not prompt:
            raise HTTPException(422, 'Prompt cannot be blank')
        if idem is not None and not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}',idem):
            raise HTTPException(400, 'Invalid Idempotency-Key')
        fingerprint = hashlib.sha256(json.dumps([prompt,body.seconds],ensure_ascii=False).encode()).hexdigest()
        now = time.time()
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT * FROM video_jobs WHERE client_id=? AND idem=?',(key['client_id'],idem)).fetchone() if idem else None
            if old:
                if old['request_hash'] != fingerprint:
                    raise HTTPException(409, 'Idempotency-Key already used for a different request')
                row = dict(old)
            else:
                recent = db.execute('SELECT COUNT(*) FROM video_jobs WHERE key_id=? AND created>?',(key['id'],now-60)).fetchone()[0]
                pending = db.execute("SELECT COUNT(*) FROM video_jobs WHERE key_id=? AND finished IS NULL",(key['id'],)).fetchone()[0]
                total = db.execute('SELECT COUNT(*) FROM video_jobs WHERE finished IS NULL').fetchone()[0]
                if recent >= key['rpm'] or pending >= key['concurrency'] or total >= LIVE_LIMIT:
                    raise HTTPException(429, 'Video queue or key quota is full')
                job_id = str(uuid.uuid4())
                db.execute("""INSERT INTO video_jobs(id,client_id,key_id,idem,prompt,request_hash,seconds,status,created)
                              VALUES(?,?,?,?,?,?,?,'queued',?)""",
                           (job_id,key['client_id'],key['id'],idem,prompt,fingerprint,body.seconds,now))
                row = dict(db.execute('SELECT * FROM video_jobs WHERE id=?',(job_id,)).fetchone())
        return self.public(row)

    def owned(self, job_id, client_id):
        rows = self.store.rows('SELECT * FROM video_jobs WHERE id=? AND client_id=?',(job_id,client_id))
        if not rows:
            raise HTTPException(404, 'Video job not found')
        return rows[0]

    def claim(self, worker_id=PRIMARY_WORKER):
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM video_jobs WHERE status IN ('dispatching','running') AND worker_id=?",
                          (worker_id,)).fetchone():
                return None
            row = db.execute("""SELECT * FROM video_jobs WHERE status='queued'
                                ORDER BY created,id LIMIT 1""").fetchone()
            if not row:
                return None
            now = time.time()
            db.execute("UPDATE video_jobs SET status='dispatching',started=?,seen=?,worker_id=? WHERE id=?",
                       (now,now,worker_id,row['id']))
            return {**dict(row),'status':'dispatching','started':now,'seen':now,'worker_id':worker_id}

    def build(self, row):
        graph = copy.deepcopy(self.config['workflow'])
        fps = 24
        requested = row['seconds'] * fps
        values = {'prompt': row['prompt'], 'frames': requested + (5-requested) % 17,
                  'prefix': 'harbor_videos/' + row['id']}
        for name, value in values.items():
            node, field = self.config['bindings'][name]
            graph[node]['inputs'][field] = value
        if seed := self.config['bindings'].get('seed'):
            graph[seed[0]]['inputs'][seed[1]] = uuid.UUID(row['id']).int % 2**63
        return {'prompt':graph,'prompt_id':row['id'],'client_id':'harbor-video',
                'partial_execution_targets':[self.config['output_node']]}

    async def read(self, http, path):
        response = await http.get(path)
        response.raise_for_status()
        return response.json()

    async def dispatch(self, http, row):
        response = await http.post('/prompt',json=self.build(row))
        if response.status_code == 400:
            self.finish(row['id'],error='ComfyUI rejected the H3 workflow. Check the ComfyUI log.')
            return
        response.raise_for_status()
        if response.json().get('prompt_id') != row['id']:
            log.error('ComfyUI returned an unexpected prompt ID for a video job')
            return
        self.store.execute("UPDATE video_jobs SET status='running',seen=? WHERE id=?",(time.time(),row['id']))

    def resolve_output(self, relative, worker_id=PRIMARY_WORKER):
        worker = self.workers.get(worker_id)
        if worker is None:
            raise FileNotFoundError('Video worker output directory unavailable')
        path = (worker.output_root / relative).resolve()
        if not path.is_relative_to(worker.output_root) or not path.is_file():
            raise FileNotFoundError('Video output missing')
        return path

    def output_for(self, row, history):
        node = history.get('outputs',{}).get(self.config['output_node'],{})
        matches = []
        for values in node.values():
            if not isinstance(values,list):
                continue
            for part in values:
                if not isinstance(part,dict) or part.get('type')!='output' or part.get('subfolder')!='harbor_videos':
                    continue
                filename = part.get('filename','')
                if re.fullmatch(re.escape(row['id'])+r'_[0-9]+(?:-audio)?\.mp4',filename):
                    matches.append(filename)
        for name in sorted(matches,key=lambda x:not x.endswith('-audio.mp4')):
            relative = 'harbor_videos/' + name
            try:
                self.resolve_output(relative, row['worker_id'])
                return relative
            except FileNotFoundError:
                continue
        return None

    def finish(self, job_id, output=None, error=None):
        self.store.execute("""UPDATE video_jobs SET status=?,finished=?,output_file=?,error=?,prompt=''
                            WHERE id=? AND finished IS NULL""",
                           ('succeeded' if output else 'failed',time.time(),output,error,job_id))
        self.progress.pop(job_id,None)

    async def tick(self, http, worker_id=PRIMARY_WORKER):
        active = self.store.rows("SELECT * FROM video_jobs WHERE status IN ('dispatching','running') AND worker_id=?",
                                 (worker_id,))
        if active:
            row = active[0]
            history = (await self.read(http,'/history/'+row['id'])).get(row['id'])
            if history:
                output = self.output_for(row,history) if history.get('status',{}).get('status_str')=='success' else None
                self.finish(row['id'],output=output,error=None if output else 'ComfyUI did not produce a downloadable video. Check its log.')
                return
            queue = await self.read(http,'/queue')
            seen = any(len(item)>1 and item[1]==row['id']
                       for item in queue['queue_running']+queue['queue_pending'])
            if seen:
                self.store.execute("UPDATE video_jobs SET status='running',seen=? WHERE id=?",(time.time(),row['id']))
            elif time.time() - row['seen'] > 90:
                self.finish(row['id'],error='ComfyUI lost the job. Submit a new job after checking the worker.')
            return
        if not self.store.rows("SELECT 1 FROM video_jobs WHERE status='queued' LIMIT 1"):
            return
        queue = await self.read(http,'/queue')
        if not queue['queue_running'] and not queue['queue_pending']:
            if row := self.claim(worker_id):
                await self.dispatch(http,row)

    async def listen_progress(self, worker_id, worker):
        try:
            from websockets.asyncio.client import connect
        except ImportError:
            return
        while True:
            try:
                async with connect(f'ws://127.0.0.1:{worker.port}/ws?clientId=harbor-video',open_timeout=5,max_size=1024*1024,proxy=None) as ws:
                    async for message in ws:
                        if not isinstance(message,str):
                            continue
                        event = json.loads(message)
                        data = event.get('data',{})
                        job_id = data.get('prompt_id')
                        if not job_id or not self.store.rows("SELECT 1 FROM video_jobs WHERE id=? AND worker_id=? AND finished IS NULL",
                                                             (job_id,worker_id)):
                            continue
                        if event.get('type')=='progress' and data.get('max',0)>0:
                            self.progress[job_id] = {'node':str(data.get('node') or ''),'step':data['value'],'steps':data['max']}
                        elif event.get('type')=='executing':
                            self.progress[job_id] = {'node':str(data.get('node') or '')}
            except (OSError,ValueError,TimeoutError):
                await asyncio.sleep(3)
            except Exception as exc:
                log.debug('ComfyUI progress connection: %s',type(exc).__name__)
                await asyncio.sleep(3)

    async def run(self, worker_id, worker):
        async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{worker.port}',timeout=8,trust_env=False) as http:
            while True:
                try:
                    await self.tick(http, worker_id)
                except Exception as exc:
                    log.warning('ComfyUI worker %s will retry polling: %s',worker_id,type(exc).__name__)
                await asyncio.sleep(POLL_SECONDS)

    @contextlib.asynccontextmanager
    async def worker(self):
        tasks = []
        for worker_id, worker in self.workers.items():
            tasks.append(asyncio.create_task(self.run(worker_id, worker)))
            tasks.append(asyncio.create_task(self.listen_progress(worker_id, worker)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)


def register_video(app, queue, api_key, admin, course_scopes):
    def video_key(request):
        key = api_key(request)
        if SCOPE not in json.loads(key['models']):
            raise HTTPException(403, 'Key lacks H3 video permission')
        return key

    @app.post('/v1/video/jobs',status_code=202)
    async def create_video(request: Request):
        key = video_key(request)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 65536:
                raise HTTPException(413, 'Video request exceeds 64 KiB')
            body.extend(chunk)
        try:
            parsed = VideoRequest.model_validate_json(body)
        except ValidationError as exc:
            raise HTTPException(422, f'Provide a prompt and a duration of 2 to {MAX_SECONDS} seconds') from exc
        if SCOPE not in course_scopes(key['id'], json.loads(key['models'])):
            raise HTTPException(403, '当前课程未开放 H3 视频生成')
        return queue.submit(key,parsed,request.headers.get('Idempotency-Key'))

    @app.get('/v1/video/jobs/{job_id}')
    async def video_status(job_id: uuid.UUID, request: Request):
        return queue.public(queue.owned(str(job_id),video_key(request)['client_id']))

    @app.get('/v1/video/jobs/{job_id}/download')
    async def video_download(job_id: uuid.UUID, request: Request):
        row = queue.owned(str(job_id),video_key(request)['client_id'])
        if row['status']!='succeeded':
            raise HTTPException(409,'Video is not ready')
        if not queue.enabled:
            raise HTTPException(503,'Video worker is not configured')
        try:
            path = queue.resolve_output(row['output_file'], row['worker_id'])
        except FileNotFoundError as exc:
            raise HTTPException(404,'Video file missing') from exc
        return FileResponse(path,media_type='video/mp4',filename=str(job_id)+'.mp4',headers={'Cache-Control':'private, no-store'})

    @app.get('/api/video/jobs')
    def list_video_jobs(_session=Depends(admin)):
        rows = queue.store.rows("""SELECT v.*,c.name client_name FROM video_jobs v
                                 JOIN clients c ON v.client_id=c.id ORDER BY v.created DESC LIMIT 50""")
        return {'enabled':queue.enabled,'jobs':[{**queue.public(row),'client_name':row['client_name']} for row in rows]}
