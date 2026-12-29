'use strict';

(() => {
 const copy = new Map(`查看 Kino 接口说明|Kino API guide
视频任务|Video jobs
课程管理|Class sessions
改别名|Rename
改密钥别名|Rename API key
密钥别名|Key alias
保存别名|Save alias
改名后可以继续使用原来的 Key。|The existing key still works after renaming.
班级 API Key|Class API keys
课程列表|Classes
班级 / 学科|Class / subject
开放服务|Enabled services
学生 API Key|Student API keys
新建课程|New class
编辑课程|Edit class
保存课程|Save class
开始上课|Start class
结束上课|End class
上课中|In session
已下课|Closed
还没有课程|No classes yet
课程列表暂时无法加载|Could not load classes
添加课程并选择班级已有的 API Key。|Create a class and select existing class keys.
学生沿用原来的 Key。上课时开放选定服务，下课时停止接收新任务。|Students keep their keys. Selected services accept new work while class is open.
加入课程的 Key 只在相应课程开启时接收新任务。已有模型授权、有效期和配额仍然适用。|Class keys accept new work while an assigned class is open. Existing scopes, expiry, and limits still apply.
请选择至少一个服务和一把班级 Key|Select at least one service and one class key.
暂无可选服务|No services available
请先创建学生的 API Key。|Create student API keys first.
最近视频任务|Recent video jobs
任务 ID|Job ID
时长|Duration
进度|Progress
排队中|Queued
正在提交|Submitting
生成中|Rendering
已完成|Complete
失败|Failed
还没有视频任务|No video jobs
Kino 提交后按队列生成，成片由提交方下载。|Kino submits a job and downloads its video when ready.
此服务器未配置视频工作流。|Video workflow is not configured on this server.
H3 视频生成|H3 video generation
GPU Harbor · 算力控制台|GPU Harbor · Console
GPU 管理后台|GPU console
登录|Sign in
语言|Language
界面语言|Display language
语言设置会保存在当前浏览器。|Your language preference is saved in this browser.
管理员账号|Admin username
管理员|Administrator
密码|Password
输入管理员密码|Enter admin password
进入控制台|Sign in
忘记密码？|Forgot password?
私有部署 · 会话有效期 8 小时|Private deployment · 8-hour session
请先修改管理员密码|Change your admin password
首次登录或升级后，必须设置专属密码才能进入控制台。|Set a new password to continue.
全新安装默认账号和密码：|Default credentials for new installations:\x20
。已有安装升级时保留原密码，请填写升级前的密码。|. For an upgrade, use your existing password.
退出登录|Sign out
工作空间|Workspace
私有算力实验环境|Private GPU lab
总览|Overview
设置|Settings
账号与安全|Account security
服务器节点|Servers
GPU 资源|GPU resources
模型与副本|Models and replicas
用户与 ComfyUI|Users and ComfyUI
API 密钥|API keys
调用与审计|Requests and audit
接入指南|Connection guide
算力总览|GPU overview
刷新|Refresh
刷新状态|Refresh
在线服务器|Online servers
在线 GPU|Online GPUs
可用模型副本|Ready replicas
近 24 小时请求数|Requests in the last 24 h
GPU 用量|GPU usage
显存已用|VRAM used
MIG 分区|MIG partitions
暂无在线 GPU 数据|No GPU data from online servers
每次请求由一个模型副本处理，只用分给它的显存。|Each request uses one replica and its assigned VRAM.
管理 GPU 和 MIG|Manage GPUs and MIG
服务器状态|Server status
在线|Online
离线|Offline
离线（上次数据）|Offline (last reported)
尚未登记服务器|No servers registered
连接中|Connecting
数据已更新|Up to date
更新异常|Update issue
正在读取总览…|Loading overview…
等待数据|Waiting for data
更新于|Updated at
· 每 10 秒刷新|· Refreshes every 10 seconds
部分服务器离线。以下是上次数据，恢复在线后才能操作。|Some servers are offline. Showing their last reported data. Actions resume when they reconnect.
数据未更新，请检查集群连接。|Data is out of date. Check the cluster connection.
刷新失败，请重试。|Refresh failed. Try again.
状态已刷新|Refreshed
接入服务器 / Docker NIM|Connect a server or Docker NIM
连接方式：|Connection:\x20
SSH 加密连接|SSH
后台本机|Local
张 GPU| GPUs
个整卡/MIG资源| GPU or MIG resources
个服务| services
主机可用内存|Available system memory
MIG组件：|MIG helper:\x20
已连接，变更仍需维护授权|Connected. Changes require maintenance permission.
未连接，仅查看|Disconnected · view only
；展示的是最后已知信息。|. Showing the last reported data.
查看该节点 GPU|View GPUs
已接入的 NIM / 模型服务|Connected model services
暂停|Pause
启动|Start
点击“接入服务器 / Docker NIM”查看连接步骤。|Select Connect a server or Docker NIM for setup instructions.
运行中已分配|Assigned
已释放配额|Released
外部 / 未知占用|External or unknown use
可分配|Available
状态待确认|Unknown status
绑定已失效|Device binding expired
资源冲突|Resource conflict
未识别GPU绑定|Unrecognized GPU binding
待确认|Unknown
GPU 资源池|GPU pool
显存显示实际用量，资源配额显示分配情况。|VRAM shows actual usage. Allocations show which devices are assigned.
批量 MIG 操作（|Batch MIG actions (
服务器|Server
全部服务器|All servers
（离线）| (offline)
给模型分配整卡 / MIG 副本|Assign GPU or MIG resources
暂停模型会释放配额。再次启动前会检查原设备是否可用。|Pausing releases the allocation. Restarting checks if the original device is available.
选择此卡|Select GPU
当前布局：|Current layout:\x20
MIG维护权限：|MIG maintenance:\x20
已开放，操作前需确认|Allowed. Confirmation required.
未开放|Not allowed
设备句柄占用：|Processes holding GPU handles:\x20
。预览会区分可暂停模型与其他进程。|. The preview identifies models that can be paused.
资源配额：|Allocations:\x20
运行中已分配 /| assigned /
可分配 /| available /
外部或未知占用| external or unknown
暂停模型保留绑定：|Saved bindings for paused models:\x20
个（不占配额）| (no allocation)
配额按整卡或 MIG 实例计。|Allocations are counted per GPU or MIG instance.
整卡配额|Whole GPU
当前分配：|Assigned to:\x20
无|None
暂停绑定：|Saved bindings:\x20
（配额已释放）| (released)
仅设备可见、未发现该卡GPU进程：|Can see this GPU but has no GPU process:\x20
没有可展示的 GPU|No GPUs to display
请先在“服务器节点”接入节点。|Connect a server first.
模型与资源分配|Models and resources
部署已有模型副本|Deploy an existing model replica
客户端 Model：|Client model:\x20
副本就绪| replicas ready
增加副本并选择 GPU / MIG|Add replica
服务器 / 容器|Server / container
保留的设备绑定|Saved device binding
资源配额|Allocation
模型状态|Model status
操作|Actions
未识别设备约束|Device binding unknown
暂停服务|Pause service
启动服务|Start service
尚未接入 Docker NIM|No Docker NIM services connected
请先接入已有的 NIM 服务。|Connect an existing NIM service first.
部署副本使用节点已有的镜像和模板。模型加载完成后才可调用。|Replicas use the node’s existing image and template. Wait for the model to finish loading.
接入已有 Docker NIM 的方法|Connect an existing Docker NIM
接入服务器与现有 Docker NIM|Connect servers and Docker NIM
每个节点安装普通用户worker，登记允许管理的容器、模型别名和可创建副本的模板。后台通过专用SSH身份连接远端；私钥和上游Key不会发送到浏览器。|Install the node worker and register the containers, aliases and templates it may manage. The console connects over SSH.
无需把现有Docker NIM迁入K8s。MIG硬件操作仍由节点本机受保护的组件执行；模板创建、容器启停分别由节点策略授权。|You can keep Docker NIM outside Kubernetes. The node controls MIG changes and container permissions.
打开完整节点接入、模板与权限说明 ↗|Open the full setup guide
模式变更待生效（|Mode change pending (
整卡模式（MIG 已关闭）|Whole GPU (MIG disabled)
MIG状态不可用|MIG status unavailable
MIG 已开启，暂无实例|MIG enabled · no instances
MIG 已开启：|MIG enabled:\x20
个 MIG ·| MIG instances ·
（每份| (each\x20
切割 / 调整 MIG 布局|Create or change MIG layout
合并为整卡（关闭 MIG）|Restore whole GPU (disable MIG)
释放全部实例（保留 MIG 模式）|Remove all instances (keep MIG enabled)
当前没有可执行的变更|No changes available
方案根据此卡驱动报告的规格、数量上限和可用布局生成；当前布局不列入目标方案。|Available layouts come from the GPU driver. The current layout is omitted.
目标分区方案|Target layout
请选择目标份数与规格|Choose a layout
请选择不同于当前布局的目标方案|Choose a different layout
将创建|Will create\x20
请选择与当前不同的目标方案|Choose a different layout
请先选择GPU|Select a GPU first
所选节点离线，不能变更|Selected servers are offline.
批量切割 / 重建 / 恢复整卡|Change MIG layout
每张卡可选择不同方案。预览将检查节点维护授权，并列出要暂停的NIM和模型服务；执行后不会自动恢复旧MIG UUID绑定。|Choose a layout for each GPU. The preview checks permissions and lists services to pause. Old MIG bindings are not restored.
当前状态：|Current state:\x20
目标操作|Action
检查依赖并预览暂停确认|Preview changes
当前状态无需此操作|This action would not change the current layout.
没有已授权创建副本的节点模板，请先配置模板|Configure an enabled model template first.
给模型分配资源 / 新增副本|Add model replicas
模型别名|Model alias
每选一个资源，启动一个独立NIM副本；可以选择不同显卡、不同节点的MIG实例或整卡。共用模型名|Each selected GPU or MIG instance runs one replica. Model alias:\x20
，由网关分配请求。暂停的模型已释放配额，保留绑定不会阻止新分配。|. The gateway distributes requests. Paused models release their resources.
整卡|Whole GPU
暂停绑定已释放：|Released bindings:\x20
没有符合模板显存/硬件要求的可分配资源。暂停绑定不占配额；请到GPU资源页查看运行中分配、外部占用或未知进程的具体原因。|No available resources match the template. Check the GPU resources page for details.
预览副本分配|Preview allocation
请至少选择一个资源|Select at least one resource
确认暂停服务？|Pause this service?
确认启动服务？|Start this service?
确认 GPU 变更？|Apply GPU changes?
确认部署模型副本？|Deploy replicas?
确认暂停并变更|Pause and apply
确认暂停|Pause
确认启动|Start
确认变更|Apply changes
确认部署|Deploy
暂停后，正在处理的请求可能中断。之后可在模型页面重新启动。|Pausing may interrupt active requests. You can restart from the model page.
启动后需要等待模型加载完成，才可提供推理服务。|The service accepts requests after the model loads.
将先暂停下面列出的服务，再变更所选 GPU。|The services below will pause before the GPUs change.
当前未发现需要暂停的已接入模型服务。确认后变更所选 GPU。|No connected model services need to pause. Confirm to change the selected GPUs.
原 MIG UUID 会改变，服务不会自动重启；失败时可能只完成部分操作。|MIG UUIDs will change. Services stay paused. A failure may leave partial changes.
将在选定资源上创建模型副本，启动后需等待实际就绪。|Replicas will start on the selected resources. Wait for them to become ready.
同时暂停的服务|Services to pause
取消|Cancel
服务已暂停|Service paused
服务已启动，请等待模型就绪|Service started. Waiting for the model.
操作已提交|Submitted
操作未完全完成|Partially completed
当前密码|Current password
新密码|New password
确认新密码|Confirm password
6～128 个字符，不能与当前密码相同，首尾不能有空白。修改后所有管理会话退出，模型和 ComfyUI API Key 保留。|Use 6–128 characters, no surrounding spaces and a different password. This signs out all admin sessions.
修改密码并重新登录|Change password and sign in again
两次输入的新密码不一致|The passwords do not match.
密码已修改，请使用新密码登录|Password changed. Sign in with your new password.
密码已修改；旧初始密码文件未能清理，请通过 SSH 检查权限|Password changed. Check permissions over SSH to remove the old bootstrap file.
管理员密码只用于后台登录，与 ComfyUI 的 API Key 独立。|The admin password is separate from ComfyUI API keys.
修改管理员密码|Change admin password
查看忘记密码恢复流程|Password recovery
通过 SSH 恢复管理员密码|Reset the admin password over SSH
请由有服务器权限的管理员通过 SSH 登录，并使用服务实际的 CONSOLE_DATA 目录运行恢复工具。密码在终端隐藏输入，网页不会显示或发送新密码。|Sign in over SSH as an authorized administrator and run the reset tool against the service’s CONSOLE_DATA directory. Enter the password in the terminal.
当前 horde 实验服务器：|On the horde server:\x20
新机器按默认安装脚本部署：|On a new default installation:\x20
不同安装的路径可能不同，请先核对 systemctl cat gpu-harbor.service。重置后所有管理会话失效，客户端 API Key 和模型保留；重置不会恢复成 admin/admin。|Check the service path with systemctl cat gpu-harbor.service. Resetting signs out all admin sessions. Client API keys and models are preserved.
尚未使用|Never used
刚刚|Just now
分钟前| min ago
运行中|Running
已暂停|Paused
启动中|Starting
停止中|Stopping
节点离线|Server offline
配置错误|Configuration error
分配 GPU|Assign GPU
服务返回了无效响应|Invalid server response
首次登录或升级后必须先修改管理员密码|Change your admin password to continue.
请检查表单字段及数值范围|Check the form values.
请求失败|Request failed
显存实际占用|VRAM used
GPU 利用率|GPU utilization
· 驱动未提供指标|· Driver does not report this
温度|Temperature
功耗|Power
关闭|Close
为每位使用者或每台 ComfyUI 建立独立身份与调用归属。|Manage separate identities for users and ComfyUI clients.
＋ 新建用户|Add user
用户列表|Users
用户 / 客户端|User / client
活动状态|Activity
24h 调用|Requests (24 h)
当前并发|In progress
最近请求|Last request
ComfyUI 客户端|ComfyUI client
已停用|Disabled
近 5 分钟活跃|Active in the last 5 min
暂无活动|Inactive
发放密钥|Issue key
停用|Disable
个用户| users
身份按 API Key 识别，多个客户端请使用不同 Key|Use a separate API key for each client.
创建第一个用户|Create a user
例如「设计组 / ComfyUI-01」，再为它发放独立的模型访问密钥。|Create a user to issue a model access key.
控制每一个客户端能调用的模型、频率与并发。|Manage model access and request limits.
＋ 创建 API Key|Create API key
完整密钥仅在创建时显示一次。后台保存密钥摘要；撤销后新请求立即失效，已开始的流式请求可能继续完成。|Keys are shown once. Revoking a key blocks new requests; active streams may finish.
访问密钥|Access keys
名称 / 密钥前缀|Name / key prefix
所属用户|User
可用模型|Models
限制|Limits
有效期|Expires
状态|Status
最多|Up to\x20
个并发| concurrent requests
最近使用：|Last used:\x20
已撤销|Revoked
已过期|Expired
有效|Active
撤销|Revoke
尚未发放 API Key|No API keys
创建用户后，可为它分配模型权限并生成访问密钥。|Create a user before issuing a key.
管理员登录|Admin sign-in
新建客户端|Client created
停用客户端|Client disabled
创建 API Key|Create API key
撤销 API Key|Revoke API key
启动模型|Start model
暂停模型|Pause model
修改 GPU 分配|Change GPU assignment
模型操作失败|Model action failed
查看真实请求元数据与管理操作。不会记录提示词和生成内容。|View requests and admin actions. Prompts and responses are not stored.
请求保留 30 天|Requests kept for 30 days
最近推理请求|Recent inference requests
时间|Time
用户|User
模型|Model
耗时|Duration
Token / 输入 · 输出|Tokens / input · output
说明|Details
SSE 流式|SSE stream
标准响应|Standard response
还没有推理请求|No inference requests
客户端通过本网关调用模型后，请求记录会出现在这里。|Requests through this gateway appear here.
管理操作审计|Admin audit log
详情|Details
尚无操作记录|No audit events
管理操作会自动记入审计。|Admin actions are logged here.
连接 ComfyUI|Connect ComfyUI
在本地运行工作流，通过独立 API Key 调用服务器上的模型。|Run workflows locally and call server models with an API key.
三步接入|Setup
创建用户，发放 API Key|Create a user and issue a key
在「用户与 ComfyUI」创建身份，再选择可调用模型、限流、并发和有效期。|Create a user, then choose models, limits and expiry.
管理 API Key ↗|Manage API keys
填写模型接口地址|Set the model endpoint
在支持自定义 OpenAI 兼容地址的 ComfyUI 节点中，设置 Base URL、API Key 和 Model。|Set Base URL, API Key and Model in an OpenAI-compatible ComfyUI node.
不同扩展的字段和支持接口可能不同；本版支持文本对话与文本补全，不代理整个 ComfyUI 工作流。|Extensions vary. The gateway supports text chat and completions.
启动模型，验证调用|Start the model and test a request
模型状态须为「运行中」。发送请求后，在调用记录中确认所属用户、模型和返回状态。|Wait until the model is running. Check the user, model and status in the request log.
当前入口仅经 SSH 隧道连接到这台电脑。其他电脑需要各自的授权隧道；127.0.0.1 不指向服务器。未向局域网开放此后台端口。|This address uses a local SSH tunnel. Other devices need their own authorized tunnel.
接口配置|Endpoint settings
复制|Copy
创建时显示的 gh_… 密钥|The gh_… key shown at creation
令牌用量来自模型响应；模型未返回 usage 时显示「—」。共享模型的 GPU 占用无法精确归因给每位用户。|Token usage comes from the model response. GPU use cannot be attributed precisely to individual users.
新建用户 / ComfyUI|New user / ComfyUI
名称|Name
例如：设计组 / ComfyUI-01|Example: Design team / ComfyUI-01
备注|Notes
使用者、设备或用途|User, device or purpose
这是用于密钥授权和调用归属的客户端身份，不是新的管理后台账号。|This identity is used for API keys and request attribution.
创建用户|Create user
用户已创建，可继续发放密钥|User created. You can issue a key.
请先创建一个用户|Create a user first
密钥名称|Key name
例如：ComfyUI 本机访问|Example: Local ComfyUI
允许调用的模型|Allowed models
每分钟请求数|Requests per minute
最大并发|Maximum concurrency
有效天数|Valid for (days)
生成密钥|Generate key
密钥已生成|Key generated
完整密钥仅此一次显示。请复制后妥善保存，不要放入公开工作流或代码仓库。|Copy the key and store it safely. It is shown only once.
复制密钥|Copy key
我已保存|Done
确认操作|Confirm
操作已完成|Completed
请先暂停一个模型，再调整分配|Pause a model before changing its GPU.
分配 GPU 给模型|Assign a GPU to a model
修改物理 GPU 约束。具体 MIG 实例由 HAMi 在启动时分配；此操作不启动模型，也不重新切割硬件。|Set the physical GPU. HAMi assigns the MIG instance when the model starts.
预览分配|Preview allocation
· 确认|· Confirm
资源请求：|Requested resources:\x20
GiB 内存|GiB memory
预览有效期 2 分钟。执行前会重新检查服务版本与资源，状态变化时需重新预览。|The preview expires in two minutes. Changes to the service or resources require a new preview.
确认|Confirm
已提交至集群，请等待状态更新|Submitted to the cluster. Waiting for status.
撤销后此密钥的新请求将被拒绝，已开始的请求可能继续完成。此操作不可恢复。|Revoking blocks new requests. Active requests may finish. This cannot be undone.
停用用户|Disable user
此用户全部 API Key 的新请求将被拒绝，历史记录保留。|All keys for this user will reject new requests. History is preserved.
密钥已复制|Key copied
接口地址已复制|Endpoint copied
设置 GPU 用途|Set GPU role
用途|Role
NIM 专用卡（禁止页面切割）|Dedicated to NIM (MIG changes disabled)
共享算力卡（允许申请 MIG 维护）|Shared (eligible for MIG maintenance)
未指定用途|Unassigned
这是用途标记及切割保护，不会启动或迁移模型，也不会自动修改 HAMi 的调度规则。改为共享卡仍需服务器策略授权和维护窗口。|Set the GPU role and MIG protection. Shared GPUs still need server permission and a maintenance window.
保存用途|Save role
GPU 用途已保存|GPU role saved
切割 / 重建 MIG|Create or rebuild MIG
该卡原有分区将全部销毁后重建。请先停止相关任务及 GPU 管理器。不能跨卡合并显存。|This rebuild removes the current partitions. Stop workloads and GPU managers first.
检查并预览方案|Preview layout
释放全部 MIG 分区|Remove all MIG partitions
合并为整卡|Restore whole GPU
· 最终确认|· Confirm
新布局：|New layout:\x20
关闭 MIG，恢复整卡|Disable MIG and restore the whole GPU
保留 MIG 模式，释放所有实例|Remove all instances and keep MIG enabled
确认方案有效期 120 秒。操作失败可能只完成部分步骤，需查看实际设备状态；不会自动重启。|The preview expires in 120 seconds. If it fails, check the device layout for partial changes.
输入完整 UUID 确认|Enter the full UUID to confirm
确认变更该卡|Apply changes to this GPU
请输入完整目标 GPU UUID|Enter the full GPU UUID
GPU 布局已更新；新实例 UUID 请以页面为准|GPU layout updated. See the page for the new instance UUIDs.
操作未完全成功，请核查实际状态|Action incomplete. Check the device status.
账号或密码不正确|Incorrect username or password.
请先登录管理后台|Sign in first.
会话已失效，请重新登录|Session expired. Sign in again.
尝试次数过多，请 5 分钟后再试|Too many attempts. Try again in five minutes.
新密码长度须为 6～128 个字符|The new password must be 6–128 characters.
当前密码不正确|The current password is incorrect.
新密码不能与当前密码相同|Choose a different password.
请先登录|Sign in first
只记录请求信息和管理操作。|Only request metadata and admin actions are logged.
用于分配 API 密钥和记录调用。|Used for issuing API keys and tracking requests.
密钥只显示一次，请复制保存。|Copy and save the key. It is displayed only once.
密钥只显示一次。撤销后会拒绝新请求，已开始的请求可能继续完成。|A key is displayed only once. Revoking it blocks new requests; active requests may finish.`.split('\n').map(line=>line.split('|')));

 const original = new WeakMap();
 const attributeNames = ['aria-label', 'title', 'placeholder'];
 const phraseKeys = [...copy.keys()].filter(key=>key.length >= 3).sort((a,b)=>b.length-a.length);
 const phrases = new RegExp(phraseKeys.map(key=>key.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'g');
 let selected = 'zh-CN';
 try { selected = localStorage.getItem('gpu-harbor-language') === 'en' ? 'en' : 'zh-CN'; } catch {}

 function english(text){
  const trimmed = text.trim();
  if(copy.has(trimmed)) return text.replace(trimmed,copy.get(trimmed));
  return text.replace(phrases,match=>copy.get(match))
    .replace(/(\d)\s*台(?=$|\s)/g,'$1')
    .replace(/ GiB · MIG partitions (\d+) 个/g,' GiB · $1 MIG partitions')
    .replace(/ · 在线(?=$|\s|·)/g,' · Online')
    .replace(/ · 离线(?=$|\s|·)/g,' · Offline');
 }

 function applyText(node,key,current,write){
  let values=original.get(node);
  if(!values){values={};original.set(node,values)}
  let entry=values[key];
  if(!entry||current!==entry.rendered){entry={source:current,rendered:current};values[key]=entry}
  const next=selected==='en'?english(entry.source):entry.source;
  entry.rendered=next;
  if(next!==current)write(next);
 }

 function apply(root){
  if(root.nodeType===Node.TEXT_NODE){
   if(root.parentElement?.closest('script, style, pre, [data-no-i18n]'))return;
   if(root.data)applyText(root,'text',root.data,next=>{root.data=next});
   return;
  }
  if(root.nodeType!==Node.ELEMENT_NODE||root.closest('script, style, pre, [data-no-i18n]'))return;
  for(const name of attributeNames){
   const value=root.getAttribute(name);
   if(value)applyText(root,name,value,next=>root.setAttribute(name,next));
  }
  if(root.matches('select[data-language-select]'))root.value=selected;
  for(const child of root.childNodes)apply(child);
 }

 function setLanguage(value){
  selected=value==='en'?'en':'zh-CN';
  document.documentElement.lang=selected;
  try { localStorage.setItem('gpu-harbor-language',selected); } catch {}
  apply(document.documentElement);
 }

 document.addEventListener('change',event=>{
  if(event.target.matches('select[data-language-select]'))setLanguage(event.target.value);
 });
 setLanguage(selected);
 new MutationObserver(changes=>{
  for(const change of changes){
   if(change.type==='childList'){
    for(const child of change.addedNodes)apply(child);
   }else{
    apply(change.target);
   }
  }
 }).observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:attributeNames});
})();
