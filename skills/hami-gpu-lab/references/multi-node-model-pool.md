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
