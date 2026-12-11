> v0.4.2：MIG数量改为按各卡驱动上限生成的下拉选项，详见[数量选择说明](mig-quantity-selector.md)。

> v0.4更新：请先读 [多节点与模型资源池](multi-node-model-pool.md)。新资源池允许NIM卡在明确暂停确认后重分区；下文“NIM用途禁止页面切割”是旧单机接口的行为。root维护授权、无未知占用和逐卡保护仍保留。

# 多 GPU 用途管理与 MIG 切割、合并

## 范围与用途设计

GPU 资源页现在逐张展示**当前服务器**的物理 GPU，而不是只展示第一张。每张卡可以标记为：

- NIM 专用卡：禁止页面执行 MIG 切割、释放或恢复整卡。
- 共享算力卡：可在服务器策略授权、维护窗口且无占用时申请 MIG 操作。
- 未指定用途：只读，不允许 MIG 操作。

用途标记是后台管理元数据和操作保护，不是操作系统硬件隔离，也不自动修改所有 HAMi/其他调度器的分配策略。外部 Docker 任务必须显式指定所用 GPU/MIG UUID；若由 K8s 调度，工作负载还需要对应设备约束。此功能不部署 MiniMax、ComfyUI，不把现有 Docker NIM 自动迁移到 K8s，也不自动给这些应用创建模型 Key。

建议将 NIM 卡保留为独立用途；其他 GPU 按工作负载分成“多卡整卡推理”或“MIG 共享”。大模型需要多卡通信时不能先假定 MIG 可代替整卡；需按具体模型、GPU 和 NCCL 支持验证。MIG 显存只能在同一张物理卡内划分，不能把不同卡的分区合并成一个大显存设备。

GPU 硬件管理支持本机多卡；现有 Qwen/Phi 模型生命周期管理仍沿用原来固定模型、1g.16gb 请求的实现，不因硬件页面新增规格就自动变为任意模型/任意配额调度器。

## 三种操作

1. **切割 / 重建 MIG**：选择驱动列出的标准计算 Profile 及份数；预检实例数量及 placement 组合；销毁该卡全部旧实例并按新布局创建 GI/CI。
2. **释放全部分区**：删除该卡全部 GI/CI，保留 MIG Enabled 模式。
3. **合并为整卡**：删除该卡全部 GI/CI，再关闭 MIG，恢复整张 GPU。若想从多个小分区变成较大分区，使用“重建 MIG”选择更大的 Profile。

这些都不是运行中无损合并。必须先停掉目标卡上的任务。重建会改变 MIG UUID，原来的 Docker 启动参数、设备约束或外部记录需要重新核对。页面“已创建”不等于空闲。

第一版只管理完整卡布局，不提供只删除某个分区或自动迁移分区中的任务；不支持任意输入显存大小，不创建 `+gfx` / `+me` 等特殊媒体/图形 Profile。

## 是否需要重启

- MIG 已启用时，空闲卡上创建或销毁实例通常不需要主机重启，但必须释放相关实例。
- 切换 MIG 模式的要求取决于 GPU 架构。NVIDIA 文档说明 A100/A30 切换模式涉及 GPU reset；某些虚拟化场景不允许 reset，需要重启虚拟机。
- 不能据此承诺所有 GPU 都能在线切换。RTX PRO Blackwell 还有产品型号、驱动/固件和显示模式等前提。
- 本工具**不自动 reboot、GPU reset、不修改显示模式、不杀进程或停容器**。模式 pending、驱动报错或最终状态不符时停止，报告已完成步骤，要求人工核查。
- 重启或驱动重载后需重新检查 MIG 模式和实例，不能假定原 UUID/布局持久保留。

