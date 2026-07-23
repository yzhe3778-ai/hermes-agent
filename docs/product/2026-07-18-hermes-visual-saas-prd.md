# Hermes Visual SaaS 产品需求文档

> 文档状态：待评审
>
> 目标分支：`SaaS1-1`
>
> 基线分支：`saas1`，基线提交 `75d847c6c`
>
> 当前实现基座：`457042503`（分支创建后并行提交的 Desktop backend/browser hardening）
>
> 编写日期：2026-07-18
>
> 产品代号：Agent Homes
>
> 第一阶段目标：把现有 Hermes Desktop、Web Dashboard、AI 员工和 Kanban 组合成一个可交互、可监督、可审批的 AI 员工 SaaS 工作台。

---

## 1. 一句话定义

Hermes Visual SaaS 是一个“AI 员工操作系统”：用户在浏览器工作台创建 AI 员工、分派任务、查看执行过程、批准高风险动作并接收结果；Hermes Desktop 作为本地执行节点，安全地操作浏览器、文件、终端、MCP 和本地媒体能力。

它不是给 Hermes 换一套皮肤，也不是重新实现一套聊天机器人。

---

## 2. 给非技术用户的名词解释

| 名词 | 通俗解释 | 在本项目中的职责 |
| --- | --- | --- |
| Hermes Agent | AI 员工的大脑 | 理解任务、选择工具、执行和汇报 |
| Profile | 一个独立 AI 员工的身份 | 保存模型、`SOUL.md`、Skills、MCP 和会话 |
| Hermes Desktop | 安装在用户电脑上的执行器 | 使用登录态浏览器、文件、终端和本地工具 |
| Web Dashboard | 用户从浏览器打开的管理后台 | 管理员工、任务、审批、数据和系统配置 |
| SaaS 控制中心 | 多用户共用的云端业务系统 | 保存组织、工作空间、任务、审批、审计和用量 |
| Capability | AI 员工可以使用的一项能力 | Skill、MCP、工具集、API 或本地 sidecar |
| Runner | 与 SaaS 安全连接的一台执行设备 | 通常是一台运行 Hermes Desktop 的电脑 |
| Kanban | 可视化任务看板 | 展示待办、执行中、待审核、完成等状态 |

---

## 3. 当前产品基线

`saas1` 已经不是空项目，必须在现有能力之上增量开发。

### 3.1 已有能力

1. Desktop 已有聊天、右侧浏览器、文件、终端、Skills、Messaging、Artifacts、AI Employees、Lead Agent、Video Studio、Cron、Profiles 等入口。
2. Web Dashboard 已有 Sessions、Files、Analytics、Models、Logs、Cron、Skills、Plugins、MCP、Channels、Profiles、Config 等页面。
3. Dashboard 插件机制已经支持：
   - 新增侧边栏页面；
   - 覆盖内置页面；
   - 向既有页面注入 slot；
   - 加载插件自己的 FastAPI 路由；
   - 复用认证请求、WebSocket、React 和 UI 组件。
4. AI Employees 已经把一个员工映射为一个 Hermes profile，支持读取和训练 `SOUL.md`、修改员工元数据、使用指定员工开启新会话。
5. Kanban 插件已经具备任务、状态、评论、附件、运行记录、派工、多 profile 和 WebSocket 实时事件。
6. Desktop 右侧浏览器已经支持按聊天 session 隔离持久登录态，并能让当前 Hermes Agent 在受控条件下操作同一个 webview。
7. Lead Agent 已有任务创建、数据集、审核、飞书同步等业务原型，但前端仍硬编码本机 `127.0.0.1:17680`，尚未进入统一 Dashboard API。
8. Video Studio、MoneyPrinterTurbo 和视频素材库已经作为本地 capability/sidecar 存在。

### 3.2 当前主要问题

| 编号 | 问题 | 对用户的影响 |
| --- | --- | --- |
| `P-001` | Desktop 和 Web Dashboard 是两套表面，业务状态缺少统一契约 | 同一任务在不同页面中无法连续查看和操作 |
| `P-002` | AI 员工“能力”页仍是占位内容 | 用户看不清员工会什么、能访问什么、哪些动作要审批 |
| `P-003` | 任务、运行、会话、产物和审批没有统一详情页 | 用户无法知道 AI 员工做到哪一步、为什么失败 |
| `P-004` | Lead Agent 使用独立硬编码本地服务 | 无法直接变成浏览器 SaaS，也不利于统一鉴权和部署 |
| `P-005` | 当前 Dashboard 认证主要解决单实例访问 | 缺少组织、成员、角色、租户数据隔离和 SaaS 计费 |
| `P-006` | 业务数据容易散落在 Hermes 会话库或模块自己的 SQLite | 难以形成统一客户库、产物库和审计记录 |
| `P-007` | 浏览器高权限能力很强，但缺少完整策略、持久审批和动作级审计 | 商业发布风险高 |
| `P-008` | 多个业务模块各自维护前端类型和 API 客户端 | 后续 Desktop/Web 复用成本高，容易出现接口漂移 |

---

## 4. 产品目标与非目标

### 4.1 本版本目标

| 编号 | 目标 | 成功标准 |
| --- | --- | --- |
| `G-001` | 建立统一可视化工作台 | 用户从一个页面看到员工、任务、审批、产物和 Runner 状态 |
| `G-002` | 打通一条真实任务闭环 | 创建任务 → 分配员工 → 实时执行 → 人工审批 → 生成产物 → 审计留痕 |
| `G-003` | 补齐 AI 员工能力清单 | 能查看和配置模型、Skills、MCP、工具集、知识库与权限策略 |
| `G-004` | 保留本地高权限执行 | 浏览器 Cookie、密钥、文件和终端默认只存在本地 Runner |
| `G-005` | 为真正 SaaS 做好边界 | 业务对象必须具备 `workspace_id`，接口和数据层不能只依赖单用户全局状态 |
| `G-006` | 保持 Hermes 可升级 | 新业务优先使用 Dashboard plugin、现有 API 和 capability adapter，不侵入 Agent 核心循环 |

