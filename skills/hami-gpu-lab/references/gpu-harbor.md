> 当前v0.4已支持SSH多节点、Docker NIM及同模型副本池，horde Gemma现已接入。先读multi-node-model-pool.md，以下旧版本记录仅供历史排障。

# GPU Harbor 第一版后台与源码交付

2026-11-22，用户明确要求实现先前讨论的统一管理后台，部署到原服务器，全部操作继续写入桌面 skill，并将整个代码项目打包。本次已经完成真实部署与验证。

## 现场位置与访问

- 服务器 horde@10.86.82.101，现有 Kubernetes context hami，模型 namespace nim-models。
- 项目源码 `/home/horde/k8s-setup/gpu-console/app`；独立虚拟环境 `/home/horde/k8s-setup/gpu-console/venv`。
- 服务与数据：`gpu-harbor.service`；`/home/horde/k8s-setup/gpu-console/data` 下 SQLite、管理员初始化凭证。目录 0700，凭证 / SQLite 文件 0600。
- 服务以 horde 运行，只监听服务器 127.0.0.1:18080。没有新开防火墙 / LAN / 公网入口。
- 本机 SSH 隧道 127.0.0.1:18741 → SSH → 服务器 127.0.0.1:18080。原本机 18080 / 18081 已被其他进程占用，未停止这些进程。
- 管理页面 `http://127.0.0.1:18741`，推理 Base URL `http://127.0.0.1:18741/v1`。
- `scripts/connect-gpu-harbor.ps1` 支持 CheckOnly。原有隧道占用本机端口时直接复用，不自行 kill 进程。

## 完整源码交付与凭证隔离

完整代码压缩包为 `gpu-harbor-v0.1.0.zip`，含前端、后端、依赖、8 项测试、部署脚本、连接脚本、调用示例、实际服务文件、验收和操作文档、真实页面截图。

本 skill 内 `assets/gpu-harbor/gpu-harbor-v0.1.0.zip` 同步保存一份。源码 ZIP SHA-256：`dbf4736235179442c2274d96f0fd52ea79f2c3092757fefb13883ef62dbed3c8`。ZIP 内 SHA256SUMS.txt 覆盖所有其他项目文件，服务器实际 app 源码已用 sha256sum --check 核对一致。

完整管理员密码及两个客户端 Key **不在 skill 和源码包中**。它们单独交付在本次本地 outputs/gpu-harbor-credentials.json 与 outputs/gpu-harbor-comfyui-keys.json，均设为当前 Windows 用户读取。不要把它们复制进 ZIP、Git、截图或日志。

服务端数据库仅存客户端 Key 的 SHA-256 摘要；完整 Key 创建时仅返回一次，丢失后应撤销并新建。原 NIM 服务密钥仍只从服务器 `/home/horde/k8s-setup/nim-mig/api-keys.json` 读取。

## 已实现的真实链路

- UI：总览、GPU/MIG、模型、用户/ComfyUI、API Key、调用与审计、接入指南；桌面和手机布局。
- GPU 状态来自 nvidia-smi；Node、Pod、Deployment、Service 和调度 requests 来自 kubectl，无假数据。
- 模型启停先预览后确认；计划有效 120 秒、绑定登录会话、一次执行后失效，执行前重新检查 Deployment resourceVersion 和资源。
- 分配是模型选择物理 GPU 和现有 1g.16gb 配额，在 Pod template 写 `nvidia.com/use-gpuuuid` 和 mig 模式。具体 MIG UUID 由 HAMi 选择，读取其实际运行时注解显示结果；不写内部 hami.io/vgpu-mig-allocations，不重切 MIG。
- 用户是 Key 的客户端身份，不是新的管理员登录账号。每 Key 控制模型授权、有效期、RPM 和并发。管理员目前只有一个本地账号。
- 网关支持 /v1/models、/v1/chat/completions、/v1/completions，支持 SSE；原 NIM Key 不透传给客户端。
- 管理登录使用随机密码、scrypt、8h 会话与 CSRF；Key 不能访问管理 API。来源验证、登录次数限制、请求体限制与单网关 32 并发上限已配置。
- 调用记录不保存提示词和输出，仅存归属、模型、状态、时间、Token 用量等。流式未返回 usage 时不伪造 Token 数量。
- 活跃人数定义为近 5 分钟通过鉴权与模型授权的推理请求，不是心跳在线 / 长连接数，也不代表每用户 GPU 利用率。

