# Ubuntu HAMi GPU 实验环境操作流程

下面包含本次从 SSH 到浏览器的完整有效操作与排障。按现场情况选择步骤，不盲跑。服务器参数和已验证版本见 session-record.md；配置实物见 ../assets/session/。

## 1. 接入与盘点

Windows 生成独立 Ed25519 密钥，用既有登录方式将 .pub 完整一行追加到目标用户 ~/.ssh/authorized_keys。目录权限 700、文件 600，不覆盖其他公钥。私钥留在客户端；如有口令，通过 agent 解锁，不询问私钥内容或密码。

```powershell
ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\horde_k8s"
ssh -i "$env:USERPROFILE\.ssh\horde_k8s" -o BatchMode=yes horde@10.86.82.101
```

服务器检查：

```bash
whoami
cat /etc/os-release
uname -m
sudo -n true
nvidia-smi
docker --version
docker ps
dpkg -l 'docker*' 'containerd*' runc
free -h
df -h /
command -v minikube kubectl helm nvidia-ctk
kubectl config get-contexts
```

Docker CE 使用 containerd.io，Ubuntu docker.io 依赖 containerd，两套不能混装。现有 Docker CE 正常时复用。必要时检查 apt-cache policy 和 apt-mark showhold；报错末尾 held packages 是通用提示。

读取用户源码及其祖先目录的 AGENTS.md。本次运维文件保存到 /home/horde/k8s-setup/，没有修改 HAMi 源码。Windows 向服务器传多行脚本时消除 CRLF，例如远端 `tr -d '\015' | bash -s`。SSH 走环境支持的网络权限流程，不通过换可执行文件路径绕过拒绝。

## 2. 准备 GPU 集群

本次先建了无 GPU 的普通 minikube profile，后停止并保留它，创建独立 hami profile。复现时可直接创建 GPU profile，无需重演普通集群步骤。

安装对应架构 Minikube；本次 amd64：

```bash
curl -fLO https://github.com/kubernetes/minikube/releases/latest/download/minikube-linux-amd64
sudo install -m 0755 minikube-linux-amd64 /usr/local/bin/minikube
minikube version
```

本次 Helm 来自 https://get.helm.sh/helm-v3.19.0-linux-amd64.tar.gz，解压安装 linux-amd64/helm 到 /usr/local/bin/helm。可靠复现应固定并验证所选下载版本，不要求一直用该旧版。

NVIDIA Container Toolkit 缺失时：

```bash
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey -o nvidia.asc
sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg nvidia.asc
curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
 | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
 | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit
```

先备份现有 /etc/docker/daemon.json，再用 nvidia-ctk 合并设置，不覆盖其他配置：

```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo sysctl net.core.bpf_jit_harden
```

Minikube 官方 GPU 路线要求 bpf_jit_harden=0；本次已是 0，未修改。盘点容器后安排 Docker 重启，本次先 `minikube stop -p minikube`，再 `sudo systemctl restart docker`。这不等于可随意重启其他服务器的业务。

```bash
minikube start -p hami --driver=docker --container-runtime=docker --gpus=all --cpus=4 --memory=8192
minikube addons disable nvidia-device-plugin -p hami
docker exec hami nvidia-smi -L
docker exec hami cat /etc/docker/daemon.json
kubectl --context hami get nodes
kubectl --context hami label node hami gpu=on --overwrite
```

Minikube 自动装的原生 NVIDIA 插件需停用，避免和 HAMi 重复注册。本次节点内部 Docker default-runtime=nvidia，宿主机只是增加 NVIDIA runtime，并未强制将其设为默认。

启动参数请求 4 CPU/8GiB，不据此推断节点上报资源或 GPU 硬隔离。本次 kubectl 从 ~/.minikube/cache/linux/amd64/v1.37.0/kubectl 安装到 /usr/local/bin/kubectl，使用时核对版本。

## 3. HAMi 部署、兼容修复与验证

本次用户仓库路径 /home/horde/mig_test/HAMi，Chart 在 charts/hami。镜像为发布版 projecthami/hami:v2.11.0，没有运行或重新编译目录中的本地二进制。

