> v0.4更新：[多节点与Docker NIM接入](../doc/multi-node-model-pool.md)现已支持。Docker资源池模式不要求先迁入K8s；本文固定两模型的限制仅指旧K8s适配器。

# 新 Ubuntu 机器部署：Kubernetes、HAMi 与 GPU Harbor

适用场景：新机器已经安装 NVIDIA 驱动、Docker、MIG 和 NIM，需要安装本项目。以下命令面向 **Ubuntu 24.04、x86_64、普通 sudo 用户、单机实验环境**。其他系统/架构不要直接执行。文档日期：2026-12-09。

## 先理解安装结果

GPU Harbor 是独立 FastAPI 应用，通过 kubectl 调用 Kubernetes；GPU 分配依赖集群中的 HAMi。它不是 HAMi 源码的一部分，也不是能自动识别任意 NIM 的通用控制台。

**当前版本有固定接入约定**：两个模型、单节点、1g.16gb MIG；详见本文“模型接入”。已有 Docker NIM 不会因为装了 Kubernetes 就自动转成 Pod。仅完成基础安装，可以登录后台；模型资源不符合约定时，实时总览会显示采集失败，模型控制不可用。这不是部署成功后的完整接管效果。

已有 MIG 和 NIM 继续保持原状。本文不重切 MIG、不停止 NIM、不重启 Docker、不安装 GPU Operator、不复制旧集群磁盘。HAMi 初始不选择任何节点运行 GPU 插件；确认 GPU 归属前不要启用它。同一 MIG 实例不能一边交给外部 Docker NIM，一边作为 Kubernetes 的空闲资源分配。

## 1. 检查环境

以下命令均在**新服务器**执行，不在旧 horde 服务器执行。普通用户需要能直接运行 Docker。

```bash
uname -m                         # 本文要求 x86_64
cat /etc/os-release
nvidia-smi
nvidia-smi -L                    # 记录已有 MIG，不修改
docker info >/dev/null
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
free -h
df -h /
```

若 Docker 需要 sudo，先按机器现有运维规范配置当前部署用户，再重新登录。不要因本指南安装 Ubuntu 的 docker.io：已有 Docker CE/containerd.io 时会发生包冲突。

## 2. 安装基础工具并获取私有仓库

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git python3 python3-venv gh

# GitHub 官方设备授权；不需要把密码或 Token 写入命令。
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git --hostname github.com

mkdir -p "$HOME/apps"
cd "$HOME/apps"
gh repo clone slayersong/gpu-harbor
cd gpu-harbor
```

若已有该目录，先检查现有文件，不重复克隆、不直接覆盖。私有仓库需要有访问权限的 GitHub 账号。

## 3. 安装 kubectl、Minikube、Helm

固定版本采用原实验环境版本：kubectl/Kubernetes v1.37.0、Minikube v1.39.0、Helm v3.19.0。已有这些工具或已有集群时先核对版本；不要直接覆盖现有安装、不要重新创建同名集群。必须能访问下面的官方下载地址；失败时修复下载条件，不关闭 TLS 校验。

仅在尚未安装这些工具的新机器上执行：

```bash
set -euo pipefail
INSTALL_TMP=$(mktemp -d)
cd "$INSTALL_TMP"

curl -fL --retry 3 -o kubectl https://dl.k8s.io/release/v1.37.0/bin/linux/amd64/kubectl
curl -fL --retry 3 -o kubectl.sha256 https://dl.k8s.io/release/v1.37.0/bin/linux/amd64/kubectl.sha256
echo "$(cat kubectl.sha256)  kubectl" | sha256sum --check
sudo install -m 0755 kubectl /usr/local/bin/kubectl

curl -fL --retry 3 -o minikube-linux-amd64 https://storage.googleapis.com/minikube/releases/v1.39.0/minikube-linux-amd64
curl -fL --retry 3 -o minikube-linux-amd64.sha256 https://storage.googleapis.com/minikube/releases/v1.39.0/minikube-linux-amd64.sha256
echo "$(cat minikube-linux-amd64.sha256)  minikube-linux-amd64" | sha256sum --check
sudo install -m 0755 minikube-linux-amd64 /usr/local/bin/minikube

