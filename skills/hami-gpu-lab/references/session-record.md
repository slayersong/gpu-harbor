# 本次服务器与操作记录

记录时间：2026-11-21（Asia/Shanghai）。来自本次实际 SSH 操作、测试和服务器配置导出；继续操作时重新查询状态。

## 机器与版本

- SSH：horde@10.86.82.101:22；Windows 身份密钥路径 C:\Users\admin\.ssh\horde_k8s（只记录路径，不包含私钥）。
- Ubuntu 24.04.4 LTS，x86_64，约 32GiB RAM、16 vCPU；sudo -n 可用。
- NVIDIA RTX PRO 4500 Blackwell Server Edition，32623MiB；驱动 595.80，nvidia-smi 显示 CUDA 13.2。
- GPU UUID：GPU-3c47a601-88cf-94e5-5e29-1ae442f95da9。
- 宿主机 Docker CE 29.8.2，containerd.io 2.3.6；已有桌面/远程桌面 GPU 进程，未重置 GPU 或启用 MIG。
- NVIDIA Container Toolkit 1.20.2；Minikube 1.39.0；kubectl/Kubernetes 1.37.0；Helm 3.19.0。
- 当前 profile/context=hami；节点 IP 192.168.58.2；节点容器内 Docker runtime 29.7.2。
- 原 minikube profile（containerd、无 GPU）已停止保留。没有自动启动服务。

## 部署对象与来源

- HAMi：用户仓库 /home/horde/mig_test/HAMi，commit db50ead6 前缀；完整 SHA 见 evidence.json。Chart 2.11.0、镜像 v2.11.0，release hami，namespace kube-system，revision 2。
- WebUI：/home/horde/k8s-setup/hami-webui/src，固定 commit 19a0f955a652ba7f7e4af5a9315686829e884328。使用该快照的 Chart 2.0.0；当时 Helm 仓库最新打包 Chart 仍为 1.3.0。
- WebUI 镜像 projecthami/hami-webui:v2.0.0，Chart 固定 digest sha256:963d644a6a5ccfc47dc3c04d76186ccb307b45b86de8dc95427ff1104bcd65d2。
- WebUI release=hami-webui，namespace=hami-webui。
- kube-prometheus-stack 62.6.0，Prometheus Service=hami-monitoring-prometheus；2 天 retention，未配置持久化；Grafana、Alertmanager 关闭。
- DCGM 独立 release=hami-dcgm，Chart/app=4.9.0，namespace=hami-webui。WebUI 自带旧版 DCGM 依赖关闭。

## 有效操作与错误修复

1. SSH 首次无匹配密钥，用户配置公钥后连接成功。没有收集密码或私钥内容。
2. 发现 Docker CE 已正常工作；先前安装 Ubuntu docker.io 时的 containerd 冲突无需卸载修复。
3. 普通 Kubernetes 集群先安装并通过 Nginx HTTP 200 与集群 DNS 测试，测试 namespace 清理。
4. 因 HAMi 需要 GPU，安装 NVIDIA Container Toolkit，备份 Docker daemon.json，停止普通 profile，配置 runtime 并重启 Docker。bpf_jit_harden 已为 0，没有改动。
5. 新建 hami profile，参数 --driver=docker --container-runtime=docker --gpus=all --cpus=4 --memory=8192；停用自动安装的 NVIDIA device plugin，label gpu=on。
6. 用本地 HAMi Chart 安装。发布镜像不识别本地配置的 hygon.resourcePrefix 与 tecorigin，导致 scheduler/plugin 重启；提取实际 device-config 并仅移除这两个字段，保存到持久 values，再 Helm upgrade 到 revision 2。
7. HAMi 软件共享：10 槽位、显存/算力 scaling 均为 1、hami-core、MIG none。没有保证宿主机其他 GPU 进程受到 HAMi 管理。
8. 两个 Python 测试 Pod 同时共享同一 UUID，各请求 2048MiB/20% cores。nvidia-smi 各显示 2048MiB；CUDA 64MiB 分配释放成功；3GiB 在 2GiB 配额下返回 OOM(2)。未做计算吞吐比例基准。测试 namespace 已清理。
9. 安装 WebUI Chart 快照及 Prometheus，单独装新版 DCGM；所有相关 Pod Ready。
10. 原始 DCGM 新指标有数据，旧名查询为空；增加带单位换算的 PrometheusRule：ratio→百分比、bytes→MiB、温度和功率别名。等待 Operator/挂载/reloader 同步后有数据。
11. 本机 SSH 隧道映射 WebUI NodePort。PowerShell 请求需 -NoProxy，否则 localhost 被代理至 Squid；后验证 HTML、JS/CSS、summary/nodes/gpus 和 4 类监控查询成功。
12. 源码中的 /api/v1/overview/inventory 在固定镜像未实现，返回 404；实际前端使用 /api/vgpu/v1/...，该路由正常。

