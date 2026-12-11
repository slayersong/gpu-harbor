import json
import os
import sqlite3
import subprocess
import sys
import time

os.environ['CONSOLE_TEST'] = '1'
os.environ['CONSOLE_ALLOWED_HOSTS'] = 'testserver'

import pytest
from fastapi.testclient import TestClient
from gpuconsole.main import create_app
from gpuconsole.store import Store, password_hash, verify_password
from test_console import FakeCluster


def login(c, password='admin'):
    r = c.post('/api/login', json={'username': 'admin', 'password': password}, headers={'X-Harbor-Client': 'console'})
    assert r.status_code == 200
    return {'X-Harbor-Client': 'console', 'X-CSRF-Token': r.json()['csrf']}, r.json()


def change(c, headers, old='admin', new='A long unique password!'):
    return c.post('/api/password', headers=headers, json={'current_password': old, 'new_password': new, 'confirm_password': new})


def test_bootstrap_requires_change_and_backend_enforces_it(tmp_path):
    app = create_app(tmp_path, FakeCluster(), poll=False)
    with TestClient(app) as c:
        headers, body = login(c)
        assert body['must_change_password'] is True
        assert not (tmp_path / 'admin-credentials.json').exists()
        assert c.get('/api/overview').status_code == 403
        assert c.get('/api/calls').status_code == 403
        assert c.post('/api/clients', headers=headers, json={'name': 'blocked'}).status_code == 403
        assert c.get('/api/session').json()['must_change_password'] is True
        assert change(c, headers, old='wrong').status_code == 400
        assert app.state.store.setting('must_change_password') == '1'
        assert change(c, {}).status_code == 403
        assert change(c, {**headers, 'Origin': 'http://evil.example'}).status_code == 403
        assert change(c, headers).status_code == 200
        assert c.get('/api/session').status_code == 401
        assert c.post('/api/login', json={'username': 'admin', 'password': 'admin'}, headers={'X-Harbor-Client': 'console'}).status_code == 401
        _, body = login(c, 'A long unique password!')
        assert body['must_change_password'] is False
        assert c.get('/api/overview').status_code == 200
        assert app.state.store.setting('password_hash') != 'A long unique password!'


def test_change_revokes_all_sessions_preserves_keys_and_removes_old_file(tmp_path):
    app = create_app(tmp_path, FakeCluster(), poll=False)
    with TestClient(app) as c, TestClient(app) as other:
        headers, _ = login(c)
        login(other)
        store = app.state.store
        store.execute('INSERT INTO clients(id,name,note,created) VALUES(?,?,?,?)', ('client', 'client', '', time.time()))
        _, key = store.issue_key('client', 'key', ['qwen3-4b'], 30, 1, 1)
        (tmp_path / 'admin-credentials.json').write_text('obsolete plaintext')
        assert change(c, headers).json()['bootstrap_file_removed'] is True
        assert not (tmp_path / 'admin-credentials.json').exists()
        assert other.get('/api/session').status_code == 401
        assert c.get('/v1/models', headers={'Authorization': 'Bearer ' + key}).status_code == 200
        headers, _ = login(c, 'A long unique password!')
        assert change(c, headers, 'A long unique password!', 'A long unique password!').status_code == 400
        assert change(c, headers, 'A long unique password!', 'Another unique password!').status_code == 200


def test_legacy_migration_keeps_password_and_requires_one_change(tmp_path):
    with sqlite3.connect(tmp_path / 'console.sqlite3') as db:
        db.executescript('CREATE TABLE settings(name TEXT PRIMARY KEY,value TEXT NOT NULL); CREATE TABLE sessions(token TEXT PRIMARY KEY,expires REAL NOT NULL,csrf TEXT NOT NULL);')
        db.executemany('INSERT INTO settings VALUES(?,?)', [('admin_name', 'admin'), ('password_hash', password_hash('ExistingPassword!'))])
    app = create_app(tmp_path, FakeCluster(), poll=False)
    with TestClient(app) as c:
        headers, body = login(c, 'ExistingPassword!')
        assert body['must_change_password'] is True
        assert change(c, headers, 'ExistingPassword!').status_code == 200
    restarted = Store(tmp_path)
    restarted.init_admin()
    assert restarted.setting('must_change_password') == '0'
    assert verify_password('A long unique password!', restarted.setting('password_hash'))


def test_password_guessing_is_limited(tmp_path):
    app = create_app(tmp_path, FakeCluster(), poll=False)
    with TestClient(app) as c:
        headers, _ = login(c)
        for _ in range(8):
            assert change(c, headers, 'wrong').status_code == 400
        assert change(c, headers, 'wrong').status_code == 429


def test_reset_invalidates_stale_change_and_sessions(tmp_path):
    store = Store(tmp_path)
    store.init_admin()
    raw, _ = store.login_session('admin', 'admin')
    from gpuconsole.store import digest
    store.change_password('Reset password with spaces!')
    with pytest.raises(ValueError, match='会话已失效'):
        store.change_password('Attacker stale password!', 'admin', digest(raw))
    assert store.login_session('admin', 'admin') is None
    assert store.login_session('admin', 'Reset password with spaces!') is not None
    assert store.setting('must_change_password') == '0'


def test_cli_refuses_missing_database_noninteractive_and_password_arguments(tmp_path):
    def run(*args):
        return subprocess.run([sys.executable, '-m', 'gpuconsole.admin', *args], input='', text=True, capture_output=True)
    args = ['--data-dir', str(tmp_path), 'reset-admin-password']
    assert run(*args).returncode != 0
    assert not (tmp_path / 'console.sqlite3').exists()
    Store(tmp_path).init_admin()
    assert run(*args).returncode != 0
    assert run(*args, '--password', 'DoNotAcceptSecretsInArgs').returncode != 0


@pytest.mark.skipif(os.name != 'posix', reason='SSH terminal emulation requires POSIX')
def test_cli_real_terminal_reset_preserves_inflight_calls(tmp_path):
    import pty
    import select
    store = Store(tmp_path)
    store.init_admin()
    store.execute("INSERT INTO calls(id,model,started,stream) VALUES('ongoing','qwen3-4b',?,0)", (time.time(),))
    raw, _ = store.login_session('admin', 'admin')
    master, slave = pty.openpty()
    p = subprocess.Popen([sys.executable, '-m', 'gpuconsole.admin', '--data-dir', str(tmp_path), 'reset-admin-password'], stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)
    output = b''
    answers = [b'Recovered unique password!\n', b'Recovered unique password!\n']
    deadline = time.time() + 15
    try:
        while time.time() < deadline:
            if select.select([master], [], [], .2)[0]:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                output += chunk
                if chunk.endswith(('：'.encode(), b': ')) and answers:
                    os.write(master, answers.pop(0))
            if p.poll() is not None:
                break
        p.wait(timeout=3)
        assert p.returncode == 0, output.decode(errors='replace')
        assert b'Recovered unique password!' not in output
        assert store.login_session('admin', 'Recovered unique password!') is not None
        assert store.rows("SELECT finished FROM calls WHERE id='ongoing'")[0]['finished'] is None
        from gpuconsole.store import digest
        assert not store.rows('SELECT * FROM sessions WHERE token=?', (digest(raw),))
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        os.close(master)