curl -fL --retry 3 -O https://get.helm.sh/helm-v3.19.0-linux-amd64.tar.gz
curl -fL --retry 3 -O https://get.helm.sh/helm-v3.19.0-linux-amd64.tar.gz.sha256sum
sha256sum --check helm-v3.19.0-linux-amd64.tar.gz.sha256sum
tar -xzf helm-v3.19.0-linux-amd64.tar.gz
sudo install -m 0755 linux-amd64/helm /usr/local/bin/helm

kubectl version --client
minikube version
helm version --short
cd "$HOME/apps/gpu-harbor"
```

## 4. 创建单机 Kubernetes

Minikube 本身就是一种创建 Kubernetes 的工具，不需要再装另一套 kubeadm 集群。先查看已有集群，避免覆盖：

```bash
minikube profile list
kubectl config get-contexts
```

仅当不存在同名 `hami` profile/context 时创建。下面先建 **不暴露 GPU 的基础集群**，避免刚安装就注册现有 NIM 占用的设备；8GB 内存/4CPU 为示例，需要为原 NIM 留足主机内存：

```bash
minikube start -p hami \
  --driver=docker \
  --container-runtime=docker \
  --kubernetes-version=v1.37.0 \
  --cpus=4 --memory=8192

kubectl --context hami wait --for=condition=Ready nodes --all --timeout=180s
kubectl --context hami get nodes -o wide
kubectl --context hami create namespace nim-models \
  --dry-run=client -o yaml | kubectl --context hami apply -f -
```

这一步不会让 Kubernetes 获得 GPU。若需要启用 GPU 调度，应在确认 GPU 归属后另建 GPU 可见的 Minikube：启动参数需要 `--gpus=all`，宿主机需已有 NVIDIA Container Toolkit。**不要为修改参数删除现有 profile；不要对正在运行的集群直接重复执行来假定 GPU 一定生效。** 对全新、尚未创建的 GPU 集群，对应启动命令为：

```bash
# 二选一：如果已执行上面的基础创建命令，先停止在这里，不重复创建。
minikube start -p hami \
  --driver=docker --container-runtime=docker --gpus=all \
  --kubernetes-version=v1.37.0 --cpus=4 --memory=8192

docker exec hami nvidia-smi -L
```

已有 NIM 能使用 GPU 不代表嵌套的 Minikube 也能使用；`docker exec hami nvidia-smi -L` 要单独验证。本文不会执行官方教程中可能需要的 Docker 重启或全局 runtime 重配，以免中断既有 NIM。配置不满足时先完成维护安排。

## 5. 安装 HAMi，暂不接管 GPU

本阶段安装调度组件，GPU Device Plugin 用专属标签筛选节点，**不设置该标签**，因此不会启动 GPU 插件。不要直接执行不带 values 的默认安装。

```bash
cd "$HOME/apps/gpu-harbor"
helm repo add hami-charts https://project-hami.github.io/HAMi/
helm repo update
helm show chart hami-charts/hami --version 2.11.0

cat > /tmp/gpu-harbor-hami-staged.yaml <<'YAML'
devicePlugin:
  nvidiaNodeSelector:
    gpu: null
    gpu-harbor-managed: "true"
scheduler:
  replicas: 1
YAML

helm upgrade --install hami hami-charts/hami \
  --kube-context hami -n kube-system \
  --version 2.11.0 \
  -f /tmp/gpu-harbor-hami-staged.yaml \
  --wait --timeout 10m