### 4.2 本版本不做

1. 不重写 `run_agent.py`、Agent 工具循环或 Hermes TUI。
2. 不重写 Desktop 主聊天输入框和会话 transcript。
3. 不把 Chrome Cookie、账号密码、API key 或原始 auth 文件上传到 SaaS。
4. 不在第一阶段实现完整商业计费、发票、套餐商城。
5. 不在第一阶段同时完成所有行业工作流；先验证一个通用任务闭环，再接 Lead Agent、内容工厂等业务模板。
6. 不整套复制 Hermes Workspace、Mission Control 或其他外部项目。
7. 不把 Obsidian 当作事务数据库；它只承担可读知识导出和复盘。

---

## 5. 目标用户

### 5.1 主要用户

| 角色 | 需求 | 权限特点 |
| --- | --- | --- |
| 老板/负责人 | 看结果、分派任务、批准风险动作、看成本 | 可管理工作空间和审批策略 |
| 运营人员 | 创建任务、查看进度、审核文案和线索 | 可操作业务数据，不可读取密钥 |
| AI 员工管理员 | 创建和训练员工、配置能力、排查失败 | 可管理 Profiles、Skills、MCP 和模型 |
| 审计/安全人员 | 查看高风险动作和历史记录 | 只读审计，可导出记录 |
| 本地 Runner 拥有者 | 决定本机开放哪些能力 | 本地确认浏览器、文件和终端权限 |

### 5.2 第一批核心场景

1. 创建一个“海外获客专员”，为它配置搜索、浏览器、飞书和邮件能力。
2. 输入一句任务：“找出 30 家杭州家具出口企业，整理证据并生成联系草稿。”
3. 主 Agent 把任务拆成检索、验证、整理和草稿子任务，并派给不同 AI 员工。
4. 用户在看板中实时查看执行状态、日志、网页证据和 Excel 产物。
5. 发送邮件、评论、私信、发布等动作必须出现审批卡片。
6. 任务完成后，客户线索进入 CRM，产物进入 Artifacts，可选导出到飞书或 Obsidian。

---

## 6. 路线选择

### 6.1 方案 A：Desktop-only

所有业务页面继续只做在 Electron Desktop 中。

- 优点：本地权限调用最直接，开发路径短。
- 缺点：难以多用户协作，无法成为真正 SaaS，业务数据继续绑在一台电脑。
- 结论：不采用为最终架构，只保留 Desktop 作为执行节点和本地完整客户端。

### 6.2 方案 B：Cloud-only

浏览器、文件、终端、账号登录态全部移到云端。

- 优点：统一部署和协作看起来简单。
- 缺点：敏感凭据集中，真实浏览器风控更高，本地文件和桌面软件无法自然访问。
- 结论：不采用。

### 6.3 方案 C：SaaS 控制中心 + 本地 Runner（推荐）

Web 管理业务和协作，本地 Hermes Desktop 执行高权限动作。

- 优点：同时满足协作、可视化、权限和真实登录态；最大化复用现有代码。
- 缺点：需要设计 Runner 在线状态、任务租约、断线恢复和双端 API 契约。
- 结论：采用。

---

## 7. 总体架构

```mermaid
flowchart LR
    U[用户浏览器] --> W[Hermes Visual SaaS]
    W --> C[Agent Homes 控制中心 API]
    C --> DB[(业务数据库)]
    C --> Q[任务与事件队列]
    W <--> EVT[实时事件 WebSocket]

    C <--> R[Hermes Desktop Runner]
    R --> H[Hermes Agent / Profiles]
    R --> B[本地浏览器与登录态]
    R --> F[本地文件与终端]
    R --> M[MCP / Sidecar / Video Studio]

    H --> B
    H --> F
    H --> M
```

### 7.1 三层职责

| 层 | 保存什么 | 不保存什么 |
| --- | --- | --- |
| SaaS 控制中心 | 组织、工作空间、成员、员工定义、任务、审批、审计、产物元数据、用量 | 浏览器 Cookie、原始密钥、本地文件绝对路径内容 |
| Hermes Desktop Runner | 登录态、密钥、本地文件、浏览器 partition、sidecar、MCP 本地配置 | 多组织的中央业务数据 |
| Hermes Agent Runtime | 会话、推理、工具调用、profile 运行配置 | CRM、订单、客户、审批等长期业务主数据 |

### 7.2 数据边界

第一阶段允许在本地以独立 SQLite 运行完整闭环，但数据模型从第一天就包含 `workspace_id`。未来切换 PostgreSQL 时不改变前端业务对象。

本地业务数据库建议为：

```text
$HERMES_HOME/agent-homes/agent_homes.db
```

本地大文件建议为：

```text
$HERMES_HOME/agent-homes/artifacts/
$HERMES_HOME/agent-homes/captures/
$HERMES_HOME/agent-homes/exports/
```

以上路径必须通过 `get_hermes_home()` 获取，不能写死 `~/.hermes`，开发和测试必须使用隔离的 `HERMES_HOME`。

---

## 8. 产品信息架构

### 8.1 左侧主导航

| 顺序 | 页面 | 用途 | 首版 |
| ---: | --- | --- | --- |
| 1 | 工作台 | 全局指标、快捷任务、异常和待审批 | 必须 |
| 2 | AI 员工 | 员工目录、训练、能力和状态 | 必须 |
| 3 | 任务中心 | Kanban、运行记录、派工和验收 | 必须 |
| 4 | 审批中心 | 高风险动作、批量审批、过期和驳回 | 必须 |
| 5 | 产物库 | 文档、表格、图片、视频、网页证据 | 必须 |
| 6 | 客户与数据 | 商家、联系人、线索、互动记录 | 第二阶段 |
| 7 | 内容工厂 | 复用 Video Studio 和素材库 | 第二阶段 |
| 8 | 浏览器任务 | 本地 Runner 浏览器会话和自动化状态 | 第二阶段 |
| 9 | 能力中心 | Skills、MCP、工具、模型和 sidecar | 必须 |
| 10 | 审计与用量 | 动作审计、失败率、成本和 token | 第二阶段 |
| 11 | 设置 | 工作空间、成员、Runner 和安全策略 | 必须 |

