## 当前MIG授权与布局选择（v0.4.3优先）

用户2026-12-11明确要求开放horde指定GPU-3c47a601-88cf-94e5-5e29-1ae442f95da9的切割/合并权限；仅该UUID的root策略allow_changes/maintenance设true。此为持续权限，直到管理员撤回，不自动执行切割/合并/启停模型；其他卡仍保护。不能照搬到其他机器。检查实时root策略，不再按历史gpus={}推断。

目标布局下拉按驱动枚举合法份数/规格组合，排除当前布局；已整卡时去掉恢复整卡和清空，MIG已空时去掉清空，pending禁用。worker/root均在停止模型前拒绝重复目标。预览列出受影响服务，纯消息框确认暂停后才执行，取消无操作。仅可见容器仍不豁免实际GPU进程或root句柄检查。详情doc/mig-maintenance-state.md。

本次现场0显存仍有nvidia-persistenced.service与coroot-node-agent.service句柄。root status提供只读device_holders，worker先核对Docker top中受确认暂停模型的PID，其他持有者在停止模型前拒绝，页面列出名称。本次未停这两项服务，不声称硬件apply已验收。

后台文档链接必须指向本地/guide/登录保护说明，不在产品界面显示或跳转用户仓库地址。源码推送授权仍有效；本地文档不公开任意文件路径。当前只做隔离模拟硬件执行及真实只读预览，不为验收切卡。

---

# 多节点与模型副本维护

v0.4通过Fleet连接节点，普通用户node_worker经本地子进程或SSH标准输入/输出运行，无新公开HTTP端口。节点列表在CONSOLE_DATA/nodes.json（或NODES_CONFIG），远端SSH私钥和known_hosts在后台服务器受限路径，不上传；严格主机密钥验证，不自动接受密钥。

每节点运行 bash scripts/install-node-worker.sh 安装root持有但无setuid的普通脚本和只读发现库。此命令不启动root服务。节点配置 ~/.config/gpu-harbor/node.json 声明允许的services和templates，模型Key留在节点0600文件。MIG特权组件/策略独立安装授权；已有MIG上的模型分配不等于允许硬件重切。

同一alias对应多个NIM副本，授权ID nim:alias、客户端Model为alias。每个副本使用一个整卡/MIG资源，允许不同卡和节点；不把多MIG显存自动拼成单进程。模板需声明显存下限、验证过的resource_kinds和gpu_products。新副本复用本节点既有镜像ID/挂载和限制，不能盲目复制不同硬件Profile。Compose/host/自定义网络/特权/自动删除模板克隆会拒绝；已有服务仍可接入。

新GPU资源池允许多选卡、按卡选布局。NIM卡不永久禁止重分区，但root策略allow_changes和maintenance必须都授权。预览列出要暂停的所有已接入NIM/模型服务，确认全部目标和暂停影响后，执行前重新检查全部节点；再依次暂停确认的容器、变更布局。未知容器/进程、无权限的服务、节点离线或状态变化会拒绝。多节点非原子，失败可能部分暂停或变更，不自动重试/回滚/重启失效MIG绑定。

详细安装、SSH限制和配置schema在项目doc/multi-node-model-pool.md。现有horde Gemma通过本机worker接入别名gemma4，原容器不重建，MIG硬件策略仍gpus={}。只有一台真实服务器，第二实体节点未提供访问身份；不得宣称已连接第二台。实际验收只读查询及推理，不为测试暂停Gemma、切GPU或启动额外模型。

## 2026-12-11 实现与验收

实现v0.4，60项自动测试通过，覆盖旧功能、多节点身份/SSH参数、节点离线、同别名多副本普通/SSE路由、在途计数释放、批量暂停确认/目标确认/一次性预览、全节点执行前重检、显存/硬件/类型/主机内存、模板挂载与镜像保留及部分失败保留记录。浏览器真实horde节点/Gemma普通及SSE推理通过；管理双节点、多GPU暂停确认和同模型选择两个MIG均为拦截模拟，不执行真实硬件变更。

普通node worker已安装到horde，真实SSH标准输入/输出查询通过。已接入原nim-gemma4-26b别名gemma4；模板验证范围仅当前RTX PRO4500整卡、最低29800MiB。Docker Engine创建参数用未启动临时容器验证，随后仅删除测试容器且不删卷，原Gemma ID/启动时间/运行状态不变。未启动额外模型，未停Gemma，MIG策略仍全部保护。

后台升级前保存一致性SQLite备份及源码，保留已有管理员密码、ComfyUI用户/Key；不自动扩权旧Key到gemma4。后台数据/nodes.json已登记horde本机。第二真实服务器没有SSH身份/地址，暂未实际接入；按项目doc/multi-node-model-pool.md配置目标节点后接入。

## 简化确认交互（2026-12-11）

按用户要求，单独暂停/启动NIM改为纯消息框，显示节点和容器，仅取消/确认按钮，不再输入确认文字或勾选字段。GPU批量变更和副本分配最终确认也改为展示影响后点击确认；资源选择步骤仍保留。后台继续使用会话绑定、120秒预览、目标校验、停止影响标志与一次执行限制。只修改前端交互，不实际暂停Gemma。

## MIG数量下拉（v0.4.2，2026-12-11）

批量和旧单卡入口用驱动profiles.max_instances生成0..上限的份数选项，显示单份GiB/最大份数/总实例摘要；不可手填显存或数量。上限取nvidia-smi mig -lgip的Total，非当前Free；-lgipp的starts/size用于混合规格放置检查与选项禁用，后台仍重新校验。当前horde标准计算1g.16gb最多2份、2g.32gb最多1份；不写死到其他GPU。合并/释放隐藏份数且不提交profiles。无可用规格不能预览切割。

76项Python测试和隔离Chrome多卡2/7份、布局互斥、提交参数、旧单卡入口通过；管理API全部模拟，未启停真实NIM或执行MIG。新测试tests/browser_mig_selection.cjs可复用；详见doc/mig-quantity-selector.md。只更新交互，普通worker和root策略不用改。
