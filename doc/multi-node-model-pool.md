# 多节点、Docker NIM 与模型副本资源池（v0.4.1）

> 暂停资源语义已更新：停止模型释放配额、保留设备绑定，恢复前重新检查。详见 [资源配额与实际显存](resource-allocation.md)。

## 现在如何使用

一个 GPU Harbor 管理多台 Ubuntu GPU 服务器。每台服务器运行一个**普通用户、按请求启动的 node worker**；后台本机使用子进程，远端通过 SSH 加密的标准输入/输出协议连接。没有新增公开的 agent HTTP 端口，也不将 Docker socket 或 root MIG socket 暴露到网络。

- **服务器节点**：查看每个节点的连接、GPU、模型容器、主机内存；离线节点显示最后已知信息，不能执行变更。
- **GPU 资源池**：逐节点展示全部整卡和既有 MIG，可多选多张卡，分别切割/重建、释放实例或恢复整卡。
- **模型与副本**：一个模型别名对应多个 Docker NIM 副本。每个副本绑定一个整卡或一个 MIG 实例，允许分布在不同卡、不同节点。
- **统一 Key**：ComfyUI 使用后台网关地址、逻辑模型别名和自己的 Key。网关选择已就绪且在途请求较少的副本，相同时轮转，支持普通和 SSE 响应。

这不是跨卡拼接显存，也不自动把一个 NIM 进程变成多卡张量并行。模板需已验证模型/推理引擎与目标 GPU、整卡或 MIG 类型兼容。现有 K8s Qwen/Phi 的接口与旧 Key 保留；新 Docker 资源池不要求节点加入同一个 K8s 集群。

## 1. 每个节点安装 worker

前置：Ubuntu x86_64/Python 3.11+，已有 NVIDIA 驱动、Docker 和 NIM。部署用户已能使用 Docker；Docker 组本身具有很高的主机权限，应使用专用可信账号。worker 只提供固定协议操作，不提供 shell、Docker exec、镜像拉取、删除卷或任意创建参数接口。

将本项目放到每个节点（例如 `~/apps/gpu-harbor`）后，以部署/SSH 用户执行：

```bash
cd "$HOME/apps/gpu-harbor"
bash scripts/install-node-worker.sh
```

它只安装普通可执行脚本和只读 GPU 发现库，没有 setuid、没有常驻 root 服务，不会启停已有容器：

```text
/usr/local/libexec/gpu-harbor-node.py       普通用户worker
/usr/local/libexec/gpu-harbor-discovery.py  只读发现库
~/.config/gpu-harbor/node.json             本节点的容器/模板允许清单
~/.local/share/gpu-harbor-node/            该节点新建副本记录与操作锁
```

后台本机的 worker 状态自动放在 `CONSOLE_DATA/node-state/`，适配现有 systemd 的 ProtectHome/ReadWritePaths。远端 SSH worker 使用远端用户自己的状态目录。

需要在该节点切割硬件时，另行安装 [受限 MIG 组件](multi-gpu-mig.md) 并设置维护策略；只查询或使用已存在的 MIG 运行模型副本，不必先允许硬件变更。更新 worker 后需重跑安装脚本；只 `git pull` 不会更新 `/usr/local/libexec` 的副本。

## 2. 登记已有 Docker NIM

在**每个节点**编辑自己的配置，权限为 0600，所有者为该部署用户或 root，不可由其他用户写入：

```bash
mkdir -p "$HOME/.config/gpu-harbor"
chmod 700 "$HOME/.config/gpu-harbor"
editor "$HOME/.config/gpu-harbor/node.json"
chmod 600 "$HOME/.config/gpu-harbor/node.json"
```

示例（容器名、模型 ID、端口、GPU 型号和路径必须按现场修改）：

