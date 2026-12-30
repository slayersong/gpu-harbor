import asyncio
import json

import httpx
from fastapi.testclient import TestClient
from gpuconsole.main import create_app
from gpuconsole.store import Store
from gpuconsole.video import SCOPE, VideoQueue, VideoRequest
from test_console import FakeCluster


def test_course_stops_new_video_but_preserves_existing_jobs(tmp_path, monkeypatch):
    _, store, clients = prepare(tmp_path)

    async def no_worker(self, worker_id, worker):
        return

    monkeypatch.setattr(VideoQueue, 'run', no_worker)
    monkeypatch.setattr(VideoQueue, 'listen_progress', no_worker)
    student, raw = clients[0]
    with store.connect() as db:
        db.execute('INSERT INTO courses(id,name,scopes,enabled) VALUES(?,?,?,1)', ('test', 'Class 1', json.dumps([SCOPE])))
        db.execute('INSERT INTO classroom_keys(key_id) VALUES(?)', (student['id'],))
        db.execute('INSERT INTO course_keys(course_id,key_id) VALUES(?,?)', ('test', student['id']))
    with TestClient(create_app(tmp_path, FakeCluster(), poll=False)) as client:
        headers = {'Authorization': 'Bearer '+raw}
        video = {'prompt': 'A red ball', 'seconds': 2}
        response = client.post('/v1/video/jobs', headers=headers, json=video)
        assert response.status_code == 202, response.text
        store.execute('UPDATE courses SET enabled=0 WHERE id=?', ('test',))
        assert client.post('/v1/video/jobs', headers=headers, json=video).status_code == 403
        assert client.get('/v1/video/jobs/'+response.json()['id'], headers=headers).status_code == 200
        store.execute('UPDATE courses SET enabled=1 WHERE id=?', ('test',))
        assert client.post('/v1/video/jobs', headers=headers, json=video).status_code == 202


def prepare(tmp_path):
    output = tmp_path / 'output'
    output.mkdir()
    inputs = {'text':'','frames':5,'prefix':''}
    config = {'workflow':{'1':{'inputs':inputs}},'output_dir':str(output),'output_node':'364',
              'bindings':{'prompt':['1','text'],'frames':['1','frames'],'prefix':['1','prefix']}}
    (tmp_path/'video-h3.json').write_text(json.dumps(config))
    store = Store(tmp_path)
    clients = []
    for client in ('kino-a','kino-b'):
        store.execute('INSERT INTO clients(id,name,note,created) VALUES(?,?,?,0)',(client,client,''))
        id,raw = store.issue_key(client,'video',[SCOPE],20,2,1)
        clients.append(({'id':id,'client_id':client,'rpm':20,'concurrency':2},raw))
    return output,store,clients


def test_queue_dispatches_one_at_a_time_and_keeps_uuid(tmp_path):
    _,store,clients = prepare(tmp_path)
    queue = VideoQueue(store)
    a = queue.submit(clients[0][0],VideoRequest(prompt='first',seconds=10),'first')
    again = queue.submit(clients[0][0],VideoRequest(prompt='first',seconds=10),'first')
    b = queue.submit(clients[1][0],VideoRequest(prompt='second',seconds=15),None)
    assert a['id']==again['id']
    assert b['queue_position']==2
    running = []
    def comfy(req):
        if req.url.path=='/queue':
            return httpx.Response(200,json={'queue_running':running,'queue_pending':[]})
        if req.url.path=='/prompt':
            job=json.loads(req.content)
            assert job['prompt_id']==a['id']
            assert job['prompt']['1']['inputs']['frames']==243
            running.append([0,job['prompt_id']])
            return httpx.Response(200,json={'prompt_id':job['prompt_id']})
        return httpx.Response(200,json={})
    async def run():
        async with httpx.AsyncClient(base_url='http://test',transport=httpx.MockTransport(comfy)) as client:
            await queue.tick(client)
            await queue.tick(client)
    asyncio.run(run())
    assert queue.owned(a['id'],'kino-a')['status']=='running'
    assert queue.owned(b['id'],'kino-b')['status']=='queued'
    assert queue.claim() is None
    queue.finish(a['id'],error='sample failure')
    assert queue.claim()['id']==b['id']


