# Kino 视频任务 API

GPU Harbor 接收视频任务，并按提交顺序交给同一台 ComfyUI。只有一个任务会同时占用这个执行实例。有其他任务在 ComfyUI 中运行时，Harbor 等待它完成。任务状态会写入数据库，后台重启时会按原任务编号核对 ComfyUI。

## Kino 接法

当前内网入口为 `https://10.86.82.101:8181`，它只提供视频 API。使用随配置发放的服务证书校验这个入口。每位用户使用自己的 H3 视频生成 Key，请求头为 `Authorization: Bearer <key>`。不要把 Key 放进 URL。

- `POST /v1/video/jobs` 接收 JSON，例如 `{"prompt":"A green ball rolling across a studio floor","seconds":10}`。时长支持 2 到 15 秒。成功返回 HTTP 202 和任务 ID。重试同一次提交时沿用同一个 `Idempotency-Key`。
- `GET /v1/video/jobs/{id}` 查询排队位置、运行状态和当前节点的步数。实际生成时长按 H3 支持的帧数对齐。
- `GET /v1/video/jobs/{id}/download` 在任务完成后下载 MP4。状态查询和下载都需要授权 Key。其他用户的任务会返回 404。

在「视频任务」查看最近任务。在「API 密钥」发放 Key 时勾选「H3 视频生成」。基础工作流是当前服务器已部署的 H3 文生视频流程。人物参考图上传、私人 LoRA 和公网域名留待接入对应工作流或入口后使用。

## 服务配置

工作流放在 GPU Harbor 数据目录的 `video-h3.json`，从已验证的 API 工作流导出。它声明输出节点、成片目录与可变字段。运行中的 ComfyUI 固定从服务器回环地址 8188 接收任务。若工作流更新后缺少模型或节点，请用最短时长验证后再开放给用户。