```json
{
  "services": {
    "my-nim": {
      "name": "我的 NIM 副本 1",
      "container": "existing-nim-container",
      "alias": "my-model",
      "served_name": "org/actual-model-id",
      "port": 18084,
      "api_key_file": "/home/worker/private/nim-key.json",
      "api_key_field": "api_key",
      "allow_start": true,
      "allow_stop": true
    }
  },
  "templates": {
    "my-nim-template": {
      "name": "我的 NIM 副本模板",
      "container": "existing-nim-container",
      "alias": "my-model",
      "served_name": "org/actual-model-id",
      "container_port": 8000,
      "api_key_file": "/home/worker/private/nim-key.json",
      "api_key_field": "api_key",
      "allow_create": true,
      "min_memory_mib": 15000,
      "resource_kinds": ["gpu", "mig"],
      "gpu_products": ["NVIDIA 现场已验证的完整显卡名称"],
      "auto_profile": true
    }
  }
}
```

- `services` 接入已经存在的容器；不会重建该容器或改变其 GPU。缺省 `allow_start/allow_stop` 均为 false。
- `templates` 允许从已有容器创建副本；缺省 `allow_create=false`。模板可以来自停止的容器，镜像/权重挂载必须已在该节点准备好。
- 同一模型的副本使用相同 `alias` 和 `served_name`；别名仅限小写字母开头及字母、数字、短横线，最长48字符。别名相同但上游模型 ID 不同会禁止路由。
- `port` 是 NIM 在该节点回环地址的宿主端口；worker 在本机访问它，后台不直接访问远端端口。
- 上游 Key 留在节点私密文件中（0600），不回传给页面或后台。文件可为纯文本，或 JSON（默认字段 `api_key`）；无鉴权的受信任本机模型可省略此字段。
- `min_memory_mib` 为已验证的最低显存；必须配置。`resource_kinds`、`gpu_products` 明确声明验证过的目标类型与 GPU 名称。不满足时拒绝创建。
- `auto_profile=true` 会从新副本环境移除模板中的 `NIM_MODEL_PROFILE`，由 NIM 重新选择；只在已验证自动选择可用时开启。false 保留模板 Profile，不能假定它适合其他硬件。
- 另一个节点可以使用同一模型别名，但模板容器、缓存目录和 Key 文件按它自己的现场配置。

ComfyUI 或其他模型容器也可放入 `services`，不填 `alias/served_name/port`，作为可被维护流程识别和暂停的服务；它不会因此成为 OpenAI 模型接口。

本节点只读检查（不将完整协议输出贴到公共渠道）：

```bash
printf '{"op":"snapshot"}\n' | /usr/bin/python3 -I /usr/local/libexec/gpu-harbor-node.py
```

## 3. 后台登记多个节点

后台读取 `$CONSOLE_DATA/nodes.json`，也可用 systemd 环境变量 `NODES_CONFIG` 指向其他受保护的绝对路径。使用后台运行用户拥有的文件，建议0600。

```json
{
  "nodes": [
    {"id": "local", "name": "后台本机", "transport": "local"},
    {
      "id": "server-b",
      "name": "第二台 GPU 服务器",
      "transport": "ssh",
      "host": "192.0.2.20",
      "port": 22,
      "user": "worker",
      "identity_file": "/home/console/.ssh/gpu_harbor_nodes",
      "known_hosts_file": "/home/console/.ssh/known_hosts"
    }
  ]
}
```

示例 IP 是文档地址，不是真实服务器。两台机器可以在不同网段，但后台主机必须有能到达节点 SSH 的路由/VPN；浏览器能访问节点不代表后台也能访问。

使用专用 SSH 身份，并通过可信渠道核对远端主机密钥。后台强制 `StrictHostKeyChecking=yes`、`BatchMode=yes`，禁用 SSH agent/端口转发和本地命令；不会弹交互密码窗口，也不自动接受未知主机密钥。私钥0600，known_hosts不能被其他用户写入。

远端专用公钥可在 `authorized_keys` 限定为只运行 worker，例如：

```text
restrict,command="/usr/bin/python3 -I /usr/local/libexec/gpu-harbor-node.py" ssh-ed25519 公钥内容
```

不要把私钥、node.json、nodes.json、NIM Key 文件或数据库提交到 GitHub。配置变化后最多约8秒刷新；离线节点不自动删除其已知模型，网关不会路由到离线副本。

## 4. 把同一个模型部署到多个资源

“模型与副本” → “分配资源 / 增加副本” → 选择模型别名 → 多选目标节点的整卡或 MIG → 预览 → 在消息框核对目标后点击“确认部署”。每个资源创建一个独立 NIM 副本。