## 本次操作顺序

1. 盘点原 GPU/MIG、模型和服务；两个 NIM 初始均暂停。
2. 创建独立 venv，安装 FastAPI / Uvicorn / httpx / PyYAML / pytest；本地编写项目，上传服务器跑测试。
3. 安装 systemd，horde 权限、单 worker、ProtectHome=read-only，仅 data 可写，MemoryMax=768M、CPUQuota=150%。不修改原 Run:ai/HAMi 的服务生命周期。
4. 建立本机 18741 隧道；真实浏览器验证所有页面及 390px 手机无横向溢出。
5. 通过页面创建 ComfyUI-01 / ComfyUI-02，分别发放 Qwen3 / Phi-4 独立 Key。保存完整 Key 到单独凭证文件。
6. 验证 /v1/models 只列已授权模型；Qwen Key 调 Phi 返回 403；独立请求用推理 Key 访问管理 API 返回 401。
7. 通过页面将 Qwen3 的物理 GPU 约束设为现有 GPU-3c47a601-88cf-94e5-5e29-1ae442f95da9，再通过确认预览启动。
8. 等待真实 NIM Pod 2/2 Ready；实际分到 MIG-038a4a95-e3fc-5dd6-b01c-e1d0a6df5bf8（仅当时事实，不是固定保证）。
9. 用新客户端 Key 真实调用 Qwen 普通和 SSE 对话，均 HTTP 200。Token 输入/输出分别 20/4、15/2，后台统计两次成功请求。没有把模型回答正确性当作本次网关验收项。
10. 模型验收结束后通过页面暂停 Qwen；最终两个 NIM 均 replicas=0、Pod 退出，Key、模型文件和历史记录保留。
11. 隔离测试最终 8 passed，覆盖权限/限流/并发/流式/资源冲突/计划重放/启动取消；完整源码和实际部署 manifest 校验一致。
12. 将完整源码、说明、截图与本记录打包交付，并同步桌面 skill。

## 后续操作与限制

```bash
sudo systemctl status gpu-harbor.service
sudo journalctl -u gpu-harbor.service -n 80 --no-pager
sudo systemctl restart gpu-harbor.service
kubectl --context hami -n nim-models get deployment,pods
```

更新已有实例时，保留现场 app / venv / data 结构及原 systemd 环境；不要直接运行面向新独立目录的 install.sh，避免切换到新的空 data。启动服务不会自动恢复 NIM。

页面修改的是实际 Deployment，不回写历史 `/home/horde/k8s-setup/nim-mig/deployments.yaml`。未来若重新 apply 旧清单，可能覆盖页面分配与副本配置；操作前应先比较。

本机 GPU 利用率 NVML 返回 N/A，页面如实显示；显存、功耗、温度和趋势已实测。没有承诺所有性能指标可用。当前多节点调度、生产多租户 RBAC、SSO、HA、共享限流、LAN HTTPS、任意模型部署和精确指定 MIG UUID 不属于已完成项。

原 Run:ai 仍运行，约 32GB 节点和外层 26GiB 限制仍存在。恢复模型优先在页面逐个启动，让资源预检阻止明显超额；不能承诺两个模型在当前 Run:ai 资源预留下同时就绪。

原监控 Operator 改名 post-renderer 约束继续见 references/runai.md。原宿主机 MIG、Minikube 与隧道重启恢复限制也继续适用。其他电脑的 ComfyUI 需要各自授权隧道，不能把本机 127.0.0.1 地址当成服务器 LAN 地址。

## 2026-12-06 恢复管理后台连接

- 使用现有 horde SSH 身份检查 10.86.82.101：gpu-harbor.service active，服务器 127.0.0.1:18080 首页 HTTP 200，无需重启后台。
- 本机 18741 未监听，使用系统 OpenSSH 隐藏启动隧道：127.0.0.1:18741 → 服务器 127.0.0.1:18080；BatchMode、StrictHostKeyChecking、ExitOnForwardFailure，心跳30秒/3次。此次 PID 1732（仅本次事实）。
- 本机首页 HTTP 200。登录验证须携带 X-Harbor-Client: console；已用独立凭证文件验证登录及 /api/overview 均 HTTP 200，不输出凭证。已打开默认浏览器 http://127.0.0.1:18741。
- GPU 当前 MIG Disabled、显存 30137/32623 MiB，保留 Gemma 整卡实验，不恢复 MIG、不启动旧模型、不改已有 GPU 工作负载。

