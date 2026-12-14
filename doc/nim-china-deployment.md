# 从国内镜像源部署 NIM

从「模型与副本」打开「从国内镜像源部署NIM」。选目标节点和镜像源，默认丽蟾云，也可切换 Turing GPU Cloud 或图灵模镜。搜索后选具体模型标签、整卡或 MIG 和模型别名，再点「下载并部署」。部署记录保留进度和错误。容器登记后会出现在现有模型列表，待模型就绪后可在 API 密钥页面授权该别名。

节点用 NIM CLI 搜索 NVIDIA 构建的目录条目，默认只查 China 区域；选择「同时查看全球标签」会显示也可能受区域限制的标签。两节点专用镜像不提供部署选项。目录不含统一的硬件矩阵，选到 GPU/MIG 只表示它目前可分配，镜像仍需有与该设备兼容的推理配置。首版针对能用默认入口启动并通过 /v1/models 报告模型的单节点 NIM。需要额外模型权重凭据、自定义配置、多卡并行或模型文件挂载时，按供应商说明部署，再走已有 Docker NIM 接入。推理只通过原网关的 OpenAI 兼容文本接口提供。

## 节点安装与配置

按中国 NIM CLI 的「准备工作」安装，将 nim 装到 /usr/local/bin/nim。验证已安装版本：

```bash
nim --version
nim config registry list
nim search qwen --registry lichan --json
```

更新该节点的 GPU Harbor worker，再在节点的 ~/.config/gpu-harbor/node.json 合并顶层配置 "allow_cnd_deploy": true。保留其 services 和 templates 以及文件权限。每个远端节点需要独立安装 CLI 和授权。下载由该节点的 Docker 执行，镜像绑定本地镜像 ID。启动前复查资源，容器仅在节点回环地址发布端口，缓存放独立 Docker volume，模型配置持久保存在节点状态文件。重启后台后，正在下载的记录会显示中断，可核查容器和缓存后再发起部署。

## 哪些镜像需要登录

认证取决于镜像源、项目、标签和账号开放范围。页面的「检查匿名访问」针对选中的确切镜像标签执行无凭据 manifest 检查；成功仅说明镜像清单可读，模型权重下载、许可和硬件兼容另行判定。明确拒绝需要核对仓库凭据或项目权限，超时和标签缺失不能据此判定需要登录。私有项目应按分发商说明获取仓库凭据，在目标节点以 worker 用户对该镜像的仓库主机交互执行 docker login。页面不收集仓库密码。

- 丽蟾云（lichan）。已安装 CLI 将 cnd 描述为公开项目，认证可选。本节点本次查询返回空目录（含全球和其他构建方），可切换其他源。
- Turing GPU Cloud（tgcr）。CLI 标注认证可选。本节点确认公开标签 tgcr-gz.turing-agi.com/public/qwen/qwen3.5-35b-a3b:latest 可匿名读取 manifest。
- 图灵模镜（turingcm）。在本项目的普通 GPU 服务器上，先登录再部署。使用运行节点 worker 的用户，在选中的服务器上执行下面的登录命令，输入图灵模镜分发商提供的仓库用户名和访问凭据。已安装 CLI 标注部分 DGX Spark 镜像有匿名通道。全球标签 resource.turingcm.com/google/gemma-4-26b-a4b:latest 出现在目录中，部署前需确认账号对该标签有访问权限。
- NGC。公开标签与非公开标签分开。非公开 NIM 需要有权限的 NGC API Key。本节点匿名读到原 Gemma 4 26B 的 2.1.6 标签清单；另一台机器此前收到 451（CND Required），认证不能替代区域许可。国内部署入口不查询或回退到 NGC。

```bash
docker login resource.turingcm.com
```

登录后回到页面提交部署。节点 Docker 会使用该用户的凭据。页面的匿名检查使用独立凭据目录，因此结果仍反映匿名权限。

以上现场结果采自 2026-12-14，运行时以所选标签的探测和部署结果为准。
