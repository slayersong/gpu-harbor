# horde 部署配置与 GPU 依赖

这是对 horde 现场的核查记录。恢复前用下方命令核对状态，部署命令和完整 Helm 配置入口见 [runbook.md](runbook.md)。环境值适用于这台实验机。

## 服务与入口

| 组件 | 运行方式 | 当前入口或状态 |
| --- | --- | --- |
| Kubernetes | Minikube profile 和 kubectl context 均为 `hami`。Docker driver 和 Docker runtime，单个控制平面节点，Kubernetes v1.37.0。 | 节点 Ready，API ready。profile 配置为 4 vCPU、26624 MiB 内存、20000 MiB 磁盘和 `GPUs=all`。另一个名为 `minikube` 的 profile 已停止。 |
| GPU Harbor | 宿主机 systemd `gpu-harbor.service`，已启用。应用目录 `/home/horde/k8s-setup/gpu-console/app`，独立虚拟环境在同级 `venv`，数据目录为同级 `data`。 | 宿主机 `127.0.0.1:18080`，Windows SSH 转发使用本机 `127.0.0.1:18741`。管理服务使用 `KUBE_CONTEXT=hami` 查询集群。 |
| Kino 视频 API | 宿主机 systemd `gpu-harbor-video-ingress.service`，已启用。HTTPS 入口转发视频任务接口给 GPU Harbor。 | 服务器内网 `https://10.86.82.101:8181`。使用发放的服务证书验证入口，使用具备 H3 视频生成权限的 Harbor API Key。 |
| ComfyUI/H3 | 宿主机 Docker 容器 `comfyui-horde`，镜像 `local/comfyui-horde:toolchain`，按设备 UUID 绑定一张宿主机 GPU。 | 容器监听 8188，宿主机仅发布 `127.0.0.1:8188`。需要从个人电脑直接打开 ComfyUI 时，可另设本机 8188 的 SSH 转发。 |
| Gemma 4 NIM | 宿主机 Docker 容器 `nim-gemma4-26b`，镜像 `nvcr.io/nim/google/gemma-4-26b-a4b-it:2.1.6`。 | 当前已停止，整卡使用路径。恢复步骤见 [gemma4-nim.md](gemma4-nim.md)。 |
| Kubernetes NIM | `nim-models` 下的 `nim-phi4-mini` 和 `nim-qwen3-4b` 两个 Deployment。 | 两者均为 0 副本。NIM 容器仍声明 `nvidia.com/gpu: 1` 和 `nvidia.com/gpumem: "16032"`。 |

## 配置与恢复来源

- 集群和 NVIDIA Container Toolkit 的安装流程见 [runbook.md](runbook.md)，Helm values 和兼容规则保存在 [assets/session](../assets/session/)。用本页的 profile 参数作为复核目标。旧 runbook 中的 8192 MiB 是初次创建时的值。
- 已部署的 Helm release 包括 `hami`（`kube-system`，chart 2.11.0）、`hami-webui`（chart 2.0.0）和 `hami-dcgm`（DCGM exporter 4.9.0），另有 `runai-backend` 与 `runai-cluster`（chart 3.0.26）。Run:ai 的 GPU fractioning DaemonSet 当前也没有实例。相关安装记录见 [runai.md](runai.md)。
- GPU Harbor systemd 模板见仓库的 [deploy/gpu-harbor.service](../../../deploy/gpu-harbor.service)。回环转发使用 [connect-gpu-harbor.ps1](../scripts/connect-gpu-harbor.ps1)，复用已授权的 SSH 配置。GPU Harbor 的管理员登录、Kino 视频 API Key 和 SSH 登录分别管理。
- Kino 调用流程见 [Kino 视频 API](../../../doc/kino-video-api.md)。Harbor 队列将任务交给 `http://127.0.0.1:8188` 上的 ComfyUI。工作流配置是 Harbor 数据目录的 `video-h3.json`。恢复 HTTPS 入口时核对服务器现有 systemd unit 的 bind 和 TLS 配置；从受控备份还原证书、工作流及运行数据。
- ComfyUI 工作目录是 `/home/horde/mig_test/ComfyUI-server`，复用 `/home/horde/mig_test/comfyui/models`。两处目录以同路径挂载进容器。启动命令为 `.venv/bin/python main.py --listen 0.0.0.0 --port 8188`，容器发布端口仍绑定宿主机回环地址。当前 Docker restart policy 为 `no`，宿主机重启后要检查容器状态，再按授权通过 Harbor 或 Docker 启动。
- 随版本维护 systemd 模板、Helm values 和部署说明。迁移时从受控位置取得 host-specific TLS 私钥、kubeconfig、NIM 凭证、数据库、模型权重和工作流数据。成片单独存放。

## 当前还需要 HAMi 吗

- **只用 GPU Harbor、Kino 视频和 Docker NIM**：GPU 工作负载可走宿主机 Docker。ComfyUI 绕过 Kubernetes 分配 GPU。当前一张 NVIDIA RTX PRO 4500 Blackwell Server Edition（32623 MiB），MIG 为 Disabled。共享前先检查整卡占用和运行中的视频任务。
- **要恢复现有 Kubernetes NIM 的显存配额**：保留 HAMi 或先迁移这两个 Deployment 的 GPU 资源声明。当前 HAMi 调度器在运行，但 `hami-device-plugin` 与 DCGM DaemonSet 的 selector 都包含 `gpu=on,hami.io/maintenance-paused=true`，节点只有 `gpu=on`，两者期望实例数为 0。节点上报 `nvidia.com/gpu=0`，现状不足以启动这两个 NIM Pod。节点残留的 `gpumem` 或 `gpucores` 字段不能作为 GPU 可调度的依据。
- **Kubernetes 内只需整卡调度**：可以规划迁移到原生 NVIDIA device plugin，改为只申请整卡资源，并验证节点可分配量、Pod Ready 和实际推理，再决定是否卸载 HAMi。不要让两个 device plugin 同时注册同名 GPU 资源。保留或停用 HAMi 与是否保留 Kubernetes 是两个独立决策，Harbor 的集群视图仍使用该 context。

## 只读复核

```bash
minikube profile list
kubectl --context hami get --raw=/readyz
kubectl --context hami get nodes
kubectl --context hami describe node hami
kubectl --context hami -n kube-system get deploy hami-scheduler
kubectl --context hami -n kube-system get ds hami-device-plugin -o wide
kubectl --context hami -n nim-models get deploy,pod
helm --kube-context hami list -A
nvidia-smi
systemctl is-active gpu-harbor.service gpu-harbor-video-ingress.service
docker ps --filter name=comfyui-horde --filter name=nim-gemma4-26b
curl -fsS -o /dev/null -w 'Harbor HTTP %{http_code}\n' http://127.0.0.1:18080/
curl -fsS -o /dev/null -w 'ComfyUI HTTP %{http_code}\n' http://127.0.0.1:8188/system_stats
```