kubectl --context hami -n kube-system get pods,daemonsets | grep hami
```

若仓库没有该 Chart 版本，应停止并核对上游发布，不偷偷换成 latest。原服务器使用过本地开发 Chart，不能保证远程仓库永远提供同名版本或相同扩展字段。

**GPU 插件尚未启用是此阶段的预期结果，不代表 GPU 调度已经可用。**

### 何时可以真正启用 HAMi

必须先确认：

1. Minikube 能看到目标 GPU/MIG。
2. 目标 MIG 已从外部 Docker NIM 释放，或为 Kubernetes 提供独立 GPU；不能让两个管理器重复分配。
3. 集群内没有同时管理同设备的原生 NVIDIA device plugin/GPU Operator 插件。新集群查看 `minikube -p hami addons list` 和 `kubectl --context hami get ds -A`，先确认来源和影响再停用冲突插件。
4. 按新硬件准备 MIG values：采用既有实例、节点运行模式为 MIG、准确的 GPU 型号和 profile 白名单。不要照搬旧机器 UUID，也不要将默认 hami-core 配置当成 MIG 配置。

只有满足以上条件后，才执行下列**维护阶段**命令。`/path/to/reviewed-mig-values.yaml` 是依据现场生成并审查的配置文件，不是本仓库已有文件：

```bash
helm upgrade hami hami-charts/hami \
  --kube-context hami -n kube-system --version 2.11.0 \
  -f /tmp/gpu-harbor-hami-staged.yaml \
  -f /path/to/reviewed-mig-values.yaml \
  --wait --timeout 10m

# 先核对渲染后的 nvidiaNodeSelector 仍是 gpu-harbor-managed=true。
kubectl --context hami -n kube-system get ds hami-device-plugin \
  -o jsonpath='{.spec.template.spec.nodeSelector}'

kubectl --context hami label node hami gpu-harbor-managed=true
kubectl --context hami -n kube-system rollout status ds/hami-device-plugin --timeout=180s
kubectl --context hami get node hami -o jsonpath='{.status.allocatable}'
```

不同 MIG 规格、更多 GPU 或多节点需要调整后台代码；当前版本不能只改 Helm 参数就变成通用 GPU 资源平台。

## 6. 安装 GPU Harbor 后台

基础集群和 `nim-models` namespace 建好后，可以先安装并登录。**仅对新部署执行**；已有服务不要重复运行安装脚本，否则可能切换到新空数据库。

```bash
cd "$HOME/apps/gpu-harbor"
bash scripts/install.sh
sudo systemctl status gpu-harbor.service --no-pager
curl --noproxy '*' -fsS http://127.0.0.1:18080/healthz
```

期望 healthz 返回 `status=ok`。这只证明后台进程正常，不证明模型接入、GPU 调度和推理可用。

新部署默认路径：

- 源码：`$HOME/apps/gpu-harbor`
- Python 环境：项目 `.venv/`，不复制旧机器 venv。
- 数据库/凭证：项目 `data/`，不得提交 Git。
- 服务：`gpu-harbor.service`，仅监听 `127.0.0.1:18080`。
- K8s context：`hami`；模型 namespace：`nim-models`。
- 上游凭证默认路径：`$HOME/k8s-setup/nim-mig/api-keys.json`。

全新安装使用 `admin/admin` 登录，页面会强制要求更改密码；新版不生成明文凭证文件。已有安装升级仍使用原密码，首次访问要求改密一次。忘记密码走 [SSH 恢复流程](../doc/admin-passwords.md)，不要删除数据库。

若使用其他 context/凭证路径，通过 `sudo systemctl edit gpu-harbor.service` 添加：

```ini
[Service]
Environment=KUBE_CONTEXT=hami
Environment=MODEL_NAMESPACE=nim-models
Environment=NIM_CREDENTIALS=/实际路径/api-keys.json
Environment=KUBECTL=/usr/local/bin/kubectl
```

然后 `sudo systemctl daemon-reload && sudo systemctl restart gpu-harbor.service`。后台以部署用户执行 kubectl，该用户必须有对应集群访问权限。

## 7. 模型接入：安装后必读

当前 `gpuconsole/cluster.py` 固定要求：

- `nim-models` 下存在 Deployment **和**同名 Service：`nim-qwen3-4b`、`nim-phi4-mini`，两个都需要，即使 replicas=0。
- 模型 Pod 标签分别为 `app: nim-qwen3-4b` / `app: nim-phi4-mini`。
- 每个 Service 是 NodePort，服务端口 `8080`，目标端口应指向能校验上游 Bearer Key 的模型入口。后台从节点 InternalIP 访问 NodePort。
- 模型 ID 分别为 `Qwen/Qwen3-4B-Instruct-2507`、`microsoft/Phi-4-mini-instruct`。
- 当前资源预检与页面按 `1g.16gb`、16032MiB 编写；分配操作写物理 GPU UUID 和 `nvidia.com/vgpu-mode: mig`。

检查命令：

```bash
kubectl --context hami -n nim-models get deploy,svc,pods -o wide
kubectl --context hami -n nim-models get deploy nim-qwen3-4b nim-phi4-mini
kubectl --context hami -n nim-models get svc nim-qwen3-4b nim-phi4-mini
```

上游凭证文件格式如下（这是格式示例，不能当有效 Key 使用；真实文件 chmod 600）：

```json
{
  "models": [
    {"service": "nim-qwen3-4b", "api_key": "替换成上游实际Key"},
    {"service": "nim-phi4-mini", "api_key": "替换成上游实际Key"}
  ]
}
```

**如果你的 NIM 是 Docker 容器，或模型是 Gemma/其他模型：基础安装完成后应停在这里。** 当前后台不能通过填写 Docker 地址完成接入。要么另行适配模型目录、外部端点和生命周期后端，要么在维护窗口把真实 NIM 服务迁入 Kubernetes，并按实际镜像、权重挂载、认证、MIG 和资源要求编写 Deployment/Service。本文没有用假 Deployment 冒充已经接管的 NIM，也不会自动复制旧机器的模型路径或启动第二份占用相同 MIG 的模型。

## 8. 从另一网段访问页面

新电脑需要能通过 SSH 到达新服务器（直连/VPN/已有跳板均可）。在你的电脑上执行，替换占位内容：

```bash
ssh -N -L 127.0.0.1:18741:127.0.0.1:18080 新用户名@新服务器IP
```

如需跳板：

```bash
ssh -J 跳板用户名@跳板IP -N \
  -L 127.0.0.1:18741:127.0.0.1:18080 新用户名@新服务器IP
