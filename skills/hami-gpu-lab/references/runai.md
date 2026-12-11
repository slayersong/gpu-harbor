# Run:ai 3.0.26 实验部署记录

记录日期：2026-11-22，服务器 horde@10.86.82.101，Kubernetes context hami。沿用 references/mig-nim.md 的硬件和模型文件。用户要求部署 Run:ai 并查看实际登录效果，随后明确要求暂时停止 NIM；两个 NIM deployment 保持 replicas=0，不自动恢复。

## 暂停与恢复 NIM

```bash
kubectl --context hami -n nim-models scale deployment nim-qwen3-4b nim-phi4-mini --replicas=0
kubectl --context hami -n nim-models get deployment,pods
# 用户要求恢复时，先核查 Run:ai 与 NIM 合计资源预留和 minikube 外层 26GiB 限制，再执行：
kubectl --context hami -n nim-models scale deployment nim-qwen3-4b nim-phi4-mini --replicas=1
```

此操作保留模型文件、部署配置、Secret 和 API Key；停止期间模型 API 无法推理。

## 官方来源与部署

- 官方文档：https://docs.nvidia.com/run-ai/self-hosted/documentation/installation-and-configuration/install/manual-helm/install-the-control-plane
- 官方 Helm 仓库：https://helm.ngc.nvidia.com/nvidia/runai-oss
- 官方源码：https://github.com/dsx-ai-factory/run-ai
- 安装版本固定 3.0.26，完整开源控制平面与集群服务，不是仅安装 KAI Scheduler，也没有运行 fake-gpu-operator。
- 远端工作目录：/home/horde/k8s-setup/runai。
- Helm release runai-backend，namespace runai-backend；release runai-cluster，namespace runai；注册名称 horde-gpu-lab。
- 安装前 free 显示 31GiB 总内存、21GiB available、370GiB 空闲磁盘。停 NIM 后获得更多余量。

执行顺序：

1. 只读检查现有节点、Pod、Helm、磁盘、Docker、NVIDIA 驱动和 MIG；保留 HAMi、现有监控及模型文件。
2. `helm repo add runai-oss https://helm.ngc.nvidia.com/nvidia/runai-oss --force-update`，下载并解包两个 3.0.26 chart。
3. `minikube -p hami addons enable ingress`。现有 ingress Service HTTPS NodePort 安装时为 31904，以实际查询为准。
4. 生成随机管理员密码写入远端 credentials.json（0600），另生成自签名 TLS；凭证和私钥不打包进 skill。
5. 使用 values.private.yaml 安装 runai-backend；公开脱敏版本为 values.public.yaml。初始服务拉取镜像和初始化 PostgreSQL、Keycloak、NATS 后才能登录，Helm deployed 本身不证明后端就绪。
6. 访问域名为 runai.127.0.0.1.sslip.io。本机 SSH 转发回环 443 至 minikube HTTPS NodePort；CoreDNS 的 hosts 段只为该域名添加 ingress ClusterIP 映射，原 Corefile 备份 coredns.before.json。无需改 Windows hosts 或开放宿主机 443。
7. 真实浏览器完成管理员登录。首次引导可从 LET'S GO 进入，再点 Close onboarding 关闭；不要为了关闭引导而配置不存在的 SSO/邮件系统。
8. 使用登录会话已有 Bearer token 调用官方 `/v1/k8s/clusters` 注册集群，再用 `/api/v1/clusters/{uuid}/cluster-install-info?version=3.0.26` 获取引导令牌，私密保存。浏览器 UI 版本下拉曾只列到 2.26，因此 chart 与引导 API 显式固定 3.0.26。
9. 为 runai namespace 创建 TLS 和 runai-ca-cert Secret；以 cluster-values.private.yaml 安装 runai-cluster。该 chart 自带 KAI 与 KRM，不再另装 KAI。复用宿主机驱动、Toolkit、HAMi 注册的 GPU 资源，不安装另一个 NVIDIA device plugin，不改变 MIG。

## 单机资源与监控兼容处理

默认控制平面 requests 约 10.76 CPU / 13946MiB，叠加集群组件后出现 Insufficient cpu。已在两份 control-plane values 中持久化下调实验环境 requests：普通服务约 100m CPU / 128MiB；Keycloak 500m / 1Gi；PostgreSQL 500m / 1Gi；NATS 每副本 250m / 512Mi，保留 3 副本和原 limits。升级 pre-hook 也可能因 CPU 满而无法调度；曾先将现有 NATS StatefulSet requests 下调至同样数值释放空间，再让 Helm 收敛。这些是实验环境设置，不是生产容量建议。

Run:ai 的 `GetPrometheusOperatorNamespace` 按 Deployment/DaemonSet 名称正则 `(prometheus|rancher-monitoring).*operator` 检测，原 hami-monitoring-operator 不匹配。自动审批拒绝改名和跳过依赖检查后，用户明确授权改名监控控制器。最终通过 Helm post-renderer 将 Deployment 改为 **hami-prometheus-operator**；原 Service、ServiceAccount、选择器、Prometheus 数据与其他资源名称保留。