创建副本使用目标节点已有的不可变镜像 ID，复用原绑定目录/命名卷及环境、CPU/内存限制，单独绑定目标 GPU/MIG，自动分配只监听回环地址的宿主端口。不拉取镜像、不复制另一台机器的权重、不删除原容器或缓存。多个副本的主机内存上限合计需通过检查。

第一版支持普通 bridge/default 网络模板；**不克隆 host 网络、自定义网络、Compose 管理、特权、AutoRemove、ContainerIDFile 或特殊挂载类型的模板**，避免悄悄丢失网络/存储语义。此类容器仍可作为现有服务接入。新副本启动失败会保留可检查的容器记录，不声称回滚成功。

若要给现有 NIM 换资源，可以先从同模型模板创建新副本，等待其就绪，再在确认后暂停旧副本。Docker 不能对运行中容器热修改 GPU 绑定；本版不原地删除重建原容器。

网关模型 ID 为 `alias`，内部授权 ID 为 `nim:alias`。在“用户与ComfyUI/API密钥”选择这个模型后，客户端仍使用后台 `/v1` 地址。每个请求由一个副本执行；已发给模型的请求失败后不会自动盲目重试，避免重复推理。流式连接结束/取消会释放在途计数。

单独暂停或启动 NIM 时，只显示“取消 / 确认暂停（或确认启动）”消息框，不需要填写任何字段；取消不会执行操作。后台仍校验预览有效期、会话、目标和容器状态。

## 5. 多选 GPU 切割、合并并确认暂停 NIM

NIM 卡不再因为用途标记而永久禁止切割；硬件修改仍需节点 root 策略 `allow_changes=true`、`maintenance=true`，不能绕过保护。

GPU资源页多选卡 → 批量MIG操作 → 为每张卡选择切割/重建、释放或恢复整卡 → 预览。系统列出各节点受影响的已接入 NIM/模型/ComfyUI 服务；消息框会列出目标 GPU 和受影响服务，点击“确认暂停并变更”即可；不需要输入文字或额外勾选。

执行前重新验证**全部目标节点**，确认注册、容器与资源未变化；之后逐节点执行：先暂停已确认服务，再逐卡调用本机 MIG 组件。即使选择的是 NIM 卡也可以走此流程。未授权停止的服务、未接入的 GPU 容器、未知进程/句柄、pending 模式或未授权卡仍会拒绝变更。

多节点操作不是分布式事务。失败可能留下部分服务已暂停、部分卡已变更；返回每个节点的结果，不自动重复操作或恢复失效的 MIG UUID。切割后先确认新资源，再给模型重新分配/创建副本。MIG仍不能跨物理卡合并显存。

维护前仍需人工暂停可能重新分配目标卡的 K8s/HAMi/GPU Operator 等控制器；未登记的 GPU 容器（包括可见全部 GPU 的 Minikube 外层容器）会阻止操作，不会自动关闭整个集群。结束后关闭 maintenance 权限。重启要求仍见 [MIG 硬件说明](multi-gpu-mig.md)。

## 当前 horde 实例

现有 `nim-gemma4-26b` 通过本机 worker 接入，逻辑别名 `gemma4`，直接 Docker 部署保留，未停止或重建。模板最低显存配置29800MiB，仅声明整卡及当前 RTX PRO 4500 型号；它不能放进一个约16GiB MIG，不能为了多副本就假设模型能缩小显存占用。

第二台实体服务器尚未提供 SSH 身份和地址，因此不会声称已连接第二台机器。多节点/多副本及批量操作以隔离测试验证，真实现场只验证现有节点和 Gemma 查询/推理，不为验收切割 GPU 或停止业务。

## 参考

- [Docker Container Create API](https://docs.docker.com/reference/api/engine/version/v1.57/operations/ContainerCreate/)
- [NIM Profile 选择](https://docs.nvidia.com/nim/large-language-models/deployment/model-profiles-and-selection/)
- [NVIDIA MIG 入门](https://docs.nvidia.com/datacenter/tesla/mig-user-guide/latest/getting-started-with-mig.html)

在「模型与副本」点击「部署已有模型副本」。可选模型来自节点上已登记的模板，部署时复用该节点的本地镜像和容器配置。
