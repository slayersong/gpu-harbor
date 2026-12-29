import json
import secrets
import sqlite3

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field


class CourseInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    key_ids: list[str] = Field(min_length=1, max_length=300)
    scopes: list[str] = Field(min_length=1, max_length=32)


class CourseStatus(BaseModel):
    enabled: bool


def register_courses(app, store, admin, catalog):
    @app.get('/api/courses')
    def list_courses(_session=Depends(admin)):
        courses = store.rows('''SELECT c.*, COALESCE((SELECT json_group_array(k.key_id)
            FROM course_keys k WHERE k.course_id=c.id), '[]') key_ids FROM courses c ORDER BY c.name''')
        for course in courses:
            course['scopes'] = json.loads(course['scopes'])
            course['key_ids'] = json.loads(course['key_ids'])
        return {'courses': courses, 'managed_key_ids': [r['key_id'] for r in store.rows('SELECT key_id FROM classroom_keys')]}

    async def save_course(body, course_id=None):
        name = body.name.strip()
        key_ids = set(body.key_ids)
        scopes = set(body.scopes)
        if not name or scopes - await catalog():
            raise HTTPException(400, '请填写课程名称并选择有效的服务')
        try:
            with store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                known = {row['id'] for row in db.execute('SELECT id FROM api_keys')}
                if key_ids - known:
                    raise HTTPException(400, '存在未知密钥，请刷新后重试')
                encoded = json.dumps(sorted(scopes))
                if course_id is None:
                    course_id = secrets.token_hex(8)
                    db.execute('INSERT INTO courses(id,name,scopes) VALUES(?,?,?)', (course_id, name, encoded))
                elif not db.execute('UPDATE courses SET name=?,scopes=? WHERE id=?', (name, encoded, course_id)).rowcount:
                    raise HTTPException(404, '课程不存在')
                db.execute('DELETE FROM course_keys WHERE course_id=?', (course_id,))
                db.executemany('INSERT OR IGNORE INTO classroom_keys(key_id) VALUES(?)', [(key_id,) for key_id in key_ids])
                db.executemany('INSERT INTO course_keys(course_id,key_id) VALUES(?,?)', [(course_id, key_id) for key_id in key_ids])
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, '课程名称已存在') from exc
        store.audit('course.saved', {'course_id': course_id, 'name': name})
        return {'id': course_id}

    @app.post('/api/courses')
    async def create_course(body: CourseInput, _session=Depends(admin)):
        return await save_course(body)

    @app.put('/api/courses/{course_id}')
    async def update_course(course_id: str, body: CourseInput, _session=Depends(admin)):
        return await save_course(body, course_id)

    @app.post('/api/courses/{course_id}/status')
    def set_status(course_id: str, body: CourseStatus, _session=Depends(admin)):
        if not store.execute('UPDATE courses SET enabled=? WHERE id=?', (body.enabled, course_id)):
            raise HTTPException(404, '课程不存在')
        store.audit('course.enabled' if body.enabled else 'course.disabled', {'course_id': course_id})
        return {'ok': True}
