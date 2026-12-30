# Kino 视频任务 API

GPU Harbor 按提交顺序将视频任务派给空闲的 ComfyUI 实例。每个实例一次执行一个任务。Harbor 会等待该实例上的其他作业完成。任务状态和执行实例会写入数据库，后台重启后会回到同一个实例核对任务。

## Kino 接法

当前内网入口为 `https://10.86.82.101:8181`，它只提供视频 API。使用随配置发放的服务证书校验这个入口。每位用户使用自己的 H3 视频生成 Key，请求头为 `Authorization: Bearer <key>`。不要把 Key 放进 URL。

- `POST /v1/video/jobs` 接收 JSON，例如 `{"prompt":"A green ball rolling across a studio floor","seconds":10}`。接口接受 2 到 30 秒，实际可用长度取决于工作流和模型。成功返回 HTTP 202 和任务 ID。重试同一次提交时沿用同一个 `Idempotency-Key`。
- `GET /v1/video/jobs/{id}` 查询排队位置、运行状态、`worker_id` 和当前节点的步数。实际生成时长按 H3 支持的帧数对齐。
- `GET /v1/video/jobs/{id}/download` 在任务完成后下载 MP4。状态查询和下载都需要授权 Key。其他用户的任务会返回 404。

在「视频任务」查看最近任务。在「API 密钥」发放 Key 时勾选「H3 视频生成」。基础工作流是当前服务器已部署的 H3 文生视频流程。人物参考图上传、私人 LoRA 和公网域名留待接入对应工作流或入口后使用。

## 服务配置

工作流放在 GPU Harbor 数据目录的 `video-h3.json`，从已验证的 API 工作流导出。它声明输出节点、成片目录与可变字段。已有配置使用 `127.0.0.1:8188` 上的主实例 `gpu0`。

同一台服务器上的其他 ComfyUI 实例可以通过 `additional_workers` 加入队列。例如，在现有配置的顶层添加以下字段。

```json
"additional_workers": {
  "gpu1": {"port": 8189, "output_dir": "/path/to/second/comfyui/output"}
}
```

每个实例使用自己的回环端口和输出目录，并加载同一工作流所需的模型与节点。`worker_id` 用于恢复任务和下载已有成片，调整部署时应保留对应的输出目录配置。