## 配置、脚本与日志位置

服务器：

```text
/home/horde/k8s-setup/start.log                     原普通集群日志
/home/horde/k8s-setup/hami/runtime.log              工具包与 runtime 安装日志
/home/horde/k8s-setup/hami/cluster.log              GPU 集群启动日志
/home/horde/k8s-setup/hami/deploy.log               HAMi 初装日志
/home/horde/k8s-setup/hami/values.yaml              HAMi 持久配置
/home/horde/k8s-setup/hami/gpu-demo.yaml            双 Pod 验证示例
/home/horde/k8s-setup/hami/verify_cuda.py            CUDA 配额验证
/home/horde/k8s-setup/hami/docker-daemon.before-hami.json
/home/horde/k8s-setup/hami-webui/values.yaml         WebUI/Prometheus 配置
/home/horde/k8s-setup/hami-webui/dcgm-values.yaml    DCGM 配置
/home/horde/k8s-setup/hami-webui/dcgm-compat-rules.yaml
/home/horde/k8s-setup/hami-webui/deploy.log
/home/horde/k8s-setup/hami-webui/dcgm.log
```

长任务一般另有同名前缀 .exit 状态文件；后续 Helm upgrade 不一定写入旧日志。skill 的 assets/session/ 是保存时的配置副本；scripts/verify_cuda.py 与远端实测脚本相同。

## 浏览器访问和恢复

本机 URL：http://127.0.0.1:13000。
链路：本机回环端口 → SSH 10.86.82.101:22 → Minikube 节点 192.168.58.2:30170 → WebUI Service 3000。

保存时后台 SSH PID 26452（进程号仅为当时事实，不可用作日后 kill 的依据），错误日志位于本次工作目录 work/hami-webui-tunnel.log。隧道断开或 Windows 重启后重新连接，服务器重启后先启动 hami profile。

```powershell
.\scripts\connect-webui.ps1 -RemoteHost 10.86.82.101 -UserName horde -IdentityFile C:\Users\admin\.ssh\horde_k8s -CheckOnly
.\scripts\connect-webui.ps1 -RemoteHost 10.86.82.101 -UserName horde -IdentityFile C:\Users\admin\.ssh\horde_k8s
```

脚本动态查询当前 IP/端口；已有 13000 监听时拒绝覆盖，可复用原隧道或改 -LocalPort。

## 保存时验证结果

- hami 节点 Ready。
- HAMi scheduler/device plugin 各 2/2 Running。
- WebUI、Operator、kube-state-metrics、DCGM、Prometheus 均 Ready。
- summary：1 GPU、1 节点、10 槽位、32623MiB，未分配 HAMi 工作负载。
- HTTP 根页面、JS/CSS=200；GPU 型号与 UUID 正确。
- 通过 WebUI 查询的示例实时值：GPU 利用率 0%、显存约 771.5MiB、温度 48℃、功耗约 42.748W。它们是当时采样值，不是固定配置。
- 源仓库 git status 干净，未变更用户代码。
- 未安装 NVIDIA NIM；若日后安装模型服务，需要单独核对模型/GPU/显存/profile 兼容性，不能把 HAMi CUDA 验证当作 NIM 已兼容。

## 同日后续变更

以上是最初保存的状态。用户随后明确要求两个 16GB MIG + 两个不同 NIM LLM，并授权中断远程桌面。该延续工作已完成，当前模式为 MIG、两 NIM 服务已通过真实推理及独立 Key 验证，集群外层内存已增至 26GiB。当前配置、访问方式和限制见 [mig-nim.md](mig-nim.md)，不要将旧的软件共享状态当作现状。

## 2026-11-22 后续状态
用户要求暂停两个 NIM 并部署 Run:ai。当前 NIM replicas=0，模型和 Key 保留；Run:ai 3.0.26 已部署并通过真实登录、Connected 集群和 1/1 GPU 节点验证。最新状态及监控 Operator 改名注意事项见 [runai.md](runai.md)。


## GPU Harbor 第一版后台后续
用户要求的自研管理后台已部署并经真实浏览器、密钥授权及 NIM 普通/SSE 推理验证；最终两个 NIM 仍暂停。新入口与独立凭证、完整源码包、操作限制及验收过程见 [gpu-harbor.md](gpu-harbor.md)。