检查 hami-values.yaml：deviceSplitCount=10，deviceMemoryScaling=1，deviceCoreScaling=1，节点 operatingmode=hami-core，migstrategy=none，reportNodeCapacity=true。10 是共享槽位上限，不是十张物理卡，也不是固定每份 3.2GB。未纳入 HAMi 的宿主机桌面进程不自动受配额管理。

```bash
helm lint /home/horde/mig_test/HAMi/charts/hami -f /home/horde/k8s-setup/hami/values.yaml
helm upgrade --install hami /home/horde/mig_test/HAMi/charts/hami --kube-context hami \
 -n kube-system -f /home/horde/k8s-setup/hami/values.yaml --wait --timeout 8m
```

首次失败原因：本地 Chart 比镜像新，日志报告 `hygon.resourcePrefix`、顶层 `tecorigin` 不受支持。读取 hami-scheduler-device ConfigMap 的 device-config.yaml，解析后只移除这两个字段，保留其他配置。将完整修正内容保存到 values 的 device-config.content。

本次先替换实际 ConfigMap 并 rollout restart 让初装完成，再以持久 values 做第二次 Helm upgrade，最终 revision=2。复现时直接用匹配版本或已核对的配置，不必重演失败。不要无条件为新版镜像删除这两个字段。跨版本升级时审查完整 content 替换，防止吞掉新版默认配置。

验证使用 gpu-demo.yaml：两副本、每个 gpu=1、gpumem=2048、gpucores=20，Python 容器保持运行：

```bash
kubectl --context hami create namespace hami-demo
kubectl --context hami apply -f gpu-demo.yaml
kubectl --context hami -n hami-demo rollout status deployment/hami-gpu-demo --timeout=120s
kubectl --context hami -n hami-demo exec <pod> -- nvidia-smi --query-gpu=uuid,memory.total --format=csv
kubectl --context hami -n hami-demo exec -i <pod> -- python - < verify_cuda.py
```

两个 Pod 分别验证同一 UUID、可见 2048MiB、CUDA 初始化、64MiB 分配/释放成功、3GiB 分配失败且返回 OOM(2)。verify_cuda.py 是本次实际跑过的验证脚本。未测试持续计算负载下 20% 的吞吐限制，不扩大测试结论。

验证完成删除本次创建的 hami-demo namespace。默认退出宽限期可能导致 30 秒等待超时，再次查询即可；不要为加速而强删其他资源或 finalizer。

## 4. WebUI / Prometheus / DCGM

本次 Helm 仓库最新打包 Chart 是 1.3.0；使用官方 Git 快照中的 2.0.0 Chart 和已发布且固定 digest 的 v2 镜像。不要把它说成仓库发布版 2.0.0 Chart。固定源码提交：

```bash
git clone https://github.com/Project-HAMi/HAMi-WebUI.git /home/horde/k8s-setup/hami-webui/src
git -C /home/horde/k8s-setup/hami-webui/src checkout 19a0f955a652ba7f7e4af5a9315686829e884328
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add gpu-helm-charts https://nvidia.github.io/dcgm-exporter/helm-charts
helm dependency build /home/horde/k8s-setup/hami-webui/src/charts/hami-webui
```

检查 webui-values.yaml 和 dcgm-values.yaml 后：

```bash
helm upgrade --install hami-webui /home/horde/k8s-setup/hami-webui/src/charts/hami-webui \
 --kube-context hami -n hami-webui --create-namespace \
 -f /home/horde/k8s-setup/hami-webui/values.yaml --wait --timeout 8m
helm upgrade --install hami-dcgm gpu-helm-charts/dcgm-exporter --version 4.9.0 \
 --kube-context hami -n hami-webui -f /home/horde/k8s-setup/hami-webui/dcgm-values.yaml --wait --timeout 5m
```

启用 kube-prometheus-stack 62.6.0、CRDs、Operator；Prometheus retention=2d，未配置持久卷，重建后历史数据可能丢失。未安装 Grafana 或 Alertmanager。Chart 旧版 DCGM 依赖关闭，单独装 4.9.0 支持本次 Blackwell。

