# PPT Assistant · 全息智能 AI

基于现有 HTML 原型实现的本地网页版办公智能体。前端为原生 HTML/CSS/JavaScript，后端为 FastAPI；Agent 核心采用 AgentScope 1.0.21 的 ReActAgent、Toolkit、InMemoryMemory 和 state_dict。运行页面位于 `frontend/`，后端代码位于 `backend/`。

## 启动

需要 Python 3.11+，推荐 Python 3.12。前端无需 npm 安装或构建；Node.js 仅用于运行前端回归测试。

先克隆项目：

```sh
git clone https://github.com/gallerr554-lang/PPT_assistant.git
cd PPT_assistant
```

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000 。已安装环境可直接运行最后一条命令。`requirements.lock.txt` 是本次 macOS/Python 3.12 验证环境的精确依赖快照；跨平台优先使用 `requirements.txt`。AgentScope 当前版本需要 MCP 1.x，已约束版本并补齐导入依赖。

安装依赖后也可用启动脚本：macOS/Linux 运行 `bash scripts/start.sh`；Windows 在 PowerShell 中运行 `./scripts/start.ps1`。Windows 首次安装：

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
./scripts/start.ps1
```

可选环境变量：`OFFICE_PORT` 指定脚本监听端口（默认 8000）；`OFFICE_DATA_DIR` 指定数据目录；`OFFICE_PPT_RENDER_SCRIPT` 指定已有隔离渲染器脚本。模型地址和密钥仍在网页配置，无需 `.env` 文件。

仓库只包含源代码与测试，不包含本地 `data/`、模型密钥、用户办公文件或虚拟环境。首次启动自动创建本机数据目录。

## 使用

1. 点击左侧“模型配置”，新增服务商、API Base URL（通常以 `/v1` 结尾）、模型名称及 API Key。使用支持工具调用的 OpenAI Chat Completions 兼容服务。
2. 点击“测试连接”，后端实际发送工具调用测试。自建无密钥服务可以留空 Key；编辑配置时留空保留原 Key。
3. 选择项目，上传 `.docx` / `.pptx`（单个不超过 20 MB）；上传后自动关联到输入框。
4. 输入任务，例如“根据上传方案生成六页汇报 PPT”。执行过程自动展示计划、工具操作、文件检查与成果卡片。
5. 点击卡片预览正文或按页查看 PPT 文字，下载真实 Office 文件。可在同一任务中继续要求修改第三页、替换 Word 文字。

## 第一版能力

- 项目和任务创建、重命名、切换、删除；SQLite 持久化对话、执行事件、模型配置和 Agent 状态。
- 模型增删改、默认模型、真实连接与工具调用测试；密钥只提交给后端，使用本机密钥加密存储，不返回前端、不存入浏览器。
- 真实 ReActAgent 自动工具执行，最大轮数设置，连续对话、停止、SSE 实时状态，刷新后重连运行中任务。
- Word 段落与表格读取、章节生成、正文和表格文字替换；PPT 页面和元素结构读取、基础生成、在现有文本框和普通形状上保留样式编辑。修改均另存新文件，保留原版。
- 每次生成后重新解析文件验证可读取，另有检查文字与页数的工具。
- 文件上传、关联、正文预览、下载与删除；删除工具等待网页批准/拒绝（10 分钟超时拒绝）。页面上的删除操作也需确认。文件只按当前项目内的 ID 访问，禁止任意路径访问。
- 原型的左侧导航、对话区、底部输入区、右侧预览与配置弹窗布局。

## 数据与运行边界

默认数据目录为 `data/`，包括 SQLite、加密密钥 `.secret` 和每项目工作区；可通过 `OFFICE_DATA_DIR` 指定其他目录。备份必须一起保存数据库、文件和 `.secret`，不要提交到 Git。本版仅供本机单用户运行，限制本机 Host 和同源访问，无登录与多用户权限管理；不要通过公网代理发布。不同项目可独立执行，同项目串行运行，避免删除与编辑冲突。

页面刷新不会停止后台任务；服务重启会标记中断，已生成文件保留，可发送新消息继续。审批不跨服务重启恢复。停止时已开始的单次文件写入可能会完成，已生成文件可从项目文件中查看。上传同名文件保留为独立记录，不直接覆盖。

## 验证

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
node --check frontend/app.js
node --check frontend/execution.js
node tests/test_execution.js
node tests/test_ui.js
```