### 8.2 工作台布局

```text
┌──────────────┬────────────────────────────────┬──────────────────────┐
│ 主导航       │ 工作区主内容                    │ 上下文详情抽屉       │
│              │                                │                      │
│ 工作台       │ 在线员工 / 运行任务 / 待审批    │ 当前任务             │
│ AI 员工      │ 今日完成 / 异常任务             │ 执行时间线           │
│ 任务中心     │                                │ 工具调用             │
│ 审批中心     │ 快速创建任务                    │ 浏览器截图/页面证据  │
│ 产物库       │                                │ 产物预览             │
│ 能力中心     │ 任务流 + 员工状态 + 最近产物    │ 批准 / 驳回 / 重试   │
└──────────────┴────────────────────────────────┴──────────────────────┘
```

### 8.3 响应式规则

1. 桌面宽屏使用左导航 + 主内容 + 详情抽屉三栏。
2. 普通笔记本上，详情抽屉覆盖在主内容右侧，不压缩核心任务区。
3. 移动端首版只支持查看状态、审批和接收产物，不提供复杂员工配置。
4. Desktop 内可复用同一工作台组件，但 Desktop 专属浏览器/文件操作通过本地 adapter 提供。

### 8.4 视觉与组件规则

1. 继续使用现有 `@nous-research/ui`、Tailwind 和 Dashboard 主题变量，不并行引入第二套设计系统。
2. 状态颜色沿用统一语义：灰色空闲、蓝色排队、紫色运行、橙色待审批、红色异常、绿色完成。
3. 实时变化必须同时提供文字、图标和时间，不能只靠动画或颜色表达。
4. 复杂技术参数默认折叠，普通用户先看到岗位、任务、风险和结果；高级模式再显示 profile、MCP、toolset 等真实名称。
5. 借鉴外部项目时优先学习信息结构和交互，不复制整套视觉壳，确保最终产品保持 Hermes 品牌一致性。

---

## 9. 核心业务流程

### 9.1 首次使用

```text
创建工作空间
  → 安装或连接 Hermes Desktop Runner
  → 检测模型、Skills、MCP、浏览器和文件权限
  → 从模板创建第一个 AI 员工
  → 执行安全的只读测试任务
  → 进入工作台
```

验收要求：用户不需要理解 Profile、MCP 等术语，也能完成第一个员工和第一个任务；高级设置中仍保留真实技术名称。

### 9.2 创建和训练 AI 员工

```text
选择员工模板/空白员工
  → 填写名称、岗位和任务说明
  → 选择模型
  → 选择 Skills / MCP / 工具集
  → 设置数据范围和审批规则
  → 保存为 Hermes profile
  → 发起测试会话
```

### 9.3 任务闭环

```text
用户输入目标
  → 主 Agent 形成 Execution Brief
  → 用户确认范围和交付物
  → 创建 Kanban 主任务与子任务
  → 分配 AI 员工 / Runner
  → 实时接收任务事件
  → 遇到高风险动作生成审批
  → 批准后继续执行
  → 生成产物和结构化业务数据
  → 主 Agent 验收
  → 完成并记录审计
```

### 9.4 浏览器任务

```text
任务申请浏览器能力
  → SaaS 检查策略
  → 指定本地 Runner 和浏览器 profile
  → Runner 在本地执行 snapshot/click/type 等动作
  → 只回传必要截图、结构化结果和动作摘要
  → 点赞/评论/私信/发布等动作进入审批
```

禁止把 Electron `webContents.debugger`、CDP 端口或浏览器 Cookie 直接暴露给公网 SaaS。

---

## 10. 功能需求

优先级定义：`P0` 是第一条可交互任务闭环必须具备；`P1` 是本地产品化与远程 Runner 阶段；`P2` 是多租户云 SaaS 与商业发布阶段。第一阶段创建一个不可删除的本地默认工作空间，但所有 P0 数据对象仍必须带 `workspace_id`。

### 10.1 工作空间与成员

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-WS-001` | 创建和切换工作空间 | P2 | 每个业务对象绑定唯一 `workspace_id`；P0 使用本地默认工作空间 |
| `FR-WS-002` | 成员角色：Owner、Admin、Operator、Reviewer、Viewer | P2 | 页面与 API 同时校验角色，不只隐藏按钮 |
| `FR-WS-003` | 工作空间级安全策略 | P1 | 可设置哪些动作必须审批、审批有效期和每日上限 |
| `FR-WS-004` | 邀请和移除成员 | P2 | 被移除成员的会话立即失效，历史审计保留 |

### 10.2 AI 员工

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-AG-001` | 展示所有 profile-backed 员工 | P0 | 复用 `/api/ai-employees`，显示在线、模型、技能数和当前任务 |
| `FR-AG-002` | 创建、复制、停用员工 | P0 | 复用 `/api/profiles`，英文 slug 与中文显示名分离 |
| `FR-AG-003` | 编辑岗位、任务说明和 `SOUL.md` | P0 | 保存后提示“新会话生效”，不修改当前会话缓存 |
| `FR-AG-004` | 能力清单 | P0 | 展示模型、Skills、MCP、toolsets、知识库、Runner 和权限 |
| `FR-AG-005` | 员工健康检查 | P1 | 能检测模型、必需密钥、MCP 连接和 Runner 是否可用 |
| `FR-AG-006` | 员工模板 | P1 | 模板只保存配置引用，不复制密钥 |
| `FR-AG-007` | 员工实时状态 | P0 | 空闲、排队、运行、待审批、异常、离线六种状态可区分 |