ServiceMonitor 的 jobRelease=hami-webui-prometheus 与 Prometheus selector 一致。HAMi 监控抓取 kube-system，honorLabels=true 保留原工作负载标签。

新 DCGM 指标抓取正常，但旧查询为空。本次添加 dcgm-compat-rules.yaml：ratio×100 转百分比；FB_USED_BYTES/FB_FREE_BYTES÷1048576 转 MiB；GPU_TEMP_CELSIUS→GPU_TEMP；BOARD_POWER_WATTS→POWER_USAGE。内存温度和风扇指标只在原数据存在时有结果，不伪造 0。

```bash
kubectl --context hami apply -f /home/horde/k8s-setup/hami-webui/dcgm-compat-rules.yaml
```

PrometheusRule 的 release=hami-webui 匹配 ruleSelector。同步可能约一分钟；检查 rules API、config-reloader 日志和实际查询。已原生兼容新指标的 WebUI 不一定需要该映射；添加前检查同名指标以避免冲突。

## 5. SSH 隧道和浏览器验证

查询当前 Minikube IP 和 Service 的 nodePort，不假定固定：

```bash
minikube -p hami ip
kubectl --context hami -n hami-webui get service hami-webui -o json
```

本次是 192.168.58.2:30170，Windows 本机监听 127.0.0.1:13000：

```powershell
ssh -N -i C:\Users\admin\.ssh\horde_k8s -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:13000:192.168.58.2:30170 horde@10.86.82.101
```

浏览器访问 http://127.0.0.1:13000。本次用 Start-Process -WindowStyle Hidden 后台启动；隧道进程退出或电脑重启后需重新连接。脚本 connect-webui.ps1 为前台版本，保持窗口即可；支持 -CheckOnly，不终止任何现有进程。

没有放行宿主机公网端口或关闭防火墙。NodePort 本身仍可能在集群可达网络暴露，不能把本机隧道描述成所有网络入口的认证。

逐项检查 HTML、其实际 JS/CSS 和下面的 POST API（JSON body）：

- /api/vgpu/v1/summary，body={}。
- /api/vgpu/v1/nodes，body={}。
- /api/vgpu/v1/gpus，body={}。
- /api/vgpu/v1/monitor/query/instant-vector，body={"query":"DCGM_FI_DEV_FB_USED"}。

本次源码已有 /api/v1/overview/inventory，但固定镜像返回 404，实际前端采用上述旧路由，不能据单一路由推断服务坏了。

PowerShell 7 的本机 HTTP 检查使用 -NoProxy。漏用时环境代理会把 localhost 请求发到 Squid 并返回 connection refused，不等于隧道故障。Windows PowerShell 5.1 可用 curl.exe --noproxy "*" 进行同类验证。

最后 `minikube profile hami`、`kubectl config use-context hami`。未配置开机自启；服务器重启后先 `minikube start -p hami` 确认 Ready，再恢复客户端隧道。

## 6. 日志与恢复原则

长任务可在服务器 nohup 到独立 .log，并在结束写 .exit，分次查询。不把本地 SSH 等待超时当成远端命令失败；复用日志名时避免旧 exit 文件误导。

排障链：SSH→Docker→节点 GPU→插件注册→HAMi→工作负载→Service→隧道→WebUI API→Prometheus targets→原始指标→规则→图表时间范围。

所有集群变更显式指定 context。不运行 minikube delete、不卸载现有运行时、不重置 GPU 来快速修复。新扩大网络范围或影响业务时，先说明具体影响。

## 官方参考

- https://minikube.sigs.k8s.io/docs/tutorials/nvidia/
- https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html
- https://docs.docker.com/engine/install/ubuntu/
- https://project-hami.io/docs/get-started/deploy-with-helm
- https://github.com/Project-HAMi/HAMi-WebUI
- https://github.com/NVIDIA/dcgm-exporter

变更版本前重新查阅官方文档和 Chart values；本次记录的版本不是未来升级建议。