## 2026-12-06 GitHub 首次发布准备

用户授权将服务器 app 源码推送至 slayersong/gpu-harbor 新仓库，默认私有。服务器已安装 Ubuntu 源 gh 2.45.0，在 /home/horde/k8s-setup/gpu-console/app 初始化 main，提交 a4a69728684ac3b5c08fcaeddbe576c7b474ee87（24个文件）。补充忽略凭证、环境文件、日志，更新 README 当前整卡 Gemma 状态并重建 SHA256SUMS。密钥模式扫描通过、8项 pytest 通过，数据库和密钥未入 Git。后台未重启。

GitHub 插件已确认账号 slayersong，但无创建仓库能力；服务器 gh 尚需独立设备登录。已启动 gh auth login --hostname github.com --git-protocol https --web；日志及退出码位于 /home/horde/k8s-setup/gpu-console/github-publish/auth.log 和 auth.exit。授权码不写入 skill。继续时先检查 gh api user 的 login 必须是 slayersong，再检查目标仓库是否已存在，按用户授权创建私有 gpu-harbor 并推送 main；不得覆盖已有同名仓库历史。完成后验证远端 SHA 与本地一致并更新交接记录。

## 2026-12-06 GitHub 发布完成

用户完成设备授权后，gh api user 确认为 slayersong；目标仓库此前返回404，随后成功创建私有仓库 https://github.com/slayersong/gpu-harbor 并从服务器 app 目录推送 main。origin 为 https://github.com/slayersong/gpu-harbor.git，main 跟踪 origin/main。远端与本地提交均为 a4a69728684ac3b5c08fcaeddbe576c7b474ee87，工作区干净，SHA256SUMS 校验通过，后台服务仍 active。发布的24个文件不含数据库、凭证、缓存或虚拟环境。8项测试已在本次发布准备时通过。

以后更新：在 /home/horde/k8s-setup/gpu-console/app 审查 git diff / git status，检查敏感文件，运行适当测试后 git add 指定文件、git commit、git push origin main；不得盲目添加 data 或凭证。GitHub CLI 授权仅保存在服务器用户环境，不复制进交接包或源码仓库。

## 2026-12-09 新机器部署文档发布

用户要求在 GitHub 提供新机器 K8s 与 GPU Harbor 安装命令，新机器 MIG/NIM 已安装且位于另一网段。新增 docs/new-host-ubuntu.md 并在 README 顶部链接，提交 f6802abd4cb44c9e72c8189496db37790dcb8061，已推送 main 且远端 SHA 一致。

指南覆盖 Ubuntu24.04/x86_64、固定 kubectl/K8s1.37.0、Minikube1.39.0、Helm3.19.0、HAMi Chart2.11.0，下载校验、CPU基础集群/GPU可见集群二选一、HAMi专属标签暂不启用、后台 systemd 安装、跨网段 SSH/跳板访问、凭证/SQLite迁移、排障与验收。明确当前代码固定两模型Deployment/Service、NodePort8080、MIG1g.16gb，不自动发现已有Docker NIM，缺资源时刷新失败。实际 MIG values 与模型接入需要新现场配置，不提供假接管效果。

验证：14个 Bash 块 bash -n；上游Chart2.11.0存在，helm template验证专属nodeSelector；Helm默认map合并需显式 gpu:null 删除 gpu:on 默认选择条件；3个官方下载checksum地址均可访问；git diff --check、密钥模式扫描、SHA256SUMS通过。未在新机器执行安装，无新环境验收声明。旧后台保持active，MIG和NIM未改动。

## 2026-12-11 启用并打开后台

按用户要求，对旧服务器10.86.82.101执行 sudo systemctl enable --now gpu-harbor.service，active且healthz正常。恢复本机127.0.0.1:18741到服务器127.0.0.1:18080的隐藏SSH隧道（本次PID23428），严格主机校验、心跳30秒/3次。登录与overview均HTTP200，采集errors为空，已打开默认浏览器。无模型启停、无GPU/MIG配置变更，未输出凭证。
