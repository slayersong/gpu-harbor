# 双 MIG 实例与双 NIM 模型服务

2026-11-21 的延续操作记录；完成状态以末尾检查记录和服务器实际状态为准。没有将 API Key、NGC/HF 凭据或 Kubernetes Secret 内容收录到 skill。

## 用户目标与授权

用户明确要求把 RTX PRO 4500 Blackwell Server Edition 切成两个 16GB MIG，各运行不同 LLM，通过 NVIDIA NIM 提供独立 API Key。现场仍有 Xorg、GNOME、DCV 使用 GPU，已向用户说明桌面中断，用户明确回复“允许中断桌面，继续切换 MIG”。SSH 保留。后续不得把此次授权推广到其他服务器。

## 已完成的硬件操作

1. 只读执行 `nvidia-smi mig -lgip`，确认本卡 profile ID=5 是 `1g.16gb`，最多两个，每份约 15.66GiB。不要套用 A100 等其他卡的 profile ID。
2. 在 `/home/horde/k8s-setup/nim-mig/backups` 保存旧 HAMi/WebUI values、节点状态、GPU 状态、两个 GPU DaemonSet 的声明。
3. 临时在 HAMi device plugin 和 DCGM DaemonSet 增加一个没有匹配节点的 selector `hami.io/maintenance-paused=true`，等待对应 Pod 删除。
4. 按用户授权停止 gdm、dcvserver、dcvsessionlauncher，以及 GPU exporter。未终止 SSH、未重启服务器、未重装驱动。
5. `sudo nvidia-smi -i 0 -mig 1` 成功。
6. `sudo nvidia-smi mig -i 0 -cgi 5,5 -C` 创建两个 GI/CI。查询实例列表需要 sudo，普通用户的 Insufficient Permissions 不代表创建失败，不能因此重复创建。
7. 此次 MIG UUID 分别为 MIG-262ed78c-beb8-57c2-b6b0-c9b539e98bbc 和 MIG-038a4a95-e3fc-5dd6-b01c-e1d0a6df5bf8。UUID 不是永久标识，重建后重新查询。

## HAMi 切换

新配置：`/home/horde/k8s-setup/nim-mig/hami-values.mig.yaml`。

- 节点 operatingmode=mig，deviceSplitCount=2。
- migProfileAllowlist 只允许当前 RTX PRO 4500 的 1g.16gb；实际名称从 nvidia-smi/NVML 得到。
- adoptExistingMIGInstances=true，用于让 HAMi 接管本次预建的两个实例。仅在用户将这些实例交给 HAMi 管理且没有其他管理器时使用。
- 更新既有完整 device-config.content 中相应 nvidia 字段，不能只改 Chart 顶层 defaults，因为 content 会覆盖它们。
- monitor.migInstanceAccess=true。
- Helm upgrade 后删除临时 maintenance selector；否则 Helm 的三方合并可能保留临时增加的字段，DaemonSet 不会自动恢复。
- 恢复 DCGM 和宿主机 GPU exporter，桌面服务保持停止。

HAMi 日志已确认：mode=mig、count=2、每份 memoryMB=16032/core=50，placements 是 start=0/size=3 和 start=3/size=3。

注意：这里使用 HAMi Dynamic MIG 管理硬件实例。Pod 结束时 HAMi 可能回收 CI/GI，不应再运行其他 MIG 布局管理器来抢占同一 GPU。显存与算力 scaling 在此模式不生效。

## 模型与镜像

采用官方公开 model-free NIM 镜像 `nvcr.io/nim/nvidia/vllm-model-free-nim:2.1.6`；这仍是 NVIDIA NIM，通过其 vLLM 后端加载自选公开模型。不能将普通 vllm/vllm-openai 镜像冒称 NIM。

已下载并固定两份权重：

- Qwen/Qwen3-4B-Instruct-2507，revision cdbee75f17c01a7cc42f958dc650907174af0554，三个权重分片实际合计 8044982000 bytes。通用多语言指令模型，4B，Apache-2.0；原生非思考模式。
- microsoft/Phi-4-mini-instruct，revision cfbefacb99257ffa30c83adab238a50856ac3083，两个权重分片实际合计 7672066216 bytes。3.8B，MIT，训练强调高质量推理密集数据。

