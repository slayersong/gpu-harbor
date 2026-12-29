import contextlib
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path

SESSION_IDLE_SECONDS = 7 * 24 * 3600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return salt + ':' + value


def verify_password(password, encoded):
    return hmac.compare_digest(password_hash(password, encoded.split(':')[0]), encoded)


def validate_new_password(password):
    if not 6 <= len(password) <= 128:
        raise ValueError('新密码长度须为 6～128 个字符')
    if password.strip() != password or password.casefold() == 'admin':
        raise ValueError('新密码不能是 admin，首尾不能有空白')


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        os.chmod(self.directory, 0o700)
        self.path = self.directory / 'console.sqlite3'
        with self.connect() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY,expires REAL NOT NULL,csrf TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS clients (id TEXT PRIMARY KEY,name TEXT NOT NULL UNIQUE,note TEXT NOT NULL,created REAL NOT NULL,enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS api_keys (id TEXT PRIMARY KEY,client_id TEXT NOT NULL REFERENCES clients(id),name TEXT NOT NULL,hash TEXT UNIQUE NOT NULL,prefix TEXT NOT NULL,models TEXT NOT NULL,rpm INTEGER NOT NULL,concurrency INTEGER NOT NULL,expires REAL NOT NULL,created REAL NOT NULL,revoked REAL);
                CREATE TABLE IF NOT EXISTS courses (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, scopes TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS classroom_keys (key_id TEXT PRIMARY KEY REFERENCES api_keys(id));
                CREATE TABLE IF NOT EXISTS course_keys (course_id TEXT REFERENCES courses(id), key_id TEXT REFERENCES classroom_keys(key_id), PRIMARY KEY(course_id,key_id));
                CREATE INDEX IF NOT EXISTS course_keys_by_key ON course_keys(key_id);
                CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY,key_id TEXT,client_id TEXT,model TEXT NOT NULL,started REAL NOT NULL,finished REAL,status INTEGER,latency_ms REAL,input_tokens INTEGER,output_tokens INTEGER,error TEXT,stream INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS calls_started ON calls(started);
                CREATE INDEX IF NOT EXISTS calls_key ON calls(key_id,started);
                CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT,ts REAL NOT NULL,action TEXT NOT NULL,detail TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS metrics (ts REAL PRIMARY KEY,payload TEXT NOT NULL);
            ''')
            if 'auth_version' not in {r['name'] for r in db.execute('PRAGMA table_info(sessions)')}:
                db.execute('ALTER TABLE sessions ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 0')
            # A restarted single-worker process cannot still own a previous in-flight request.
            db.execute("UPDATE calls SET finished=?,status=503,error='gateway_restarted' WHERE finished IS NULL", (time.time(),))
        os.chmod(self.path, 0o600)

    @contextlib.contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def rows(self, sql, params=()):
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, params)]

    def execute(self, sql, params=()):
        with self.connect() as db:
            return db.execute(sql, params).rowcount

    def audit(self, action, detail):
        self.execute('INSERT INTO audit(ts,action,detail) VALUES(?,?,?)', (time.time(), action, json.dumps(detail, ensure_ascii=False)))

    def course_scopes(self, key_id, models):
        rows = self.rows('''SELECT c.scopes FROM classroom_keys k
            LEFT JOIN course_keys m ON m.key_id=k.key_id
            LEFT JOIN courses c ON c.id=m.course_id AND c.enabled=1 WHERE k.key_id=?''', (key_id,))
        if not rows:
            return models
        enabled = {scope for row in rows if row['scopes'] for scope in json.loads(row['scopes'])}
        return [scope for scope in models if scope in enabled]

    def setting(self, name):
        rows = self.rows('SELECT value FROM settings WHERE name=?', (name,))
        return rows[0]['value'] if rows else None

    def init_admin(self):
        with self.connect() as db:
            # Preserve existing passwords. Existing installations must change theirs once
            # after upgrading because a plaintext bootstrap copy may still exist.
            db.execute('INSERT OR IGNORE INTO settings VALUES(?,?)', ('password_hash', password_hash('admin')))
            db.execute('INSERT OR IGNORE INTO settings VALUES(?,?)', ('admin_name', 'admin'))
            db.execute('INSERT OR IGNORE INTO settings VALUES(?,?)', ('must_change_password', '1'))
            db.execute('INSERT OR IGNORE INTO settings VALUES(?,?)', ('auth_version', '0'))

    def login_session(self, username, password):
        raw, csrf = secrets.token_urlsafe(36), secrets.token_urlsafe(24)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            settings = dict(db.execute('SELECT name,value FROM settings').fetchall())
            if username != settings['admin_name'] or not verify_password(password, settings['password_hash']):
                return None
            db.execute('DELETE FROM sessions WHERE expires<?', (time.time(),))
            db.execute('INSERT INTO sessions(token,expires,csrf,auth_version) VALUES(?,?,?,?)',
                       (digest(raw), time.time() + SESSION_IDLE_SECONDS, csrf, int(settings['auth_version'])))
        return raw, csrf

    def change_password(self, new_password, current_password=None, session_token=None):
        validate_new_password(new_password)
        encoded = password_hash(new_password)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            settings = dict(db.execute('SELECT name,value FROM settings').fetchall())
            if session_token is not None:
                session = db.execute('SELECT auth_version,expires FROM sessions WHERE token=?', (session_token,)).fetchone()
                if not session or session['expires'] <= time.time() or session['auth_version'] != int(settings['auth_version']):
                    raise ValueError('会话已失效，请重新登录')
            if current_password is not None and not verify_password(current_password, settings['password_hash']):
                raise ValueError('当前密码不正确')
            if verify_password(new_password, settings['password_hash']):
                raise ValueError('新密码不能与当前密码相同')
            db.execute('UPDATE settings SET value=? WHERE name=?', (encoded, 'password_hash'))
            db.execute('UPDATE settings SET value=? WHERE name=?', ('0', 'must_change_password'))
            db.execute('UPDATE settings SET value=? WHERE name=?', (str(int(settings['auth_version']) + 1), 'auth_version'))
            db.execute('DELETE FROM sessions')
            db.execute('INSERT INTO audit(ts,action,detail) VALUES(?,?,?)',
                       (time.time(), 'admin.password_changed' if current_password is not None else 'admin.password_reset', '{}'))
        # No new plaintext copy is ever written. Failure here must not undo the change.
        try:
            (self.directory / 'admin-credentials.json').unlink(missing_ok=True)
        except OSError:
            return False
        return True

    def issue_key(self, client_id, name, models, rpm, concurrency, days):
        raw = 'gh_' + secrets.token_urlsafe(36)
        key_id = secrets.token_hex(8)
        self.execute('INSERT INTO api_keys(id,client_id,name,hash,prefix,models,rpm,concurrency,expires,created) VALUES(?,?,?,?,?,?,?,?,?,?)',
                     (key_id, client_id, name, digest(raw), raw[:11] + '…', json.dumps(models), rpm, concurrency, time.time() + days * 86400, time.time()))
        self.audit('key.created', {'key_id': key_id, 'client_id': client_id, 'models': models})
        return key_id, raw

    def finish_call(self, call_id, status, started, usage=None, error=None):
        usage = usage or {}
        self.execute('UPDATE calls SET finished=?,status=?,latency_ms=?,input_tokens=?,output_tokens=?,error=? WHERE id=?',
                     (time.time(), status, round((time.monotonic() - started) * 1000), usage.get('prompt_tokens'), usage.get('completion_tokens'), error, call_id))

    def activity(self):
        now = time.time()
        clients = self.rows('''SELECT c.*, (SELECT MAX(started) FROM calls r WHERE r.client_id=c.id) last_seen,
            (SELECT COUNT(*) FROM calls r WHERE r.client_id=c.id AND r.finished IS NULL) inflight,
            (SELECT COUNT(*) FROM calls r WHERE r.client_id=c.id AND r.started>?) calls_today
            FROM clients c ORDER BY created DESC''', (now - 86400,))
        for c in clients:
            c['active'] = bool(c['last_seen'] and c['last_seen'] >= now - 300)
        keys = self.rows('''SELECT k.id,k.client_id,k.name,k.prefix,k.models,k.rpm,k.concurrency,k.expires,k.created,k.revoked,
            c.name client_name,(SELECT MAX(started) FROM calls r WHERE r.key_id=k.id) last_used
            FROM api_keys k JOIN clients c ON c.id=k.client_id ORDER BY k.created DESC''')
        for k in keys:
            k['models'] = json.loads(k['models'])
        stats = self.rows('''SELECT COUNT(*) total, SUM(CASE WHEN status>=400 THEN 1 ELSE 0 END) failed,
            AVG(CASE WHEN finished IS NOT NULL THEN latency_ms END) latency_ms,
            SUM(input_tokens) input_tokens,SUM(output_tokens) output_tokens
            FROM calls WHERE started>?''', (now - 86400,))[0]
        stats.update(active_clients=sum(c['active'] for c in clients), inflight=sum(c['inflight'] for c in clients), clients=len(clients))
        return {'clients': clients, 'keys': keys, 'stats': stats}
