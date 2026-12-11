# GPU Harbor / 算力管理后台

[功能文档](doc/README.md) · [密码与恢复](doc/admin-passwords.md) · [维护 skill](skills/hami-gpu-lab/SKILL.md)

**多节点 / 已有 Docker NIM 接入入口：[资源池部署指南](doc/multi-node-model-pool.md)**。Docker模式不要求先安装K8s。

**可选的 K8s 安装入口：[Ubuntu 上安装 Kubernetes、HAMi 与 GPU Harbor](docs/new-host-ubuntu.md)**。适用于已安装 MIG/NIM 的机器；包含版本固定、基础安装命令、SSH 跨网段访问、模型接入限制与验收。已有 Docker NIM 不会自动被接管。

第一版自托管管理后台。前端为原生 HTML / CSS / JavaScript，后端为 FastAPI + httpx，持久化使用 SQLite WAL。没有前端构建步骤、远程字体、追踪脚本或云端数据库。

## 已实现

- [暂停释放GPU配额](doc/resource-allocation.md)：暂停后允许重新分配，保留原绑定；恢复前重查冲突，实际显存与逻辑配额分开显示。

- [多节点与模型资源池](doc/multi-node-model-pool.md)：SSH管理多台服务器、接入Docker NIM、整卡/MIG副本分配、同模型跨节点多副本统一Key路由、多选GPU并确认暂停受影响服务。

- 多GPU资源页、按卡用途保护、维护窗口MIG切割/重建、释放实例与恢复整卡；[硬件管理安装与限制](doc/multi-gpu-mig.md)。

- 默认账号首次强制改密、账号与安全页面、交互式 SSH 密码重置；改密使所有管理员会话失效，保留客户端 Key。

- 实时读取 NVIDIA GPU、既有 MIG、Kubernetes 节点预留、两个 NIM 模型的实际状态。
- 将模型约束到指定物理 GPU，以 1 × 1g.16gb MIG 配额启动；具体 MIG UUID 由 HAMi 分配。
- 模型启停：先预览、再确认、执行前再次检查资源与 Deployment resourceVersion；只允许操作固定登记的两个模型。
- 创建 ComfyUI 用户身份、独立 API Key、模型授权、有效期、每分钟限流、并发限制、密钥撤销和用户停用。
- OpenAI 兼容 `/v1/models`、`/v1/chat/completions`、`/v1/completions`，支持 SSE 流式转发。
- 滚动 24h 调用统计、近 5 分钟活跃用户、在途请求、耗时、可获得的 Token 用量和管理审计。
- 10 秒一次真实显存采样、24h 采样保留；推理元数据保留 30 天。不存提示词和模型输出。
- 管理员登录、8h 随机会话、CSRF、登录频率限制。API Key 仅显示一次，数据库只存 SHA-256 摘要。

## 当前实验环境说明（v0.4，2026-12-11）

现有服务器已临时取消 MIG，以整张 32GB GPU 运行独立 Docker Gemma 4 NIM。该 Gemma Docker 服务现通过本机worker登记为 gemma4，可使用统一Key网关；原 Qwen / Phi 两个 Kubernetes 模型保持暂停。恢复旧模型前应先确认当前 GPU 模式和资源，不能直接照搬历史 MIG 状态。

## 本次实际部署

- 服务器 `horde@10.86.82.101`。
- 源码 `/home/horde/k8s-setup/gpu-console/app`，虚拟环境为其上级 `venv`，数据为其上级 `data`。
- systemd `gpu-harbor.service`，服务端仅绑定 `127.0.0.1:18080`，单 worker，内存上限 768MiB。
- 本机访问 `http://127.0.0.1:18741`，API Base URL 为 `http://127.0.0.1:18741/v1`。
- 管理员凭证与两个客户端密钥单独交付，不包含在本源码包或 skill 中。

旧 K8s 适配器通过 kubectl 使用 context `hami`，模型 namespace `nim-models`。固定服务 `nim-qwen3-4b`、`nim-phi4-mini`；从 Service 动态读取 NodePort，从节点读取 IP。模型上游密钥从服务端 `NIM_CREDENTIALS` 文件读取，原密钥始终不暴露给客户端。

## 启动与部署

前置：Ubuntu、Python 3.11+、python3-venv、可用的 `nvidia-smi`。Docker资源池按多节点指南安装worker并登记现有NIM，不要求K8s；只有使用旧K8s适配器时才需要 `/usr/local/bin/kubectl`、目标集群和HAMi。此项目不会自动安装驱动或创建MIG。

新部署可以解包后以普通部署用户执行：

```bash
bash scripts/install.sh
sudo systemctl status gpu-harbor.service
```

安装脚本在项目内创建 `.venv` 和 `data`；本次已部署实例沿用上级 `venv` / `data`，服务文件以现场为准。**不要对现有实例重新执行安装脚本以免切换到空数据库**；更新现有实例时仅替换 `app` 中的源码并重启服务，保留原 systemd、venv、data 路径。