二者理论长上下文不是本次可用上下文；本次计划均限制为 4096 tokens、并发 2，以适配每份 16GB。模型能力差异用相同提示实测，不承诺某模型必然在某语言或任务胜出。

实际配置中二者均为 bfloat16；架构分别是 Qwen3ForCausalLM 与 Phi3ForCausalLM，原生 max_position_embeddings 分别为 262144 和 131072。模型索引 metadata.total_size 不是可靠的最终下载文件字节总数，本次 Qwen 该字段与分片文件和不同；已逐个对照官方 HEAD 的 x-linked-size，全部匹配。不要只用 metadata 总数不等就断言权重损坏。

官方 NIM 镜像内版本已核对：PyTorch 2.13.0+cu130、vLLM 0.32.0、Transformers 5.19.0。已在单个 MIG 中实测 torch.cuda.device_count()=1、16032MiB、CUDA 张量求和成功。NIM 运行用户为 uid=1000/gid=0，节点缓存目录需给该用户写权限，不能让默认 root 创建的 hostPath 阻止启动。

## 外层 Minikube 内存限额

不能只看 kubectl get nodes 上报的宿主机内存。实际 `docker inspect hami` 的 HostConfig.Memory 最初仍为 8589934592（8GiB），节点 cgroup memory.current 接近该上限，导致 26.7GB 镜像导入异常缓慢，双 NIM 也会受此上限约束。已执行 `docker update --memory=26g --memory-swap=26g hami`，并备份、更新 `~/.minikube/profiles/hami/config.json` 的 Memory=26624MiB。宿主机约 31GiB，保留约 5GiB 给宿主机；其他环境按实际内存分配，不照抄 26g。

在导入大镜像和部署多模型之前检查外层 cgroup 内存，是此流程的前置项；不要等节点报告可调度之后才检查。docker save/load 在嵌套 Docker 中还会产生较大的临时磁盘占用，需确保镜像、模型副本和导入临时文件均有空间。

Hugging Face 公共元信息 API 遇到 429，但官方 resolve 文件接口正常。通过 model.safetensors.index.json 取得分片列表、响应 X-Repo-Commit 固定版本，然后下载必要 config/tokenizer/权重文件。没有获取用户 token，也没有下载执行模型仓库中的 Python 代码。

公开 NIM 2.0.10 之后的部分容器与模型允许 keyless 获取；不能笼统要求用户提供 NGC Key。若实际容器/模型 gated，才要求用户在服务器安全配置必要凭据，不能把本地生成的调用 Key 当作 NGC 下载凭据。

## 部署与鉴权文件

服务器目录 `/home/horde/k8s-setup/nim-mig/`：

- download-models.py、models.log/.exit：模型下载程序和结果。
- model-metadata.json：源仓库及固定版本。
- pull-nim.sh、pull-nim.log/.exit：官方镜像下载。
- provision.sh、provision.log/.exit：复制模型到节点 /data/nim-models、导入镜像、apply workloads。
- prepare-deployment.py：生成 namespace=nim-models 的两个 Deployment、Service 和两个独立随机 Key；该脚本会创建新 Key，恢复既有服务时不能盲目重跑。
- deployments.yaml：不含密钥明文的部署声明。
- api-keys.json：权限 0600 的真实凭据，仅在用户要求交付时安全获取，不复制进 skill。

每个模型各一个 Pod（NIM + nginx 网关），申请 nvidia.com/gpu=1、gpumem=16032、annotation nvidia.com/vgpu-mode=mig。网关只允许 models/chat completions/completions，并以 Bearer Key 鉴权；内部 vLLM 也设置对应 Key。Key 以 Kubernetes Secret 注入，不写入公开 Deployment 或进度消息。

不依赖服务“启动成功”判断鉴权。必须验证无 Key 401、错误 Key 401、另一个模型 Key 401、正确 Key 可列模型和生成回答，同时不通过公开网关暴露无鉴权的其他推理路由。NodePort 广告入口是网关，不是 NIM 原始端口。

## 最终验收：已完成

