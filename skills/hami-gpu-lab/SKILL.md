---
name: hami-gpu-lab
description: 通过SSH维护Ubuntu多GPU节点、HAMi/K8s、Docker NIM接入、模型多副本资源池、MIG批量变更、ComfyUI独立Key及GPU Harbor后台。用于受控实验节点，不直接套用于生产多租户集群。
---

# HAMi GPU 实验环境

完成用户授权的部署、恢复或排障，验证实际 GPU 工作负载与浏览器数据。保留现有业务、集群和代码，不收集密码、私钥、kubeconfig 或服务账号令牌。

## horde 当前部署与 HAMi 依赖

接手 horde、确认 GPU Harbor/Kino/ComfyUI/NIM 运行方式，或判断能否停用 HAMi 时，先读 [references/current-deployment.md](references/current-deployment.md)。先区分宿主机 Docker 与 Kubernetes 两条 GPU 路径，再查看实时状态。历史验收记录和已安装的 Helm release 不能证明 GPU 共享当前可用。

## 暂停释放资源（v0.4.1优先）

暂停后配额释放、启动冲突或实际显存/绑定显示，先读 [references/resource-allocation.md](references/resource-allocation.md)。不再把已停止容器的GPU绑定当作占有资源。

## 多节点与模型副本（v0.4优先）

MIG权限、当前布局与目标方案先读下述参考的“当前MIG授权与布局选择（v0.4.3优先）”。产品文档使用本地/guide/入口，不展示用户仓库链接。

先读 [references/multi-node-model-pool.md](references/multi-node-model-pool.md)。Docker NIM现可独立接入，同一别名支持多节点多个整卡/MIG副本；NIM卡可在明确暂停确认后重分区。旧记录中的“仅单机”“Gemma未接入”“NIM卡永久禁止切割”不再代表新版接口。

## 当前密码管理与仓库副本

本目录是可迁移的维护 skill，包含原实验记录；不包含旧版本源码 ZIP、数据库或凭证。最新项目源码以 GitHub main 为准。管理员首次改密和 SSH 恢复先读 [references/admin-passwords.md](references/admin-passwords.md)。历史资料中“随机初始密码/明文凭证文件”描述已被新版替代。

## 多 GPU / MIG 硬件管理

按卡用途、MIG切割/合并先读 [references/multi-gpu-mig.md](references/multi-gpu-mig.md)。按root逐卡授权执行变更；本次已授权卡以最新参考及实时策略为准，不为验收启停模型或切割。

## 按任务读取

- 2026-12-04 Gemma 4 整卡实验、暂时取消 MIG、恢复分区或检查该独立 NIM：先读 [references/gemma4-nim.md](references/gemma4-nim.md)。旧的“双 MIG、两个暂停模型”记录不再足以描述当前 GPU 模式。

- 在另一台 Codex 机器接手或从服务器取回完整交接包：读 [references/handoff.md](references/handoff.md)，先从稳定入口读取最新快照，不照搬旧 Windows 路径。

- 本次自研 GPU Harbor 后台、ComfyUI 独立 Key、模型启停与手动分配、源码交付：先读 [references/gpu-harbor.md](references/gpu-harbor.md)。当前两个 NIM 仍暂停；不要因看到验收截图中的运行状态而自动恢复模型。

- 本次 Run:ai 开源版部署、登录、暂停 NIM 或继续排障：读 [references/runai.md](references/runai.md)。这是同一实验服务器的后续配置，不能据此假定 HAMi 工作负载已迁移至 Run:ai。

- 部署、升级、排障：读 [references/runbook.md](references/runbook.md)。
- 继续本次服务器、解释配置：先读 [references/session-record.md](references/session-record.md)，再查现场。记录的 IP、端口和版本不是通用默认值。
- Windows 恢复浏览器访问：使用 [scripts/connect-webui.ps1](scripts/connect-webui.ps1)，先执行 `-CheckOnly` 动态查询节点 IP、NodePort 和本机端口占用。
- 用户明确要求硬件 MIG 分区和 NIM 模型服务时，读 [references/mig-nim.md](references/mig-nim.md)；该流程会改变先前的软件共享模式，先查实际 GPU 使用者与授权。
- `assets/session/` 是本次实际配置、验证脚本的副本。复制并检查后使用；完整 `device-config.content` 替换必须随版本重新审查。

## 关键判断

1. 先盘点 SSH、sudo、Docker 包来源、GPU 驱动、运行中容器与集群。Docker CE 已可用时，不安装 Ubuntu docker.io；containerd.io/containerd 冲突不意味着应卸载现有运行时。
2. GPU 可见性逐层验证：宿主机 → NVIDIA Container Toolkit → Docker → Minikube 节点 → 工作负载。Minikube Docker GPU 路线需要 `--container-runtime=docker --gpus=all`。
3. 不因目录名称包含 mig 就启用 MIG。用户未明确选择硬件分区时，不重置 GPU、不卸载驱动、不改 MIG，特别注意显示和远程桌面进程。
4. HAMi 与原生 NVIDIA device plugin 不得重复注册同一 nvidia.com/gpu。只停用目标实验集群中的冲突插件。
5. 本地 Chart、源码和发布镜像可能不匹配，以实际启动日志判断。修复写入持久 values 与 Helm 发布；不只临时改 ConfigMap，也不静默声称部署了本地编译代码。
6. Pod Ready、网页 200、库存正确、监控有真实数据分别验证。新 DCGM 使用 ratio/bytes 时，必要的兼容规则应换算成 WebUI 需要的百分比/MiB，不能伪造缺失数据为 0。
7. 本次 WebUI 使用本机 SSH 隧道访问。其他访问方式按用户意图配置，说明实际暴露范围；不因为装了隧道就声称所有集群入口受到 SSH 保护。

## HAMi 软件共享验收标准

仅在部署或验证 HAMi 软件共享时执行以下验收。日常接手和只读排查按当前部署参考核对。

- 指定 context 节点 Ready，HAMi 容器 Ready，Helm deployed。
- 两个 Pod 分配到同一物理 GPU UUID，各看到示例配置的 2048 MiB。
- CUDA 初始化和 64 MiB 分配成功；3 GiB 分配在 2 GiB 配额下返回 CUDA OOM。未做持续负载测试时，不声称算力比例效果已验证。
- 从用户实际地址验证 HTML、JS/CSS、GPU 列表、监控查询。无数据时依次检查 targets、原始指标、命名和规则加载。
- 清理本次测试资源，保留配置、示例和恢复命令，说明重启与隧道断开的影响。

解释时按“集群 → GPU 共享调度 → 指标采集 → 浏览器访问”的关系说明。操作中更新记录；不把一次排障中的删除字段、固定版本或环境端口推广为通用规则。
