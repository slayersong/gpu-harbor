# 跨 Codex 机器交接

2026-11-26，用户要求把本次项目、安装过程和现场知识放到现有服务器，供另一台有 Codex 的电脑读取；用户明确选择现有服务器 horde@10.86.82.101。

稳定入口：`/home/horde/codex-handoff/gpu-lab/START_HERE.md`。

- `LATEST`：最近一次成功完成的快照名称。
- `portable-latest.zip`：不含凭证的完整自研项目、skill、交接说明和现场库存，可下载到新电脑。
- `snapshots/<LATEST>/portable/`：已经解开的交接目录。先读 START_HERE.md、AGENTS.md、CONTINUE.md 和带时间戳的 inventory/runtime.json。
- `snapshots/<LATEST>/private/`：权限受限的数据库 / 凭证 / 配置备份，禁止混进可共享源码。私密备份不是用来自动覆盖活跃环境的。
- 新机器仍需自己的用户授权 SSH 身份及网络，包里不含 SSH 私钥、kubeconfig 或浏览器会话。

可迁移包内 tools/install_skill.py 可在新机器安装随包 skill，保留已有同名副本；也可不安装，直接按路径读取。旧 reference 中 C:\Users\admin 的路径只是之前那台 Windows 电脑的历史路径。

该包不包含模型权重、容器镜像、整个 Minikube/Docker 磁盘或 Run:ai 数据库卷，不是完整离线灾备。第三方仓库与版本用清单记录，实际代码仍可从原服务器路径查看。

读取入口示例（私钥路径换成新机器已有且已授权的路径）：

```bash
ssh -i "<本机私钥路径>" horde@10.86.82.101 "cat /home/horde/codex-handoff/gpu-lab/START_HERE.md"
scp -i "<本机私钥路径>" horde@10.86.82.101:/home/horde/codex-handoff/gpu-lab/portable-latest.zip .
```

接手先做只读盘点，不把快照状态当实时状态；没有新恢复指令时保持 NIM 暂停。日后新增交接快照应保存时间戳、内容校验和，验证成功后才更新 LATEST。