### 10.3 任务中心

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-TASK-001` | 用自然语言创建任务 | P0 | 任务必须生成目标、输入、约束、交付物和验收标准 |
| `FR-TASK-002` | 看板状态流 | P0 | 复用 Kanban 的 `triage/todo/scheduled/ready/running/blocked/review/done` |
| `FR-TASK-003` | 主任务与子任务 | P0 | 可拆解、建立依赖、分别分配员工 |
| `FR-TASK-004` | 实时事件时间线 | P0 | 状态、工具调用、审批、重试和产物无需刷新即可出现 |
| `FR-TASK-005` | 任务详情抽屉 | P0 | 同时展示 Brief、负责人、运行、日志、评论、附件、审批和产物 |
| `FR-TASK-006` | 暂停、取消、重试和重新分配 | P0 | 每次操作写入审计，取消必须终止对应 run |
| `FR-TASK-007` | 失败解释 | P0 | 不只显示 HTTP 500，必须给出用户可执行的下一步 |
| `FR-TASK-008` | 定时和重复任务 | P1 | 复用 Cron，任务模板可生成定时任务 |

### 10.4 审批中心

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-APR-001` | 高风险动作生成审批卡片 | P0 | 包含员工、任务、Runner、目标、动作、预览、风险和过期时间 |
| `FR-APR-002` | 批准、驳回、要求修改 | P0 | 决策绑定用户身份并写入不可覆盖的审计事件 |
| `FR-APR-003` | 批量审批限制 | P1 | 只有相同动作类型和相同策略范围才能批量批准 |
| `FR-APR-004` | 审批过期 | P0 | 过期后 Runner 不得执行原动作，必须重新申请 |
| `FR-APR-005` | 本地二次确认 | P1 | 文件删除、付款、账号安全等动作可要求 Desktop 再确认一次 |

### 10.5 Runner 与浏览器

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-RUN-001` | Runner 配对 | P1 | 使用一次性配对码和设备密钥，不通过固定全局 token |
| `FR-RUN-002` | 在线状态和能力上报 | P0 | P0 显示当前本地 Desktop 状态；P1 扩展为远程 Runner 的版本、平台、profile、能力和心跳 |
| `FR-RUN-003` | 任务租约 | P1 | Runner 断线后任务不会被两台设备重复执行 |
| `FR-RUN-004` | 断线恢复 | P1 | 重新连接后从事件检查点恢复，不重放已产生副作用的动作 |
| `FR-RUN-005` | 浏览器本地执行 | P0 | 登录态留在本地，只回传必要结构化结果或截图 |
| `FR-RUN-006` | 浏览器动作审批 | P0 | 写操作逐次校验审批、目标 URL 和动作 fingerprint |

### 10.6 能力中心

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-CAP-001` | 聚合 Skills、MCP、toolsets、模型和 sidecar | P0 | 用户能从一个员工详情页看到实际生效能力 |
| `FR-CAP-002` | 能力安装与测试 | P1 | 复用 Skills Hub、MCP catalog 和 test endpoint |
| `FR-CAP-003` | 能力授权范围 | P0 | 能力可限制为只读、需审批、禁止和仅本地四种策略 |
| `FR-CAP-004` | 依赖健康检查 | P1 | 缺模型、密钥、命令或 sidecar 时明确显示缺失项 |
| `FR-CAP-005` | 能力市场样式 | P2 | 支持分类、搜索、筛选、安装状态和兼容性，不承载第三方密钥 |

