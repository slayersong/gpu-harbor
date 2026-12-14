# 国内镜像源部署 NIM

2026-12-14 在 horde 安装 NIM CLI v2026.11.09.a1（官方安装脚本校验 SHA256），路径 /usr/local/bin/nim。GPU Harbor 节点配置 allow_cnd_deploy=true 后提供界面。完整说明在仓库 doc/nim-china-deployment.md，管理页文档链接用 /guide/nim-china-deployment。

NIM CLI search --json 读取实际目录条目。默认 lichan，另外支持 tgcr、turingcm。普通搜索默认 NVIDIA / China；全球标签需要显式勾选。部署仅使用在所选目录查到的固定镜像地址，由目标节点 Docker 拉取，重新检查 GPU/MIG 配额后启动到回环动态端口并登记别名。CLI 不接管容器生命周期；用 GPU Harbor 查看任务、模型就绪和启停。需要额外权重凭据或启动参数的特殊镜像，先按供应商步骤部署并走已有容器接入。

认证应区分目录可见、镜像标签 manifest、模型权重和推理 API Key。页面匿名检查使用隔离 Docker 凭据目录；认证在目标节点以 worker 用户交互登录。不要在聊天或页面收集仓库密码。实测 lichan 空目录，tgcr Qwen 3.5 35B 公共标签匿名 manifest 通过；turingcm 的全局 Gemma 4 26B 标签可见、匿名请求超时，其 CLI 描述为匿名仅 DGX Spark；原 NGC Gemma 4 2.1.6 此节点匿名 manifest 通过，先前另一机器返回 451 地区限制。不要把这些条件推广到所有标签、账号或服务器。

普通 GPU 节点部署图灵模镜镜像前，以运行节点 worker 的用户在目标服务器交互执行 docker login resource.turingcm.com。部署表单选择 turingcm 时显示该提示。使用分发商提供的仓库凭据，镜像标签权限仍以仓库为准；匿名检查独立于已保存的凭据。