集成测试使用真实 AgentScope 循环与独立的 OpenAI HTTP 测试响应，验证上传 Word → 工具读取 → 生成 Word/PPT → 下载 → 同任务修改，以及多份 PPT 参考选取、保留卡片样式编辑、跨 run 替换、局部编辑其他 ZIP 部件字节不变、溢出/重叠与复杂元素拒绝、旧内容残留检查、状态恢复、项目隔离、密钥脱敏、非法文件拒绝与审批等待。产品路径没有模拟模型或模拟成果。真实服务的网络、鉴权、模型兼容性与生成质量需要在网页配置自己的模型后验证。

## 尚未实现

- PPT 视觉渲染取决于本地可用的隔离渲染器；未配置或不可用时明确显示真实文件正文，不模拟幻灯片。
- 旧版 `.doc` / `.ppt`、复杂 Word 格式继承、任意 PPT 模板复刻、动画及在线可视化编辑。
- 服务中断后从某个工具步骤精确恢复；当前保留 Agent 会话状态和已生成文件。
- 多用户、后台调度、生产部署。长对话未实现自动压缩；达到模型上下文限制时需要新建任务。

接口文档：运行后访问 `/docs`。

## 执行记录与成果版本

- 执行事件增加轮次和工具调用关联 ID。页面按轮次归并同次工具开始、完成、成果或错误，主要步骤不再展示通用开始/结束提示。旧任务没有关联字段时按历史顺序兼容归并，不能精确还原旧日志中缺失的调用关系。
- 原始事件仍完整持久化。“查看执行记录”默认折叠，展开为简洁的纵向事件流；工具开始与完成归并为一个节点，时间弱化显示，不呈现技术编号或原始 JSON。后端原始日志不因展示归并而删减。
- 当前 Agent 提供 `inspect_ppt` 读取页码、元素 ID、文字、基础图形、字体、颜色、位置和尺寸。使用 `edit_ppt_elements` 在选定文件副本上更新指定元素，支持完整文本、跨 run 精确替换和位置尺寸微调。读取多份参考后，由 Agent 自主选择一份编辑基础，不拼接页面。
- `create_ppt` 继续支持无参考文件的基础生成；Agent 不再提供独立模板解析或模板生成工具，也不根据“模板”关键字强制进入另一套流程。旧版布局生成 Python 辅助函数仅作兼容保留，不作为本次参考编辑路径。
- 同任务同类型成果附带生成版本号和上一版本 ID，修改记录来源文件；最新成果突出显示，历史成果在对应轮次中折叠，均可下载和预览。旧成果由接口补充版本信息，无需数据库迁移。
- 预览按不可变文件 ID 缓存，并检查请求顺序，解决任务刷新和快速切换版本导致的旧内容问题。无法渲染时，PPT 从实际文件逐页提取正文、表格和组合文字，以中性内容页展示；渲染可用时显示对应文件 PDF，不显示模拟主题幻灯片。

额外前端回归验证：`node tests/test_execution.js`、`node tests/test_ui.js`。

## PPT 参考编辑

上传并关联 1～3 份 `.pptx`，用自然语言说明主要参考和辅助参考。例如：“以产品介绍 PPT 为基础，参考另一份材料，只替换前三页产品信息，保留原有图块和装饰”。Agent 会读取元素，自主选择基础文件，并另存成果。也可直接要求“只修改第三页功能介绍”。局部编辑不会清空形状或重新排版，未修改页与媒体、母版等 ZIP 部件保留原始字节内容。

编辑时检查目标文本保存一致性、预期新内容、明确禁止保留的旧内容，并报告其他元素中的相同旧文字。超长文字或新产生的明显文本框重叠会拒绝保存，Agent 可精简内容后重试。溢出检查是估计，不能替代 PowerPoint 排版检查。图片内文字、SmartArt、图表/表格修改、组合形状、母版文字、隐藏页编辑、动画和布局重构不支持；这些已有部件会保留，不宣称已修改。

