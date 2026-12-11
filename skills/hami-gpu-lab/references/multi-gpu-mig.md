# 多卡与MIG维护

新增GPU资源逐卡展示和用途标记。NIM专用卡禁止网页切割，共享卡也需root策略明确授权及维护窗口。用途标记不自动修改所有调度器的GPU归属，不能声称MiniMax/ComfyUI模型已部署或完成自动资源池调度。

硬件helper是root所有的 /usr/local/libexec/gpu-harbor-mig.py，通过 /run/gpu-harbor-mig.sock 调用，root策略 /etc/gpu-harbor/mig-policy.json 默认 gpus={}。安装 bash scripts/install-mig-helper.sh 只安装组件不改变GPU；更新helper需重跑安装脚本，不授予后台任意sudo权限。

先人工停止目标卡任务并暂停可能操作它的HAMi/GPU Operator等控制器；保持其他卡业务。将共享目标UUID策略allow_changes和maintenance都设为true后才能预览。NIM卡不加入允许清单。结束后关闭maintenance。

支持标准计算Profile按实际placement预检，切割/重建会删除目标卡全部GI/CI；释放保留MIG模式，恢复整卡关闭MIG。不支持跨卡合并，不提供无损在线合并或任意显存切割。多GPU硬件管理不等于现有两模型调度代码已支持任意配额。

预览120秒、会话绑定、一次性、完整UUID确认；执行再查root策略、指纹、计算/显示进程与设备句柄，串行操作。不会自动kill进程、重启Docker、reset GPU或reboot。模式pending或失败可能留下部分布局，核查nvidia-smi实际状态，不重复执行或承诺回滚成功。

详细命令与限制在项目 doc/multi-gpu-mig.md。重启要求因GPU/驱动/虚拟化而异，已有模式下空闲实例管理通常无需主机重启；不要把horde的Blackwell经验推广为所有GPU保证。

## 2026-12-11 实现状态

已完成多GPU页面和预检代码，32项自动测试通过，模拟双卡浏览器验证通过。当前horde只有正在运行Gemma的NIM卡，保持保护，不执行任何硬件apply。root持久化socket/service的安装被自动审批拒绝，要求用户明确授权该特权组件及访问范围。不得绕过；当前仅部署普通用户后台和只读发现，不安装或启用特权服务。硬件切割尚待授权安装及目标空闲GPU验收。首次改密页面已增加新安装admin/admin提示，旧实例仍填写原密码。
