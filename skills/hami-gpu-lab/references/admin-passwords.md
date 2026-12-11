# 管理员密码维护（2026-12-11）

- 新安装默认 admin/admin，首次登录仅允许修改密码、读取会话或退出。已部署实例升级保留旧密码，并要求改密一次；不把旧机器自动重置为弱口令。
- 新版不生成明文初始密码文件。成功改密/重置删除数据目录旧 admin-credentials.json，失败会提示；不要读取、打印或上传明文密码。其他备份副本不自动删除。
- 修改密码需要当前密码，新密码12～128字符、首尾无空白且与原密码不同。全部管理会话失效，客户端Key和模型保留。
- horde服务数据目录是 /home/horde/k8s-setup/gpu-console/data，代码是其 app，虚拟环境是其 venv；不是 app/data。升级前一致性备份SQLite，保留原systemd环境，不重跑新安装脚本。
- 恢复：SSH交互登录部署用户，cd /home/horde/k8s-setup/gpu-console/app，然后 ../venv/bin/python -m gpuconsole.admin --data-dir ../data reset-admin-password。新安装默认在 ~/apps/gpu-harbor，用 .venv/bin/python 和 --data-dir ./data。实际路径先查 systemctl cat gpu-harbor.service。
- CLI隐藏输入两次新密码，不接受密码参数或管道；不创建新数据库，不初始化应用，不中断在途请求记录。使用它需要部署用户/数据库写入权限，网页匿名用户不能执行。
- 功能说明位于项目 doc/admin-passwords.md，文档入口 doc/README.md。源代码归档在仓库中不重复附带；历史 assets/gpu-harbor/gpu-harbor-v0.1.0.zip 未纳入本仓库 skill 副本。
- 维护时不得记录真实新密码，不为演示重置现场账号或改动MIG/NIM。验证改密、重置、会话失效优先使用隔离临时数据库；现场保留用户自行设置新密码。

## 本次实现和验收

2026-12-11，已实现并部署v0.2.0。15项自动测试通过；隔离浏览器验证默认登录、强制改密/API阻止、错误提示、旧密码失效、账号安全页、刷新保留输入和390px移动端布局。真实实例升级前在线一致性备份SQLite并保存源码归档，升级后clients/api_keys数量不变，原密码有效且must_change_password=true，管理总览API在改密前返回403。未改现场密码、MIG或NIM；用户自行完成新密码设置。
