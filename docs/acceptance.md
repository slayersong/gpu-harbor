# 第一版验收记录

验收日期：2026-11-22，Asia/Shanghai。部署服务器：10.86.82.101。

## 自动化验证

在服务器隔离测试目录运行 `CONSOLE_TEST=1 PYTHONPATH=. venv/bin/python -m pytest -q`：**8 passed**。测试只连接 httpx MockTransport，不接触真实集群。

覆盖管理鉴权、CSRF、跨站 Origin 拒绝、API Key 哈希与模型权限、撤销、过期、用户停用、RPM、并发、上游异常后释放名额、SSE 用量、启动期间可暂停、资源不足拒绝、Deployment 版本冲突与操作计划禁止重放。

测试环境 Starlette 提示其 TestClient 的 httpx 适配未来将迁移到 httpx2；现有测试全部通过，不影响生产 httpx 代理。本版依赖快照见 requirements.lock.txt。

## 浏览器与真实服务器

- 管理员使用随机生成的独立凭证登录；桌面浏览器无 JS pageerror。
- 1512px 视口下七个页面无横向页面溢出；390px 手机布局宽度为 390px。
- GPU 实测 RTX PRO 4500 Blackwell Server Edition，1 张物理卡、2 个既有 1g.16gb MIG；显示实际显存、温度与功耗。
- 通过页面创建 ComfyUI-01、ComfyUI-02 及独立密钥，分别授权 Qwen3 / Phi-4。
- 两个 Key 的 `/v1/models` 均 HTTP 200，只显示各自模型。
- Qwen Key 请求 Phi 模型返回 403；独立客户端用推理 Key 访问管理 API 返回 401。
- 页面预览并执行 Qwen3 的物理 GPU 约束修改；Deployment 最终注解指向实际 GPU UUID。
- 页面启动 Qwen3，实际 Pod 2/2 Ready；HAMi 运行时注解显示实际 MIG UUID，非页面虚构分配。
- 使用发放的 Qwen 客户端 Key：真实 NIM 普通对话返回 200，SSE 对话返回 200。用量分别为输入/输出 20/4、15/2 token；首个请求冷启动约 28.8 秒，后续流式短请求约 0.8 秒。这不是吞吐性能基准。
- 对话请求用于验证协议、转发与用量，不是模型回答正确率测试；未宣称模型知识和数学回答必然正确。
- 后台调用记录显示两次成功请求及各自用量。模型原始 API Key 未暴露给客户端。
- 最后通过页面暂停 Qwen3，两个 NIM 均恢复 replicas=0、Pod 退出；数据库与新发放 Key 保留。

## 部署与权限边界

- `gpu-harbor.service` 以 horde 用户运行，单 worker，仅监听服务器 127.0.0.1:18080。
- 本机 SSH 隧道 127.0.0.1:18741 → SSH → 服务器回环 18080。
- 新后台没有占用已存在的本机 18080 / 18081 服务，没有停止这些端口的进程。
- 本次未开放防火墙 / LAN / 公网端口，未重切 MIG、未重装驱动、未停止 Run:ai。
- 新发放 Key 的完整内容仅在单独的客户端凭证 JSON 中。源码和 skill 中不含凭证、私钥、生产数据库或浏览器会话。

## 尚未验收的能力

- 当前 GPU 利用率接口为 N/A，未伪造为 0%。已有显存趋势、温度、功耗可用。
- 没有自动配置用户本地 ComfyUI 扩展；兼容接口已经真实验证。
- 没有 LAN HTTPS、SSO、多人管理员 RBAC、生产 HA、多进程共享限流或多节点放置。
- 本版只分配现有物理 GPU 约束与 MIG 配额，不提供指定精确 MIG UUID 的调度能力，也不重切硬件 MIG。
- 两个模型均有独立可用 Key，但本次真实推理只临时启动并验证了 Qwen；Phi 原有 NIM 的历史验证不替代本次网关真实推理验证。