可选真实渲染：后端支持通过 `OFFICE_PPT_RENDER_SCRIPT` 指定本机已安装的 Microsoft PowerPoint skill 的 `scripts/pptx_render.py` **绝对路径**。该脚本需要完整的同目录依赖，并会检查 Linux 上的 LibreOffice、bubblewrap 隔离环境；不是将任意上传脚本作为渲染器运行。启动示例：

```sh
export OFFICE_PPT_RENDER_SCRIPT=/absolute/path/to/microsoft-powerpoint/scripts/pptx_render.py
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

渲染可用时，右侧从当前文件 ID 请求 PDF，使用 LibreOffice 的真实输出；隐藏页仅显示正文，按可见页数映射 PDF 页码。按文件 ID 缓存渲染，快速切换时只更新对应文件，不串版本。渲染失败或当前 macOS 不满足隔离条件时，显示原因并回退到真实正文，可下载原文件查看。渲染不调用云端服务，不直接以未隔离的 LibreOffice 打开用户文件。字体、SmartArt 等与 PowerPoint 原生显示可能有差异。

## 执行状态与实时事件

执行区顶部显示后端确认的当前操作：任务接收、模型处理中、具名文件工具执行、等待审批、完成、失败或停止。AgentScope 的 reasoning/acting 钩子产生真实开始和结束事件，工具调用沿用框架原始调用 ID，并补充任务 ID、请求执行 ID、文件名及顺序号；达到执行次数上限后的模型总结也记录模型调用事件。工具完成后立即切回结果处理状态，再由真实模型开始事件切换到“模型处理中”，不会继续显示上一项已完成操作。

SSE 沿用已有接口，连接时发送完整快照，随后由实际事件唤醒并按顺序发送增量；重连重新获取快照。前端用顺序号和执行 ID 丢弃重复/过期更新，状态先绘制，成果元数据异步更新；断线只提示重连，不冒充停止。等待时长从真实阶段起始时间计算，15 秒无新事件时提示未收到新的进度，不推测具体动作。

主要步骤按每次用户请求分组，不展示技术轮次；同一次工具调用只占一个节点，同一文件多次读取在展示层合并，并保留次数与完整 Trace。展开记录显示按时间排列的操作说明、必要状态及简短错误，使用纵向 Timeline，不使用表格或多列布局，不向用户输出任务/请求/调用编号或原始事件。关联 ID 与完整 Trace 仅在后端保留；记录区域最高 260px 并内部滚动，默认折叠。审批、停止和最终成果入口保持原样。AgentScope 取消后返回的中断回复不会再被错误地标记为成功。

验证包括 `pytest` 的进行中 SSE/模型和工具阶段、失败与停止场景，以及前端重复/乱序更新、文件元数据慢请求、连接恢复与分组展示回归。另已用网页现有配置的真实模型在隔离临时工作区，经本地 HTTP/SSE 完成“读取两份参考 → 生成并检查三页 PPT → 只修改第三页”的实测，没有改动用户项目数据。当前未启用模型 token 级内容流，长模型请求期间展示真实模型处理状态与等待时长。

执行组件默认仅显示最近三项关键工具操作（另保留进行中及待审批操作）。详情保留本次请求内真实发生的操作，同一次工具或模型调用的开始、完成只更新一个节点。原始错误过于技术化时改为简明提示，完整错误仍存于后端。

## 目录

```text
backend/                  FastAPI、AgentScope、项目存储与办公工具
frontend/                 原生 HTML/CSS/JavaScript 工作台
scripts/start.sh          macOS/Linux 启动脚本
scripts/start.ps1         Windows PowerShell 启动脚本
tests/                    后端集成测试与前端回归检查
requirements.txt          运行依赖
requirements-dev.txt      开发及测试依赖
requirements.lock.txt     已验证环境的完整依赖快照
.github/workflows/ci.yml   GitHub 自动测试
```

GitHub Actions 使用 Python 3.12 运行离线测试及 Node.js 前端检查，不需要配置任何模型 Key，也不会调用付费模型服务。