参考：[NVIDIA MIG 入门](https://docs.nvidia.com/datacenter/tesla/mig-user-guide/latest/getting-started-with-mig.html)、[部署限制](https://docs.nvidia.com/datacenter/tesla/mig-user-guide/latest/deployment-considerations.html)、[支持的 Profile](https://docs.nvidia.com/datacenter/tesla/mig-user-guide/latest/supported-mig-profiles.html)。

## 安装受限硬件管理组件

普通后台仍以原部署用户运行，保留 `NoNewPrivileges=true`，不授予任意 root 命令或通用 nvidia-smi sudo 权限。MIG 操作由 root 持有的独立 helper 执行，通过本机 Unix socket 通信。

在部署服务器普通用户下执行（新机器项目路径通常为 `~/apps/gpu-harbor`）：

```bash
cd /实际项目路径
sudo apt-get install -y psmisc
bash scripts/install-mig-helper.sh
sudo systemctl status gpu-harbor-mig.socket --no-pager
```

安装只部署组件；默认所有卡受保护，不切割、不释放实例，不重启 Docker 或 NIM。文件位置：

- `/usr/local/libexec/gpu-harbor-mig.py`：root 所有，Python 隔离模式运行，不从用户项目导入模块。
- `/etc/gpu-harbor/mig-policy.json`：root 所有、0600，服务器级授权。
- `/run/gpu-harbor-mig.sock`：root 与部署组可访问，0660。
- `gpu-harbor-mig.socket`、`gpu-harbor-mig@.service`：systemd 按连接启动 helper。

更新 helper 代码后需重新运行安装脚本；仅重启 Web 后台不会更新 `/usr/local/libexec` 内的 root 副本。安装脚本保留既有策略，不自动开放权限。

## 为共享 GPU 开启维护权限

1. 记录物理 GPU UUID、当前模式、MIG UUID、配置和任务；确认维护窗口。
2. 人工停止目标卡所有 NIM/ComfyUI/推理任务，暂停可能重新分配该卡的 HAMi device plugin、GPU Operator/MIG Manager 或其他控制器。不要停止其他卡上的业务；同节点管理器若不能按卡维护，需要安排更大的维护窗口。
3. 检查计算/显示进程、监控和设备句柄；本工具不会替你结束它们。
4. 页面把目标卡标记为“共享算力卡”。
5. root 编辑服务器策略，只授权目标 UUID。例如：

```bash
nvidia-smi --query-gpu=uuid,name --format=csv,noheader
sudoedit /etc/gpu-harbor/mig-policy.json
```

以下 UUID 是示例，必须替换为实际目标。**NIM 专用卡不要列入允许清单**：

```json
{
  "gpus": {
    "GPU-aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee": {
      "allow_changes": true,
      "maintenance": true
    }
  }
}
```

缺省字段均视为 false。页面用途标记不能绕过该 root 策略。`maintenance=true` 是运维人员对维护准备已完成的确认，不是系统已自动暂停所有外部管理器的证明。

6. 在页面选择布局并预览。后台检查会话/CSRF、用途、已登记模型请求；helper 检查 UUID、策略、MIG 支持、模式 pending、显示/计算进程、目标设备句柄和 placement。
7. 输入完整 GPU UUID 确认。方案有效期120秒、绑定会话、一次使用。执行时重新检查状态指纹和占用，变更过程由进程锁串行执行。
8. 确认实际布局和新 UUID，更新工作负载与 HAMi 配置，再恢复需要的任务和管理器。
9. 将策略 `maintenance` 改回 false，结束维护权限；页面状态缓存最多约8秒。

外部程序仍可能在检查后尝试打开设备，无法仅凭一次快照消除所有竞争。因此必须在已隔离的维护窗口执行；驱动忙或失败时不强制继续。

## 失败与验收

硬件操作不是数据库事务。销毁旧实例后创建失败，可能留下空布局或部分实例；工具报告步骤和“需要检查”，不声称原状态已恢复，不自动盲目回滚或重试。超时/网络断开也不能证明驱动未执行，必须读取实际状态。

```bash
nvidia-smi -L
nvidia-smi --query-gpu=uuid,name,mig.mode.current,mig.mode.pending --format=csv
nvidia-smi mig -i 目标GPU_UUID -lgi
nvidia-smi mig -i 目标GPU_UUID -lci
sudo journalctl -u 'gpu-harbor-mig@*' -n 50 --no-pager
```

本次真实服务器只有一张正在运行 Gemma 的 NIM 卡，保持保护，不为验收销毁其布局。多卡布局算法、按卡命令约束、占用/策略保护、pending 及部分失败分支由模拟驱动测试；用户于2026-12-11明确授权后，已安装root helper并验证本机socket连接、NoNewPrivileges下访问、真实只读查询和受保护卡预览拒绝。socket为root:horde、0660，策略root:root、0600，全部卡默认禁止变更。未发送硬件apply请求；变更命令分支仍以模拟驱动测试验证。其他型号的实际切割需在目标空闲硬件维护窗口验收。