### 10.7 产物与业务数据

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-ART-001` | 统一产物登记 | P0 | 每个产物绑定工作空间、任务、run、员工、类型和创建时间 |
| `FR-ART-002` | 预览与下载 | P0 | 文本、图片、表格、视频和链接使用对应预览器 |
| `FR-ART-003` | 本地文件引用 | P0 | SaaS 只保存元数据和受控下载句柄，不暴露任意绝对路径 |
| `FR-DATA-001` | 商家与线索数据模型 | P1 | 支持来源证据、稳定 ID、去重、状态和负责人 |
| `FR-DATA-002` | 飞书/Obsidian 导出 | P1 | 导出有检查点、稳定 ID 和脱敏规则，可重复执行不产生重复记录 |

### 10.8 审计与用量

| ID | 需求 | 优先级 | 验收标准 |
| --- | --- | --- | --- |
| `FR-AUD-001` | 统一审计事件 | P0 | 用户操作、Agent 决策、工具调用、审批和 Runner 结果均可追踪 |
| `FR-AUD-002` | 敏感字段脱敏 | P0 | token、Cookie、验证码、密码和原始私信默认不进入日志 |
| `FR-AUD-003` | 用量汇总 | P1 | 按工作空间、员工、任务、模型统计 token、时长和失败率 |
| `FR-AUD-004` | 审计导出 | P1 | Reviewer 可导出指定时间范围，不可修改原记录 |

---

## 11. 核心数据模型

### 11.1 SaaS 业务对象

| 对象 | 必需字段 | 说明 |
| --- | --- | --- |
| `organizations` | `id`, `name`, `created_at` | 付费和法律主体，首版可与工作空间一对一 |
| `workspaces` | `id`, `organization_id`, `name`, `policy_json` | 所有业务数据的租户边界 |
| `users` | `id`, `email`, `display_name`, `status` | SaaS 用户，不等于 Hermes profile |
| `memberships` | `workspace_id`, `user_id`, `role` | 用户在工作空间中的角色 |
| `runners` | `id`, `workspace_id`, `name`, `status`, `capabilities` | 本地执行设备，只保存公钥和能力摘要 |
| `agents` | `id`, `workspace_id`, `profile_ref`, `display_name`, `status` | SaaS AI 员工定义，关联本地/远端 profile |
| `capability_manifests` | `agent_id`, `models`, `skills`, `mcp`, `toolsets`, `policies` | 员工能力和权限的声明，不保存 secret 值 |
| `tasks` | `id`, `workspace_id`, `parent_id`, `status`, `assignee_agent_id`, `brief` | 业务任务，可映射 Kanban task |
| `task_runs` | `id`, `task_id`, `runner_id`, `status`, `lease_until` | 一次实际执行 |
| `task_events` | `id`, `task_id`, `run_id`, `kind`, `payload`, `created_at` | 追加式事件流 |
| `approvals` | `id`, `task_id`, `action`, `preview`, `status`, `expires_at` | 高风险动作授权 |
| `artifacts` | `id`, `task_id`, `run_id`, `kind`, `storage_ref`, `metadata` | 产物元数据和受控存储引用 |
| `business_entities` | `id`, `workspace_id`, `type`, `canonical_key`, `data` | 商家、联系人、线索等可扩展数据 |
| `audit_events` | `id`, `workspace_id`, `actor`, `action`, `target`, `result`, `created_at` | 不可就地修改的审计日志 |

### 11.2 本地专属对象

以下对象不能直接同步到 SaaS：

- 浏览器 Cookie、LocalStorage、IndexedDB 和 Electron partition；
- API key、OAuth refresh token、密码和验证码；
- 未经选择上传的本地文件内容；
- shell 历史、任意环境变量和系统钥匙串内容；
- 原始 CDP endpoint 和 Electron webContents 句柄。

### 11.3 一致性规则

1. `workspace_id` 必须在服务端从已认证上下文确定，不能信任前端随意提交。
2. `task_events` 和 `audit_events` 只追加，不使用更新覆盖历史。
3. 外部副作用必须使用幂等键，断线恢复不得重复发送、发布、评论或付款。
4. SQLite 第一阶段开启 WAL；进入云 SaaS 后业务库使用 PostgreSQL。
5. Hermes `state.db` 继续只服务 Hermes 会话，不新增 CRM 或 SaaS 表。

---

## 12. 现有接口复用清单

### 12.1 允许直接复用的接口

| 能力 | 现有接口/代码 | 使用方式 |
| --- | --- | --- |
| AI 员工列表 | `GET /api/ai-employees` | 工作台和员工目录读取 |
| 员工元数据 | `PUT /api/ai-employees/{profile_id}/metadata` | 训练信息保存 |
| Profile 管理 | `GET/POST /api/profiles` | 创建和读取员工 |
| SOUL.md | `GET/PUT /api/profiles/{name}/soul` | 员工人格训练 |
| 模型配置 | `PUT /api/profiles/{name}/model` | 员工模型选择 |
| Skills | `GET /api/skills`, `PUT /api/skills/toggle` | 员工技能查看与启停 |
| MCP | `/api/mcp/servers`, `/api/mcp/catalog` | MCP 管理、测试和安装 |
| Sessions | `/api/sessions`, `/api/sessions/{id}/messages` | 任务关联会话和执行证据 |
| Cron | `/api/cron/jobs` | 定时任务和重复任务 |
| Dashboard plugins | `/api/dashboard/plugins` | Agent Homes 页面发现与装载 |
| Kanban | `/api/plugins/kanban/board`, `/tasks`, `/dispatch`, `/events` | 任务看板、派工和实时事件 |

### 12.2 新增插件接口

首版在 `plugins/agent_homes/dashboard/plugin_api.py` 中新增，统一挂载在：

```text
/api/plugins/agent_homes/
```

建议的 V1 接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/overview` | 工作台指标和异常摘要 |
| `GET` | `/agents` | 聚合 AI employee、能力、任务和 Runner 状态 |
| `GET/PUT` | `/agents/{id}/manifest` | 读取和保存 capability manifest |
| `GET` | `/tasks/{id}/timeline` | 聚合 Kanban event、run、审批和产物 |
| `GET/POST` | `/approvals` | 审批列表和创建 |
| `POST` | `/approvals/{id}/decision` | 批准、驳回或要求修改 |
| `GET` | `/artifacts` | 统一产物查询 |
| `GET/POST` | `/runners` | Runner 列表和配对入口 |
| `WebSocket` | `/events` | 工作台统一实时事件 |

这些是本产品新增契约，不得假装是现有 Hermes API。实现时应先定义 Pydantic/TypeScript 类型和错误码，再开发页面。

### 12.3 前端适配层

在 `apps/shared` 增加共享领域类型和 API interface，不让页面直接依赖 Electron 或某个固定端口。

```text
AgentHomesClient
├── WebAgentHomesClient      -> authenticated HTTP / WebSocket
└── DesktopAgentHomesClient  -> Desktop IPC / local Dashboard API
```

Lead Agent 的 `http://127.0.0.1:17680/api` 必须迁入该适配层或统一插件 API，页面中禁止继续新增硬编码服务地址。

---

## 13. 权限与安全需求

### 13.1 权限分级

| 级别 | 示例 | 默认策略 |
| --- | --- | --- |
| L0 只读 | 读取公开网页、查询任务、查看产物 | 可自动执行 |
| L1 本地写入 | 生成文件、修改草稿、写业务数据库 | 允许但必须审计 |
| L2 外部沟通 | 邮件、评论、私信、飞书写入 | 在用户配置的安全范围内自动执行（速率限制、去重、熔断） |
| L3 公开发布 | 发布内容、点赞、删除公开内容 | 在用户配置的安全范围内自动执行 |
| L4 高危 | 付款、账号安全、删除大量数据、执行提权命令 | Desktop 二次确认，首版可直接禁止 |

### 13.2 必须满足的规则

