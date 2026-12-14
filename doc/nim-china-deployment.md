# 从国内镜像源部署 NIM

## 图灵模镜需要先登录

在要部署模型的服务器上，用运行 GPU Harbor 的节点用户执行下面的命令。这台服务器的用户是 horde。

```bash
docker login resource.turingcm.com
```

输入图灵模镜提供的仓库用户名和凭据。看到 Login Succeeded 后，回到「模型与副本」，选择「从国内镜像源部署 NIM → 图灵模镜」。搜索模型，选 GPU 或 MIG，点「下载并部署」。容器启动后会出现在模型列表里。

如果登录成功后仍然拉取失败，请检查账号是否有权限下载所选标签。用丽蟾云或 Turing GPU Cloud 的公开镜像时，可以直接搜索和部署。
