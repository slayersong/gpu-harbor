import contextlib
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return salt + ':' + value


def verify_password(password, encoded):
    return hmac.compare_digest(password_hash(password, encoded.split(':')[0]), encoded)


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
                CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY,key_id TEXT,client_id TEXT,model TEXT NOT NULL,started REAL NOT NULL,finished REAL,status INTEGER,latency_ms REAL,input_tokens INTEGER,output_tokens INTEGER,error TEXT,stream INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS calls_started ON calls(started);
                CREATE INDEX IF NOT EXISTS calls_key ON calls(key_id,started);
                CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT,ts REAL NOT NULL,action TEXT NOT NULL,detail TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS metrics (ts REAL PRIMARY KEY,payload TEXT NOT NULL);
            ''')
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

    def setting(self, name):
        rows = self.rows('SELECT value FROM settings WHERE name=?', (name,))
        return rows[0]['value'] if rows else None

    def init_admin(self):
        if self.setting('password_hash'):
            return
        password = 'Gh1!' + secrets.token_urlsafe(22)
        with self.connect() as db:
            db.execute('INSERT INTO settings VALUES(?,?)', ('password_hash', password_hash(password)))
            db.execute('INSERT INTO settings VALUES(?,?)', ('admin_name', 'admin'))
        p = self.directory / 'admin-credentials.json'
        p.write_text(json.dumps({'username': 'admin', 'password': password}, indent=2))
        os.chmod(p, 0o600)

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