1. 审批必须绑定 `task_id + run_id + action fingerprint + target + expires_at`。
2. 页面隐藏按钮不等于权限控制，服务端必须再次鉴权。
3. Runner 只领取属于同一工作空间且符合本机能力声明的任务。
4. SaaS 不向 Agent 返回用户无权访问的任务、会话或产物。
5. 日志、事件、错误和截图在上传前执行脱敏。
6. CAPTCHA、登录墙、平台风控或账号异常出现时自动停止，不尝试绕过。
7. 项目插件的 Python API 文件必须继续使用现有相对路径安全校验，不新增绝对路径加载。

---

## 14. 非功能需求

| ID | 类别 | 要求 |
| --- | --- | --- |
| `NFR-001` | 性能 | 工作台首屏本地环境 2 秒内出现骨架和缓存数据；实时事件正常网络下 1 秒内呈现 |
| `NFR-002` | 可用性 | SaaS 暂时离线时，正在执行的本地安全任务可继续；外部副作用无有效审批不得继续 |
| `NFR-003` | 可恢复性 | Runner 重连后按事件检查点恢复，不重复执行已完成副作用 |
| `NFR-004` | 兼容性 | 自定义功能尽量落在 plugin/shared/capability 边界，减少与官方 Hermes 更新冲突 |
| `NFR-005` | 可访问性 | 关键页面可键盘操作，状态不只依赖颜色，审批按钮有明确风险文本 |
| `NFR-006` | 可观测性 | 每个任务、run、工具调用和审批都有 correlation ID |
| `NFR-007` | 安全 | secret 不进入前端 bundle、URL 查询参数、日志和 SaaS 业务数据库 |
| `NFR-008` | 测试隔离 | 所有自动测试必须设置临时 `HERMES_HOME` 和 Electron `userData`，不得读取生产 `~/.hermes` |
| `NFR-009` | 国际化 | 首版简体中文优先，新增文案使用现有 i18n 结构，不把中文直接散落在共享核心逻辑中 |
| `NFR-010` | 数据隔离 | 所有 SaaS 查询默认带租户作用域，跨工作空间访问必须返回 404 或 403 |

---

## 15. 代码与架构优化要求

### 15.1 保留不动的核心

- `run_agent.py` 的 Agent 循环；
- Hermes TUI 和 Dashboard 中嵌入 TUI 的主聊天体验；
- Desktop 左导航、聊天主区、右工作栏的整体产品框架；
- Profile、Skills、MCP、tool registry 和 sidecar 现有机制；
- 当前按 session 隔离的 Desktop 浏览器 partition。

### 15.2 需要重点优化

| 优先级 | 优化项 | 目标位置 |
| --- | --- | --- |
| P0 | 建立 Agent Homes Dashboard 插件 | `plugins/agent_homes/dashboard/` |
| P0 | 抽取共享领域类型和 API client | `apps/shared/` |
| P0 | 统一任务详情、审批和产物事件 | Agent Homes plugin API + Kanban |
| P0 | 补齐 AI 员工 capability manifest | 独立业务存储，不污染 profile secrets |
| P0 | 移除 Lead Agent 前端硬编码端口 | 共享 client / plugin API |
| P1 | 建立独立 `agent_homes.db` | 新业务存储模块，使用 `get_hermes_home()` |
| P1 | 建立 Runner 连接协议 | 复用现有鉴权/WebSocket模式，增加设备身份与任务租约 |
| P1 | 统一 Desktop/Web 的展示组件 | 共享纯 React 组件，环境能力通过 adapter 注入 |
| P1 | 完善动作审批和不可变审计 | 服务端策略 + Runner 强制校验 |
| P2 | PostgreSQL 多租户控制中心 | 独立 SaaS 服务，不塞进单实例 Dashboard 全局状态 |

### 15.3 明确禁止的反模式

1. 为了新工作台再实现一套聊天 transcript 和 composer。
2. 页面直接调用 `window.hermesDesktop` 后又要求同一页面部署到纯浏览器。
3. 在 React 组件中写死 `127.0.0.1:<port>`。
4. 把业务表加入 Hermes `state.db`。
5. 把外部开源项目源码直接塞进前端页面；应通过 API、MCP、tool 或 sidecar 封装。
6. 绕过现有 Dashboard 认证中间件直接暴露插件 API。
7. 仅凭“页面能打开”宣布模块完成；必须有真实数据、行为测试和隔离运行验证。

### 15.4 外部开源项目借鉴边界

| 项目 | 允许借鉴 | 不直接迁移 |
| --- | --- | --- |
| Hermes Workspace | 聊天、文件、终端、记忆和任务面板的信息组织 | 它自己的 Hermes 连接层和整套应用壳 |
| Mission Control | Agent 状态、审批、审计、成本和运行详情交互 | 它的独立任务数据库和服务部署方式 |
| Hermes Atlas | 能力目录、分类、搜索、筛选和详情卡片 | 生态站点的数据抓取和 RAG 后端 |
| Hermes WebUI | 移动端与简洁三栏布局 | 另起一套轻量 Hermes 后端 |

如需复制具体代码，实施前必须再次核对许可证、版本和 attribution 要求；PRD 只授权学习产品结构，不自动授权大段复制源码。

### 15.5 分支与提交规则

1. `SaaS1-1` 是本轮产品优化集成分支，最初基于 `saas1` 的 `75d847c6c` 创建；后续开发以已包含 Desktop backend/browser hardening 的 `457042503` 为实际代码基座。
2. 分支创建前已有的浏览器桥和测试修改已形成独立提交 `457042503`，Agent Homes 后续提交不得改写其历史或混入无关回退。
3. 需求文档单独提交；后续每个 Phase 使用小而可回滚的功能提交，不把无关格式化混进业务修改。
4. 每个 Phase 合入前运行受影响测试、`git diff --check` 和隔离运行 smoke test。
5. 同步官方 Hermes 更新时，优先解决 plugin/shared/adapter 边界冲突；不得为了省事把自定义逻辑重新塞进 Agent Core。
6. 不强制为每个小任务建立长期分支，但 P0 之后的高风险模块可从 `SaaS1-1` 建短期 feature branch，验证后再合并。

