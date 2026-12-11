> 密码管理已更新：参见 [首次改密与 SSH 恢复](../doc/admin-passwords.md)。下文原始部署目录仍适用于 horde，旧明文初始密码交付方式属于历史记录。

# 本次安装操作与恢复

## 执行顺序

1. 检查现有 systemd、GPU/MIG、NIM Deployment、NodePort 和可用内存，确认两个 NIM 原本处于暂停。
2. 在 `/home/horde/k8s-setup/gpu-console/venv` 创建独立虚拟环境，安装 FastAPI、Uvicorn、httpx、PyYAML 与 pytest；没有修改系统 Python 依赖。
3. 本地编写并上传 `app/` 源码，运行隔离测试；先 6 项，补充启动取消和并发边界后最终 8 项全部通过。
4. 安装 `gpu-harbor.service`，使用 horde 用户、HOME=/home/horde、独立数据目录、NoNewPrivileges、ProtectHome=read-only；仅 data 可写。后台通过固定 kubectl 参数访问原 context。
5. 首次进程启动生成管理员密码，存为服务端 data/admin-credentials.json（0600）；数据库持久化于同目录。
6. 本机 18080、18081 已被其他进程占用；未覆盖它们，选择 18741 建立 SSH 隧道。
7. 用真实浏览器验证登录、总览、GPU、模型、用户、Key、审计、接入指南，以及手机布局。
8. 通过页面创建两个客户端和两个 Key，将完整 Key 单独保存为凭证交付件；生产 SQLite 只存摘要。
9. 通过页面预览并执行 Qwen3 的 GPU 约束修改；通过页面启动其 NIM。
10. 等待 Pod 真正 2/2 Ready，再用新 Key 调用普通和 SSE 接口；记录实际 Token、延迟与状态。
11. 完成验收后，通过页面暂停 Qwen3，确认两个 Deployment 均为 0、Pod 退出。
12. 打包前扫描源码、skill 和 ZIP 内容，排除真实凭证、生产数据库和会话；更新桌面安装 skill。

## 现场服务文件

本次原始服务文件在项目包 `deploy/gpu-harbor.service`。它采用 app / venv / data 平级目录；`scripts/install.sh` 则面向新的独立源码目录，采用项目内 .venv / data。更新现场实例时保留现有服务文件和数据目录，避免意外切换空数据库。

## 原 NIM 的暂停 / 恢复

```bash
kubectl --context hami -n nim-models scale deployment nim-qwen3-4b nim-phi4-mini --replicas=0
kubectl --context hami -n nim-models get deployment,pods
```

恢复优先在页面启动一个模型，让后台检查资源。在当前约 32GB RAM 节点上，Run:ai 已占用较多资源预留，直接同时恢复两个模型可能 Pending。后台仍只做调度前预检，不承诺规避所有外层 cgroup 内存限制。

## 服务停止与数据保留

```bash
sudo systemctl stop gpu-harbor.service
# 停后台不会停止 NIM；若要释放 GPU，先通过页面或 kubectl 停止模型。
sudo systemctl start gpu-harbor.service
```

数据库和管理员初始化文件不应放进源码归档。恢复服务时使用同一个 CONSOLE_DATA；随机会话与已发 Key 摘要均在数据库内。完整客户端 Key 丢失后不能从后台恢复，应撤销并新建。

## 保留的历史环境

原 HAMi、HAMi WebUI、Prometheus/DCGM、Run:ai 与 NIM 模型缓存均保留。Run:ai 安装时授权改名的 Prometheus Operator 仍为 hami-prometheus-operator，未来升级 HAMi WebUI 仍需原 post-renderer。该注意事项详见桌面 skill 的 references/runai.md。