开发运行：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export CONSOLE_DATA="$PWD/data"
export NIM_CREDENTIALS=/home/horde/k8s-setup/nim-mig/api-keys.json
.venv/bin/python -m uvicorn gpuconsole.main:app --host 127.0.0.1 --port 18080 --workers 1 --no-proxy-headers
```

全新安装默认 `admin/admin`，首次登录强制修改密码；新版本不生成明文初始密码文件。已有安装升级保留原密码并要求改密一次。详见 [密码管理与 SSH 恢复](doc/admin-passwords.md)。

Windows 建立隧道：

```powershell
.\scripts\connect.ps1 -CheckOnly
.\scripts\connect.ps1
```

本机端口已有隧道时直接复用；不要停止未知进程。更换 LocalPort 后，ComfyUI 的 Base URL 也需同步修改。

## ComfyUI 接入

1. 在「用户与 ComfyUI」新建客户端；每位用户 / 每台设备建议独立身份。
2. 发放密钥，选择模型、RPM、并发数和有效天数；保存仅显示一次的 Key。
3. 在支持自定义 OpenAI 兼容接口的 ComfyUI 扩展节点中填写 Base URL、API Key 与完整 Model ID。
4. 在「模型服务」启动相应模型并等待就绪，再发起请求。

模型 ID：
- `Qwen/Qwen3-4B-Instruct-2507`
- `microsoft/Phi-4-mini-instruct`

验证调用：

```bash
python scripts/call_model.py --credentials /path/to/gpu-harbor-comfyui-keys.json --client ComfyUI-01
```

不同 ComfyUI 扩展的接口支持和字段名称不同，本次没有自动修改本地 ComfyUI。其他电脑的 127.0.0.1 指向它自己，需要各自的授权 SSH 隧道。当前未开放 LAN 或公网监听，亦未新建 SSH 账户。

## GPU 分配与容量边界

- GPU 分配是「模型实例 → 物理 GPU / MIG 配额」；用户通过 Key 共用模型。发一个 Key 不会独占一个 GPU。
- 第一版不选择固定 MIG UUID、不重切分 MIG、不修改驱动，也不将现有模型迁入 Run:ai。
- 只允许已暂停且 Pod 已退出的模型修改 GPU 约束；运行中的模型需要先暂停。
- 预检检查 K8s CPU / 内存 requests 与 MIG 配额；集群调度、镜像加载、CUDA 初始化仍可能失败。操作成功表示已提交，并不等于模型就绪。
- 节点约 32GB RAM，Minikube 外层上限约 26GiB。Run:ai 同时运行占用较多资源预留，两个 NIM 未必能同时启动。页面会阻止明显超额预留；仍应观察外层实际内存和 OOM。
- GPU 利用率在当前 MIG / 驱动组合的 NVML 接口中返回 N/A，因此如实显示「N/A」；显存、温度、功耗为真实数据，没有用零补齐缺失指标。
- 当前只有一个节点。多个 GPU 可从 nvidia-smi 列出；多节点放置与异构 GPU 容量分配不是本版已验收能力。

## 安全与运维

- 只绑定回环地址，管理后台和推理 API 通过 SSH 隧道加密访问。生产部署应使用独立 HTTPS 域名、Secure Cookie、限制来源和最小 Kubernetes RBAC。
- 当前部署账户已有集群管理权限，后端只执行固定命令 / 固定 namespace / 固定 Deployment；它不是生产级租户权限隔离方案。
- Key 摘要存数据库，完整 Key 仅创建时返回；旧 NIM Key 留在服务器。撤销影响新请求，不保证中断已开始的推理流。
- 并发和 RPM 在单进程内计数，重启后清空；请保持 `--workers 1`。全网关最多 32 个在途推理请求。扩容时应改用 Redis 等共享计数器。
- 管理预览 120 秒失效且与会话绑定；一次执行后不能重放。集群外部调度仍可能在预检后改变资源，最终以 Kubernetes 调度为准。
- 调用成功的 Token 用量来自上游 `usage`。流式上游不返回 usage 时显示「—」，不估算计费。
- 活跃用户按近 5 分钟有认证推理请求定义，包括模型未就绪的失败请求；没有客户端心跳，不宣称连接在线人数。
- `calls` 保留 30 天，audit 尚未自动清理，长期运行需配置归档。管理员凭证初始化文件也需按组织策略管理。
- SQLite 数据库应在线使用 Python sqlite3 backup API 备份，或停止服务后复制整个 data 目录（包含 WAL/SHM）；备份包含敏感权限数据，勿放进源码包。

运维命令：

```bash
sudo systemctl status gpu-harbor.service
sudo journalctl -u gpu-harbor.service -n 80 --no-pager
sudo systemctl restart gpu-harbor.service
kubectl --context hami -n nim-models get deploy,pods
```

## 测试与目录

```bash
.venv/bin/pip install -r requirements-dev.txt
CONSOLE_TEST=1 .venv/bin/python -m pytest -q
```

`tests/test_console.py` 覆盖鉴权 / CSRF / 跨站来源、Key 模型授权与撤销、用户停用、过期、RPM、模型暂停响应、流式 usage、上游故障释放并发、操作预览单次执行、资源不足和版本冲突。Mock 上游仅存在于测试，不注入生产页面。

`gpuconsole/` 为后端；`static/` 为前端；`scripts/` 为部署、隧道和调用工具；`tests/` 为隔离测试；`requirements.lock.txt` 为验收环境依赖快照。真实浏览器验收结果另见 `docs/acceptance.md`。