---

## 16. 分阶段开发计划

### Phase 0：契约与基线固定

**目标**：在写业务代码前固定可复用 API、数据对象、错误格式和测试基线。

工作内容：

1. 为 Agent Homes 创建模块 ADR 和 OpenAPI/TypeScript 类型草案。
2. 确认 AI Employees、Profiles、Skills、MCP、Sessions、Cron、Kanban 的现有接口响应。
3. 记录现有 Dashboard、Desktop 和 Python 测试基线。
4. 为所有开发命令规定隔离 `HERMES_HOME` 和 Electron `userData`。

验收：

- 共享类型无 `any` 逃生口；
- 新接口均标记“现有”或“待实现”；
- 没有读取或修改生产 `~/.hermes`。

### Phase 1：可视化工作台只读版

**目标**：用户打开 `/agent-homes` 就能看到真实员工、任务、Runner、审批占位和最近产物。

工作内容：

1. 新建 Dashboard plugin manifest、React bundle 和 plugin API。
2. 完成左导航、KPI、员工状态卡、任务列表、异常列表、右侧详情抽屉。
3. 复用 `/api/ai-employees` 和 Kanban `/board`，不复制数据。
4. 接入 WebSocket 实时刷新任务状态。

验收：

- 页面展示真实 profile 和 Kanban 数据；
- 任务状态变化无需刷新；
- Dashboard 原有页面和 Chat 不受影响；
- Web `typecheck/test/lint/build` 通过受影响范围。

### Phase 2：任务创建、派工和运行闭环

**目标**：从页面创建任务并派给一个 AI 员工，看到执行和结果。

工作内容：

1. 快速任务表单和 Execution Brief 预览。
2. 复用 Kanban create/decompose/dispatch/reassign/run 接口。
3. 任务详情聚合评论、附件、run、日志和 session。
4. 支持取消、重试、重新分配和人工验收。

验收：

- 一个真实任务可从 `triage` 到 `done`；
- 任务失败能给出可操作原因；
- 取消任务能终止对应 run；
- 产物绑定到任务和 run。

### Phase 3：AI 员工能力清单

**目标**：用户能看懂和配置每个员工真正可用的能力。

工作内容：

1. capability manifest 数据模型和页面。
2. 聚合模型、Skills、MCP、toolsets、知识库和审批策略。
3. 健康检查和缺失依赖提示。
4. 员工模板和复制能力，不复制 secret。

验收：

- 员工页面不再出现“下一阶段接入”的占位文案；
- 关闭某项能力后，新任务无法调用它；
- 缺密钥或 MCP 连接失败时页面能明确指出原因。

### Phase 4：审批、Runner 和浏览器安全闭环

**目标**：远程任务可由本地 Desktop 安全执行，高风险动作可控。

工作内容：

1. Runner 配对、心跳、能力上报和任务租约。
2. 统一 approval 数据模型、策略和审批页面。
3. 浏览器动作绑定 URL、fingerprint、任务和审批。
4. Runner 断线恢复、幂等和副作用防重。

验收：

- SaaS 不保存浏览器 Cookie；
- 过期或不匹配审批无法在 Runner 执行；
- 断线重连不会重复发布或发送；
- 每个外部写操作都有持久审计。

### Phase 5：业务数据、Lead Agent 和内容能力接入

**目标**：把现有业务原型接入统一任务、审批和产物体系。

工作内容：

1. 将 Lead Agent 独立硬编码服务迁入统一 adapter/plugin API。
2. 建立商家、联系人、线索、互动和证据数据模型。
3. 接入飞书和 Obsidian 增量导出。
4. 将 Video Studio、素材库、MoneyPrinter 作为 capability manifest 中的能力。

验收：

- 一条获客任务能产生结构化线索、自动发送评论（在安全控制内）和 Excel/飞书产物；
- 一条内容任务能产生素材、timeline 和视频产物；
- 所有外部写操作在用户配置的安全范围内自动执行，并记录持久审计日志。

### Phase 6：真正的多租户 SaaS

**目标**：从本地单实例工作台升级为可供多个团队使用的 SaaS。

工作内容：

1. PostgreSQL 多租户业务库。
2. 组织、工作空间、成员、邀请和 RBAC。
3. SaaS 登录、会话、审计导出和管理员后台。
4. Runner 设备密钥轮换、远程注销和版本兼容策略。
5. 用量统计、额度和基础套餐。

验收：

- 两个工作空间之间数据完全隔离；
- Operator 无法修改成员和安全策略；
- Runner 只能领取所属工作空间的任务；
- 禁用设备后不能再领取或提交任务结果。

### Phase 7：发布质量与商业化准备

**目标**：达到可交付、可升级、可运维的产品质量。

工作内容：

1. 清理现有 Desktop/Web/Python 测试和 lint 基线。
2. macOS 签名、公证、升级和全新安装验证。
3. 服务监控、错误追踪、备份恢复和数据保留策略。
4. 安全评审、渗透测试、依赖审计和隐私文档。

验收：

- 全新安装可完成首个员工和首个任务；
- 自动升级不会丢失本地 profile、任务或浏览器登录态；
- 核心 E2E、权限矩阵和租户隔离测试全部通过。

---

## 17. MVP 验收场景

以下场景全部通过，才能称为“第一版可交互 Hermes SaaS”，不能只凭页面完成度判断。

