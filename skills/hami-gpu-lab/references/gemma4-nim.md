# Gemma 4 26B A4B IT NIM：整卡实验

2026-12-04。用户明确要求下载并启动 `nvcr.io/nim/google/gemma-4-26b-a4b-it:2.1.6`；检查显存后，用户另行明确回复“允许临时取消 MIG，整卡启动 Gemma 4”。没有把之前的 MIG 授权直接沿用为此次取消分区授权。

## 镜像与硬件配置

- 官方镜像：`nvcr.io/nim/google/gemma-4-26b-a4b-it:2.1.6`。
- 实际镜像摘要：`sha256:46e28865e3c6a53bd1c73c66730ea247c5e3bb50716d48ab9c9b8892dcb1f24d`，本次 docker pull 成功。
- Docker 记录镜像解压大小约 26.66GB；模型权重仍在首次启动时另行下载，不能把镜像下载完成说成权重已经加载。
- 镜像 `/opt/nim/etc/default/model_manifest.yaml` 中 RTX PRO 4500 的 NVFP4 TP1 Profile：`c63ddaff4cd7307150315f24e11a9487bc223359d172cc4ee94862f7845c51c1`，标注最低显存 29.1GB。
- 同卡 BF16 Profile 要求 TP4，每设备至少 20GB；本机只有一张卡，因此本次采用 NVFP4 TP1。
- 原两个 1g.16gb MIG 每份 16032MiB，不满足所选官方 Profile。用户授权后才关闭 MIG，用整卡约 32623MiB 运行。

## 实际操作

远端目录：`/home/horde/k8s-setup/gemma4-nim`。

1. 检查无计算进程、两个旧 NIM 均 replicas=0，保存 GPU/CI/GI、原 HAMi device plugin 和 DCGM DaemonSet JSON、宿主机相关服务状态。
2. 使用 `hami.io/maintenance-paused=true` 临时 selector 暂停 kube-system/hami-device-plugin 与 hami-webui/hami-dcgm-dcgm-exporter。保留原声明和恢复所需 selector。
3. GPU exporter 停止后 fuser 仍发现 nvidia-persistenced 和 coroot-node-agent 设备句柄。确认进程所属服务，再暂时停止这两个服务；未杀未知进程、未停止 SSH。
4. 执行 `sudo nvidia-smi mig -i 0 -dci`、`-dgi`，再 `sudo nvidia-smi -i 0 -mig 0`，成功关闭 MIG。
5. 重新启动 nvidia-persistenced、coroot-node-agent、prometheus-nvidia-gpu-exporter；HAMi GPU 插件和 DCGM 维持暂停，以免原 MIG 管理器干扰本次整卡实验。
6. 容器使用默认 uid1000，而 horde 实际 uid1003。缓存 owner 设为 1000、组为 horde 的实际 gid，目录 2770，避免容器因缓存权限失败。
7. 独立 Docker 容器名 `nim-gemma4-26b`。服务器只绑定 `127.0.0.1:18084:8000`，本机 SSH 转发 `127.0.0.1:18744`；没有开放 LAN 入口。
8. API Key 单独存服务器 credentials.json / service.private.env（0600）和本机 outputs/gemma4-api-credentials.json（ACL 限当前用户），不进入 skill 或普通源码。

启动命令保存在 `run-gemma.sh`，公开副本见 assets/gemma4/run-gemma.sh。主要设置：显式上述 NVFP4 Profile、模型名称 google/gemma-4-26b-a4b-it、max_model_len4096、max_num_seqs1、max_num_batched_tokens4096、gpu_memory_utilization0.92、enforce_eager；容器内存上限20GiB、shm2GiB。

首次使用 2048 批次预算时，vLLM 检测到单个多模态输入需要2496tokens而退出。依据错误改为4096上下文/批次后重试，失败容器保留为 `nim-gemma4-26b-attempt1`，日志保存 startup-attempt1.log。没有通过强行跳过 Profile 显存检查来启动。

## 对原后台及交接信息的处理

- 原 GPU Harbor 继续运行，但它的模型目录仍只有 Qwen3 / Phi-4；本次 Gemma 是独立 Docker NIM，尚未接入该后台的模型启停或客户端 Key 授权。
- 原前端 GPU 徽标硬编码 MIG ENABLED，在整卡模式会误导。已将 static/app.js 改为依据实际 MIG 库存显示 MIG ENABLED / FULL GPU，服务器备份为 backups/harbor-app.before.js。该小改动使源码与最初 v0.1.0 的 SHA256SUMS 有一处预期差异；历史 ZIP 和旧交接快照仍是历史版本，不要宣称其自动包含此补丁。
- 服务器稳定交接入口前增加当前状态提示，并写入 `/home/horde/codex-handoff/gpu-lab/CURRENT_STATE.md`。11月快照的双 MIG 布局不再代表本次实验现场。

## 恢复双 MIG 时

只在用户要求结束整卡实验 / 恢复 MIG 后执行；不要为了读取 skill 自动恢复。

1. 先停止 Gemma，确认没有其他 GPU 工作负载；保存本次日志和凭证。
2. 盘点 GPU 设备句柄，按需暂时停止已确认的监控进程。若有桌面/其他应用占用，不擅自结束未知会话。
3. 对此卡启用 MIG：`sudo nvidia-smi -i 0 -mig 1`，再使用此卡已核实的 profile5 创建两个实例：`sudo nvidia-smi mig -i 0 -cgi 5,5 -C`。
4. 核对新 CI/GI 和 UUID。恢复后的 MIG UUID 会变化，不能使用先前两个 UUID 作为永久保证。
5. 使用 backups 中保存的原 nodeSelector 恢复两个 GPU DaemonSet，移除临时 maintenance selector；再验证 HAMi/监控就绪。
6. 原 Qwen/Phi 保持暂停，只有用户另行要求才启动。不要运行会重新生成 Key 的旧 prepare 脚本。

## 验证

不能凭 docker ps=running 宣称模型可用。服务器 validate-service.py 会等待 `/v1/health/ready`，检查无 Key / 有 Key 的模型接口，再发送真实中文对话，保存不含凭证的 validation.public.json。最终结果以该文件及服务实际状态为准。

本次最终已通过：readiness200、无Key401、有Key models200、真实中文 chat200，返回模型自我介绍。首次短请求耗时约4.66秒，不是吞吐基准；显存当时30137MiB，约29.4GiB。上下文4096，并发序列1。API文档 `/docs` 与 `/openapi.json` 以及本机隧道均实测200。

本机使用 `http://127.0.0.1:18744/v1`，模型 ID 为 `google/gemma-4-26b-a4b-it`。完整Key在单独凭证文件。容器保持运行供用户查看；MIG仍关闭，两个原 NIM 仍暂停。未设置宿主机重启后自动重建此实验，也未通过原 ComfyUI 两组 Key 为 Gemma 授权。