后续升级 hami-webui 必须继续使用远端 `/home/horde/k8s-setup/runai/prometheus-name-renderer.py` 的 `--post-renderer`，否则 Helm 会改回旧名。升级脚本 reconcile-monitoring-name.sh 与 values/manifest 备份均在远端目录。skill assets/runai/ 含该 renderer。**没有启用 skipDependencyChecks；验证时该值为 false。**

Run:ai 复用现有 Prometheus Operator，并创建自己的 Prometheus `runai/prometheus-runai-0`。不要把 `clusterConfig.global.prometheusService.address` 指向只采集原 HAMi 指标的旧 Prometheus：最终值为 `http://prometheus-operated.runai.svc:9090`。原 HAMi 监控继续保留。Run:ai Prometheus 通过 `/api/v1/receive` 写回控制平面 Thanos。

DCGM namespace 配为 hami-webui。新 DCGM 的部分指标名称与 Run:ai 的旧指标探测存在差异，不能将缺失 GPU 利用率显示为人工补零。Prometheus target up 与每一项指标实际存在需分开验证。

## 真实 GPU 库存标签

原 HAMi 节点没有 GFD 生成的 NVIDIA inventory 标签。Run:ai 指标能检测到 GPU，但顶部库存卡片从数据库读数，缺少标签时会显示 0。依据本机 nvidia-smi 实测补充：

```bash
kubectl --context hami label node hami \
  nvidia.com/gpu.count=1 \
  nvidia.com/gpu.product=NVIDIA-RTX-PRO-4500-Blackwell-Server-Edition \
  nvidia.com/gpu.memory=32623 --overwrite
```

这些表示 **物理卡**，不是两个 MIG 设备的数量。注解 lab.horde/gpu-inventory-source 记录手工核验来源。硬件更换后应重新检测更新。没有添加 nvidia.com/gpu.present=true 或 nvidia.com/gpu.deploy.client=true，避免意外激活额外 GPU fractioning 守护进程。Run:ai 不拥有现有 NIM 部署的生命周期，未验证通过 Run:ai 提交新的 GPU 工作负载或对现有 HAMi MIG 资源执行分配。

## 访问、验证与后续限制

- 访问：https://runai.127.0.0.1.sslip.io，依赖本机 443 SSH 隧道。scripts/connect-runai.ps1 可动态发现目标，-CheckOnly 不创建隧道；端口被占用时拒绝覆盖。
- 新管理员用户名 horde@local.test。密码单独在本地 outputs/runai-credentials.json 和服务器 credentials.json，绝不复制进本 skill。
- 自签名证书首次访问会触发浏览器提示；没有往系统证书库安装信任证书。无头验证仅对其独立浏览器 context 允许该证书。
- 服务与集群均为 3.0.26；真实浏览器登录进入 Overview/Clusters；Clusters 返回 Connected。
- RunaiConfig 的 Reconciled、DependenciesFulfilled、Deployed、Available 全为 True。
- 实测 Run:ai Prometheus 指标：GPU 节点=1，物理 GPU=1，Ready GPU=1，MIG 显存合计 32064MiB；DCGM、metrics-exporter、cluster-sync 等 target up。
- NIM 两个 deployment 为 0/0；模型文件、配置和密钥保留。
- 最终 Helm：runai-backend revision 3、runai-cluster revision 2、hami-webui revision 2 均 deployed。真实浏览器 Overview 的 GPU 节点和 GPU 设备均为 1/1，Nodes 行 hami 为 Ready，集群为 Connected。assets/runai/validation.public.json 保存脱敏现场结果；login.png 与 nodes.png 是实际截图。
- 最终 Run:ai Nodes 显示资源预留约 22.17GB；同时恢复两个 NIM 还会增加 16GiB 的 requests，当前 32GB 节点可能无法调度。恢复前需评估释放或重配 Run:ai 的资源，不能只改副本数就承诺两模型正常启动。
- 仍有 DCGM_FI_DEV_GPU_UTIL 原始名称探测提示；已有显存指标与真实库存验证通过，GPU 利用率/CPU 利用率的完整兼容和新 Run:ai GPU 工作负载调度均未作为本次登录验证完成项。
- 没有新建研究团队、业务用户、ComfyUI Key 网关、生产 SSO、邮件系统、备份或高可用部署。不要声称这些已配置。
- 原有 Blackwell MIG / minikube / SSH 隧道的重启恢复限制继续适用；不要承诺宿主机重启后全部自动恢复。

## GPU Harbor 第一版后台后续
用户要求的自研管理后台已部署并经真实浏览器、密钥授权及 NIM 普通/SSE 推理验证；最终两个 NIM 仍暂停。新入口与独立凭证、完整源码包、操作限制及验收过程见 [gpu-harbor.md](gpu-harbor.md)。