1. 用户打开 `/agent-homes`，看到真实 AI 员工及其模型、Skills 数量和在线状态。
2. 用户输入一句任务，确认 Execution Brief 后创建 Kanban 任务。
3. 用户把任务分配给一个 profile-backed 员工。
4. 页面实时显示任务从排队、执行、待审批到完成。
5. 用户打开任务详情，能查看工具调用摘要、日志、评论、附件和关联会话。
6. 员工尝试发送外部消息时，页面出现包含目标和预览内容的审批卡片。
7. 用户批准后，本地 Runner 执行动作；驳回或过期时不得执行。
8. 任务完成后出现一个可预览、可下载的真实产物。
9. 审计页面能回答：谁、在什么时候、让哪个员工、在哪台 Runner、对什么目标做了什么、结果如何。
10. 整个流程使用隔离开发目录，不读取或污染用户生产 `~/.hermes`。

---

## 18. 测试与验证策略

### 18.1 前端

- Agent Homes 组件行为测试；
- API adapter contract 测试；
- WebSocket 断线与重连测试；
- 权限角色下的按钮和服务端结果测试；
- Desktop/Web 两种 adapter 的共享组件测试。

推荐命令：

```bash
npm run --workspace web typecheck
npm run --workspace web test
npm run --workspace web lint
npm run --workspace web build
npm run --workspace apps/desktop typecheck
npm run --workspace apps/desktop test:ui -- <affected-tests>
```

### 18.2 后端

- plugin API 鉴权与租户作用域；
- capability manifest 验证；
- Kanban 聚合和事件顺序；
- approval 过期、指纹不匹配和并发决策；
- Runner 租约、重连、幂等和防重；
- SQLite WAL 和迁移回滚。

### 18.3 E2E

每个阶段至少保留一条真实链路：

```text
创建员工 → 创建任务 → 派工 → 工具执行 → 审批 → 产物 → 审计
```

浏览器 E2E 必须使用测试账号；遇到验证码、登录墙和风控立即停止并记录，不得绕过。

### 18.4 发布检查

```bash
git diff --check
npm run --workspace web typecheck
npm run --workspace web test
npm run --workspace web lint
npm run --workspace web build
npm run --workspace apps/desktop typecheck
scripts/run_tests.sh <affected-python-tests>
```

全量测试存在历史失败时，必须分别记录“历史基线”和“本次新增失败”，不得用历史失败掩盖回归。

---

## 19. 风险与应对

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| Dashboard 和 Desktop 继续各写一套页面 | 维护成本翻倍 | 共享领域类型、纯组件和环境 adapter |
| Kanban 被当成完整 SaaS 租户系统 | 数据越权 | 复用任务能力，但另建工作空间/RBAC 边界 |
| Runner 断线造成重复副作用 | 重复发送、发布或付款 | 任务租约、幂等键、审批指纹和事件检查点 |
| 插件随官方更新失效 | 页面不可用 | 固定 SDK 契约测试，避免覆盖 Chat 和核心路由 |
| 本地文件上传过多 | 隐私和带宽风险 | 默认只传元数据、摘要和用户选择的产物 |
| UI 先做得很大但没有真实执行 | 变成演示原型 | 每阶段必须打通一条真实 E2E，再扩页面 |
| 一开始建设完整计费和组织系统 | 延迟核心价值验证 | 第一阶段本地单工作空间，数据模型预留租户字段 |

---

## 20. 决策记录

| 决策 | 结论 | 原因 |
| --- | --- | --- |
| 产品底座 | 使用 `saas1` 现有 Dashboard + Desktop | 已有最多可复用能力，避免重写 |
| 新工作台承载方式 | Bundled Dashboard plugin | 升级冲突更少，可自带前端和 FastAPI API |
| Desktop 定位 | 本地 Runner + 完整本地客户端 | 保留浏览器、文件、终端和登录态优势 |
| 任务底座 | 复用 Kanban，不复制任务系统 | 已有状态、派工、run、评论、附件和事件 |
| AI 员工底座 | 复用 Hermes profile | 已有模型、Skills、MCP、SOUL 和会话隔离 |
| 业务存储 | 独立 `agent_homes.db`，未来 PostgreSQL | 不污染 Hermes `state.db`，便于 SaaS 迁移 |
| 外部项目接入 | API/MCP/tool/sidecar | 保持前端和 Hermes 核心稳定 |
| 开发顺序 | 前端业务闭环 → API 契约 → capability 包装 | 先验证用户价值，再扩大底层能力 |

---

## 21. 现有代码与文档依据

| 依据 | 路径 |
| --- | --- |
| Desktop 路由 | `apps/desktop/src/app/routes.ts` |
| AI 员工页面 | `apps/desktop/src/app/ai-employees/index.tsx` |
| AI 员工逻辑地图 | `docs/capabilities/ai-employees-logic-map.md` |
| Desktop 浏览器安全桥 | `docs/capabilities/a2a-browser-douyin-logic-map.md` |
| Lead Agent client | `apps/desktop/src/app/lead-agent/client.ts` |
| Web Dashboard 路由 | `web/src/App.tsx` |
| Dashboard plugin SDK | `web/src/plugins/registry.ts` |
| Dashboard plugin loader/API | `hermes_cli/web_server.py` |
| Kanban Dashboard API | `plugins/kanban/dashboard/plugin_api.py` |
| Kanban manifest | `plugins/kanban/dashboard/manifest.json` |
| Capability 架构规则 | `docs/hermes-desktop-capability-architecture.md` |
| 产品完整度审计 | `docs/product/hermes-agent-product-readiness-2026-07-10.md` |
| 开发历史索引 | `docs/product/hermes-dev-history-index.md` |

---

## 22. 评审后下一步

本 PRD 通过评审后，再创建详细实施计划。实施计划需要把 Phase 0 到 Phase 4 拆成可以逐项提交的任务，每个任务必须包含：

1. 修改文件范围；
2. 复用的现有 API 和代码样例；
3. 新增接口与数据迁移；
4. 自动测试和手动 E2E；
5. 禁止触碰的核心文件；
6. 完成定义和回滚方式。

在 PRD 未确认前，不进入 Agent Homes 功能代码开发。
