"""Local, interactive administrator recovery; never accepts passwords in argv."""
import argparse
import getpass
import sqlite3
import sys
from pathlib import Path

from .store import Store, validate_new_password


def main():
    parser = argparse.ArgumentParser(description='GPU Harbor 本地管理员恢复工具')
    parser.add_argument('--data-dir', required=True, help='运行服务实际使用的 CONSOLE_DATA 目录')
    parser.add_argument('command', choices=['reset-admin-password'])
    args = parser.parse_args()
    directory = Path(args.data_dir).expanduser().resolve()
    path = directory / 'console.sqlite3'
    if not path.is_file():
        parser.error('该目录没有现有 console.sqlite3；不会创建新数据库')
    if not sys.stdin.isatty():
        parser.error('请在 SSH 交互终端运行，禁止通过管道或参数传入密码')
    print(f'目标数据库：{path}')
    try:
        # Do not instantiate Store: startup would mark live inference as interrupted.
        with sqlite3.connect(path.as_uri() + '?mode=rw', uri=True) as db:
            settings = dict(db.execute('SELECT name,value FROM settings'))
            if not {'password_hash', 'auth_version', 'must_change_password'} <= settings.keys():
                parser.error('请先升级并启动一次新版后台，完成数据库迁移')
        password = getpass.getpass('请输入新管理员密码（12～128字符）：')
        validate_new_password(password)
        if password != getpass.getpass('请再次确认新密码：'):
            raise ValueError('两次密码不一致，未作更改')
        store = object.__new__(Store)
        store.directory, store.path = directory, path
        removed = store.change_password(password)
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.exit(1, f'重置失败：{exc}\n')
    except (EOFError, KeyboardInterrupt):
        parser.exit(1, '\n已取消，未提交密码重置。\n')
    print('管理员密码已重置，所有管理会话已失效。请使用新密码登录；模型和客户端 API Key 保留。')
    if not removed:
        print('警告：旧 admin-credentials.json 清理失败，请检查文件权限并手动删除。')


if __name__ == '__main__':
    main()
