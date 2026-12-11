> v0.4优先：新资源池允许NIM卡在明确暂停服务确认后批量重分区，按节点root维护策略控制。旧单机用途标记的硬性禁止不适用于新Fleet接口。详见multi-node-model-pool.md。

# 多卡与MIG维护

新增GPU资源逐卡展示和用途标记。NIM专用卡禁止网页切割，共享卡也需root策略明确授权及维护窗口。用途标记不自动修改所有调度器的GPU归属，不能声称MiniMax/ComfyUI模型已部署或完成自动资源池调度。

硬件helper是root所有的 /usr/local/libexec/gpu-harbor-mig.py，通过 /run/gpu-harbor-mig.sock 调用，root策略 /etc/gpu-harbor/mig-policy.json 默认 gpus={}。安装 bash scripts/install-mig-helper.sh 只安装组件不改变GPU；更新helper需重跑安装脚本，不授予后台任意sudo权限。

先人工停止目标卡任务并暂停可能操作它的HAMi/GPU Operator等控制器；保持其他卡业务。将共享目标UUID策略allow_changes和maintenance都设为true后才能预览。NIM卡不加入允许清单。结束后关闭maintenance。

支持标准计算Profile按实际placement预检，切割/重建会删除目标卡全部GI/CI；释放保留MIG模式，恢复整卡关闭MIG。不支持跨卡合并，不提供无损在线合并或任意显存切割。多GPU硬件管理不等于现有两模型调度代码已支持任意配额。

预览120秒、会话绑定、一次性、完整UUID确认；执行再查root策略、指纹、计算/显示进程与设备句柄，串行操作。不会自动kill进程、重启Docker、reset GPU或reboot。模式pending或失败可能留下部分布局，核查nvidia-smi实际状态，不重复执行或承诺回滚成功。

详细命令与限制在项目 doc/multi-gpu-mig.md。重启要求因GPU/驱动/虚拟化而异，已有模式下空闲实例管理通常无需主机重启；不要把horde的Blackwell经验推广为所有GPU保证。

## 2026-12-11 实现状态

已完成多GPU页面和预检代码，32项自动测试通过，模拟双卡浏览器验证通过。当前horde只有正在运行Gemma的NIM卡，保持保护，不执行任何硬件apply。root持久化socket/service的安装被自动审批拒绝，要求用户明确授权该特权组件及访问范围。不得绕过；当前仅部署普通用户后台和只读发现，不安装或启用特权服务。硬件切割尚待授权安装及目标空闲GPU验收。首次改密页面已增加新安装admin/admin提示，旧实例仍填写原密码。

## 用户授权后组件安装完成（2026-12-11）

用户明确回复“那就安装一下”，此前审批阻塞已解除。已执行scripts/install-mig-helper.sh，socket active，root:horde 0660；root helper root:root 0755；策略root:root 0600且gpus={}。真实查询及NoNewPrivileges模式连接均通过，支持规格2种。对现有NIM卡的切割预览被策略/维护窗口/进程占用检查拒绝，未发送apply。Gemma继续运行，不重启主机或Docker。当前组件已连接，但NIM卡仍保持禁止切割；不能把安装授权当作允许停止Gemma或重切卡的授权。