- 两 Deployment 各一个 Pod，NIM + 网关均 2/2 Running，最终 Pod 无重启。
- Qwen 分配 MIG-038a4a95-e3fc-5dd6-b01c-e1d0a6df5bf8；Phi 分配 MIG-262ed78c-beb8-57c2-b6b0-c9b539e98bbc。每份 16032MiB、42 SM；UUID 重建后需重查。
- 官方镜像 digest：sha256:b2294941bdfc48c16224e587b90dadeebbfc831745656d1ee5d67d28197b5265。
- 两个模型均成功完成中文 17×23 问答，答案 391；均生成英文递归解释。本机交付脚本再次通过两模型回答 2+2 的端到端测试。
- 每个服务的 no-key、wrong-key、other-model-key 均 401，own-key=200；其他 /invocations 路由为 404。两个 Key 没有共享权限。
- 最终配置：BF16 权重，max_model_len=4096、max_num_seqs=2、gpu_memory_utilization=0.85、TP/PP=1/1、enforce_eager。每份约使用 13.6–13.7GiB 含模型及运行缓存；没有做吞吐/高并发/长期稳定性基准。
- WebUI 已显示 mode=mig、vgpuUsed=2/2、coreUsed=100/100、memoryUsed=32064MiB。这个 memoryUsed 是 HAMi 分配记账，与 nvidia-smi 的即时显存使用不完全相同。
- Qwen NodePort=31511，Phi NodePort=30108；当前节点 IP=192.168.58.2。本机 SSH 隧道分别映射 18001、18002，base URL 为 http://127.0.0.1:18001/v1 与 http://127.0.0.1:18002/v1。
- 本机凭据单独交付为 outputs/nim-api-credentials.json，并限制为当前 Windows 用户可读；文件不进入 skill。调用示例为 outputs/call-nim.py。恢复客户端隧道使用 scripts/connect-model-apis.ps1，已通过 -CheckOnly 测试。
- canonical /home/horde/k8s-setup/hami/values.yaml 已同步为当前 MIG 配置，原软件共享配置保留在 backups，避免下次 Helm 运维误切回旧模式。

配置、脚本、镜像与模型版本、验证结果保存在 [../assets/mig-nim/](../assets/mig-nim/)；这里没有真实 Key。validation.json 中的耗时是功能测试样本，Qwen 第一请求包含约 28 秒冷启动准备，不能据此对比模型速度。

### 最后两项启动修复

1. 长 Bearer Key 使 nginx 默认 map 哈希桶报错。已在 http 段设置 map_hash_bucket_size=128，保留原 Key；因为 Secret 使用 subPath 挂载，修改后需要重建 Pod 才载入新配置。
2. 最初 docker cp 返回成功，但实际节点模型目录为空。已暂停两个新 Deployment，用 `tar -C "$root/models" -cf - . | docker exec -i hami tar -C /data/nim-models -xf -` 重新传输，再逐个 stat 校验所有分片字节数，全部匹配后才恢复两个服务。后续不能仅以复制命令退出码判断挂载数据完整；用实际文件和应用用户视角检查。

两个模型是通过官方 NVIDIA NIM model-free 容器加载的不同模型，不是把普通 vLLM 镜像改名。当前仅验证文本 chat/completions、models 入口，未配置或验收工具调用、图像输入及原生长上下文。

MIG 布局及模式在此代 GPU 上不能假设重启后仍存在。本次未配置开机自动恢复；在明确配置和测试恢复前，告知用户服务器重启需要先恢复 MIG，再启动 GPU 集群/服务，且桌面服务重新启动可能重新占用 GPU。

官方参考：

- https://docs.nvidia.com/datacenter/tesla/mig-user-guide/latest/getting-started-with-mig.html
- https://project-hami.io/docs/userguide/nvidia-device/dynamic-mig-support
- https://docs.nvidia.com/nim/large-language-models/latest/deployment/model-free-nim.html
- https://docs.nvidia.com/nim/large-language-models/latest/get-started/prerequisites.html
- https://docs.vllm.ai/en/latest/usage/security/

## 2026-11-22 后续状态
用户要求暂停两个 NIM 并部署 Run:ai。当前 NIM replicas=0，模型和 Key 保留；Run:ai 3.0.26 已部署并通过真实登录、Connected 集群和 1/1 GPU 节点验证。最新状态及监控 Operator 改名注意事项见 [runai.md](runai.md)。