def test_two_workers_resume_tasks_and_use_separate_output_directories(tmp_path):
    _, store, clients = prepare(tmp_path)
    primary, secondary = clients
    queue = VideoQueue(store)
    first = queue.submit(primary[0], VideoRequest(prompt='first', seconds=20), None)
    assert queue.claim()['id'] == first['id']

    second_output = tmp_path / 'second-output'
    second_output.mkdir()
    settings = tmp_path / 'video-h3.json'
    config = json.loads(settings.read_text())
    config['additional_workers'] = {'gpu1': {'port': 8189, 'output_dir': str(second_output)}}
    settings.write_text(json.dumps(config))
    queue = VideoQueue(store)

    second = queue.submit(secondary[0], VideoRequest(prompt='second', seconds=20), None)
    third = queue.submit(secondary[0], VideoRequest(prompt='third', seconds=20), None)
    assert queue.claim() is None
    assert queue.claim('gpu1')['id'] == second['id']
    assert queue.claim('gpu1') is None
    second_row = queue.owned(second['id'], secondary[0]['client_id'])
    assert queue.build(second_row)['prompt']['1']['inputs']['frames'] == 481

    output_dir = second_output / 'harbor_videos'
    output_dir.mkdir()
    filename = second['id'] + '_00001.mp4'
    (output_dir / filename).write_bytes(b'example')

    def comfy(request):
        assert request.url.path == '/history/' + second['id']
        return httpx.Response(200, json={second['id']: {
            'status': {'status_str': 'success'},
            'outputs': {'364': {'videos': [{'filename': filename, 'subfolder': 'harbor_videos', 'type': 'output'}]}},
        }})

    async def poll_after_restart():
        restored = VideoQueue(store)
        async with httpx.AsyncClient(base_url='http://test', transport=httpx.MockTransport(comfy)) as client:
            await restored.tick(client, 'gpu1')

    asyncio.run(poll_after_restart())
    completed = queue.owned(second['id'], secondary[0]['client_id'])
    assert completed['status'] == 'succeeded'
    assert completed['worker_id'] == 'gpu1'
    assert queue.resolve_output(completed['output_file'], completed['worker_id']) == output_dir / filename
    assert queue.claim() is None
    assert queue.claim('gpu1')['id'] == third['id']


def test_video_status_and_download_require_job_owner(tmp_path,monkeypatch):
    output,_,clients = prepare(tmp_path)
    async def no_worker(self, worker_id, worker):
        return
    monkeypatch.setattr(VideoQueue,'run',no_worker)
    monkeypatch.setattr(VideoQueue,'listen_progress',no_worker)
    app=create_app(tmp_path,FakeCluster(),poll=False)
    with TestClient(app) as client:
        headers=[{'Authorization':'Bearer '+raw} for _,raw in clients]
        response=client.post('/v1/video/jobs',json={'prompt':'video','seconds':2},headers=headers[0])
        assert response.status_code==202,response.text
        location='/v1/video/jobs/'+response.json()['id']
        assert client.get(location,headers=headers[1]).status_code==404
        assert client.get(location+'/download',headers=headers[0]).status_code==409
        f=output/'result.mp4'
        f.write_bytes(b'examples')
        with app.state.store.connect() as db:
            db.execute("UPDATE video_jobs SET status='succeeded',finished=1,output_file='result.mp4' WHERE id=?",(response.json()['id'],))
        assert client.get(location+'/download',headers=headers[1]).status_code==404
        assert client.get(location+'/download',headers=headers[0]).content==b'examples'