```

浏览器打开 `http://127.0.0.1:18741`，保持 SSH 运行。若该电脑 18741 已被旧服务器隧道占用，改为 18742，并访问对应端口。`127.0.0.1` 指执行 SSH 的电脑，不是所有电脑通用的地址；无需开放公网 18080 或 K8s API。

## 9. 迁移数据与验收

仅安装新后台会生成默认 admin/admin 和空数据库，并要求首次改密。要保留旧用户、Key 授权、历史记录，需要从旧机器单独制作 SQLite 一致性备份，并在新后台停止期间恢复到它的 `CONSOLE_DATA`，保留正确所有者及 0600/0700 权限，然后启动服务。不要直接复制运行中 SQLite 的单个主文件，不在 GitHub 放数据库/凭证；旧机器完整 Key 丢失时，数据库摘要无法恢复明文 Key。

验收顺序：healthz 正常 → 登录正常 → 节点/GPU/模型总览无采集错误 → 真实 NIM ready → 创建客户端 Key → 真实推理成功 → 最后验证有维护授权的启停/分配操作。仅网页 HTTP 200 不代表全部完成。

排障：

```bash
sudo journalctl -u gpu-harbor.service -n 80 --no-pager
kubectl --context hami get nodes
kubectl --context hami -n nim-models get deploy,svc,pods
nvidia-smi -L
```

## 官方参考

- [Minikube NVIDIA GPU 配置](https://minikube.sigs.k8s.io/docs/tutorials/nvidia/)
- [HAMi Helm 安装](https://project-hami.io/docs/get-started/deploy-with-helm)
- [HAMi 官方文档](https://project-hami.io/docs/)

本文的安装命令已做语法与配置检查；未在你的新机器实际执行，不能视为新环境验收记录。
