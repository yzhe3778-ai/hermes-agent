# Hermes 抖音需求研究工作台 V2 设计

状态：产品设计已由用户逐页确认，等待实施计划

目标分支：`SaaS1-2`

日期：2026-07-20

## 1. 结论

在现有“抖音获客”能力上建设一套研究优先、证据可追溯、人工审批的六页工作台：

1. 任务中心
2. 评论洞察
3. 对标账号
4. 需求雷达
5. 回复审核
6. 报告导出

底层继续使用已经落地的混合架构：

- MediaCrawler 负责批量读取公开作品和评论。
- Hermes Agent 负责结构化分析、知识库检索、草稿和解释。
- Hermes 内置浏览器负责保持操作账号登录态、直播只读监听和经人工批准的单次回复。
- Chrome DevTools MCP 仅用于开发诊断，不进入生产业务链路。

V2 不重写现有插件、数据库、Sidecar 生命周期或回复执行协议。它在现有能力上补充可比较的分析批次、公开对标账号、需求趋势、人工复核、导出预检和导出历史。

## 2. 与现有设计的关系

本设计扩展而不替代以下文档：

- `docs/superpowers/specs/2026-07-18-douyin-lead-acquisition-design.md`
- `docs/plans/2026-07-19-douyin-two-mode-sidecar-lifecycle-plan.md`
- `docs/capabilities/douyin-lead-acquisition-runbook.md`

上述文档仍是浏览器身份、许可边界、Sidecar 所有权、回复幂等和真实验收的权威来源。本设计负责 V2 产品信息架构、页面交互、分析数据和验收标准。

## 3. 目标与非目标

### 3.1 产品目标

- 登录一次后复用各自隔离的持久化会话，不要求用户每次导入 Cookie。
- 用户点击“开始采集”时按需启动 MediaCrawler Sidecar；打开页面本身只读，不启动服务或任务。
- 真实展示作品、评论、需求线索和分析覆盖率，不用“任务完成”掩盖零结果或部分结果。
- 从公开评论中识别可解释的需求，保留原文、来源作品和判断证据。
- 把单次采集结果沉淀为可比较的需求趋势，而不是只显示一次性的标签数量。
- Agent 只生成分析和草稿；人工审核文案，外部发送再单独审批。
- Excel 导出前核对任务范围、数量、字段和隐私，导出后能找到真实文件。

### 3.2 非目标

- 不自动私信、自动关注、自动点赞、自动送礼或执行支付。
- 不做无人值守批量回复。
- 不采集手机号、微信号、私信内容或非公开账号资料。
- 不绕过 CAPTCHA、登录墙、风控、速率限制或平台权限。
- 不共享 MediaCrawler 与 Hermes 内置浏览器的 Cookie 存储。
- 不把 MediaCrawler WebUI 直接嵌入产品。
- 不把 Chrome DevTools MCP 当作定时采集或回复的生产控制器。
- 未取得书面商业授权前，不对外商用 MediaCrawler 能力。

## 4. 方案选择

### 4.1 评估过的三种总体方案

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 继续扩张现有单页 | 改动小，复用直接 | 页面继续变长，任务、洞察、回复和导出状态互相干扰 | 不采用 |
| 六页工作台，共享数据与状态 | 用户路径清楚，可独立测试，可逐步交付 | 需要拆分前端和新增查询契约 | 采用 |
| Agent 聊天优先 | 灵活，开发演示快 | 状态不可观察，审批和证据难核对，不适合新手 | 仅作为辅助入口 |

### 4.2 已确认的页面方向

| 页面 | 已确认方向 | 核心决策 |
| --- | --- | --- |
| 任务中心 | 任务进度主区 + 右侧新建任务 | 采集状态和分析状态分开；服务故障给出下一步 |
| 评论洞察 | 证据表格 + 右侧详情 | 原评论、上下文、AI 证据和人工修正同屏 |
| 对标账号 | 单个公开账号深度研究 | 只研究公开内容，不建立私密用户画像 |
| 需求雷达 | 可比较批次趋势 | 同时显示支持数和支持率；部分批次默认排除 |
| 回复审核 | 审核队列 + 详情面板 | 文案批准不等于发送批准；未知结果只核验 |
| 报告导出 | 单页导出工作台 | 选任务、预览、字段和导出结果一屏完成 |

## 5. 信息架构

顶级导航固定为：

```text
任务中心 | 评论洞察 | 对标账号 | 需求雷达 | 回复审核 | 报告导出
```

直播监听不是新的顶级页面。它从任务中心的“实时互动与回复”入口进入任务详情，并把命中评论送入评论洞察和回复审核。

页面状态进入 URL 查询参数，支持刷新、返回和深链接：

```text
/douyin-lead-agent?view=tasks
/douyin-lead-agent?view=comments&job=<job_id>&comment=<comment_id>
/douyin-lead-agent?view=benchmarks&account=<account_id>
/douyin-lead-agent?view=radar&cohort=<comparison_key>
/douyin-lead-agent?view=replies&action=<action_id>
/douyin-lead-agent?view=reports&job=<job_id>
```

查询参数只保存选择和筛选，不保存 Cookie、完整评论正文、审批凭证或本地文件路径。

## 6. 总体架构

```mermaid
flowchart LR
    UI["Hermes Desktop 六页工作台"] --> CLIENT["DouyinLeadClient"]
    CLIENT --> API["/api/plugins/douyin-lead"]

    API --> COLLECTION["Collection Service"]
    API --> ANALYSIS["Analysis Run Service"]
    API --> BENCHMARK["Benchmark Research Service"]
    API --> RADAR["Demand Radar Service"]
    API --> REPLY["Draft and Reply Services"]
    API --> REPORT["Report Export Service"]

    COLLECTION --> MC["MediaCrawler Adapter"]
    MC --> SIDECAR["Managed Sidecar"]
    SIDECAR --> CPROFILE["douyin-crawler profile"]

    ANALYSIS --> AGENT["douyin-lead-agent"]
    BENCHMARK --> AGENT
    RADAR --> AGENT
    REPLY --> AGENT

    REPLY --> BROWSER["Desktop Browser Adapter"]
    BROWSER --> OPERATOR["douyin-operator partition"]

    COLLECTION --> DB[("douyin_lead.db")]
    ANALYSIS --> DB
    BENCHMARK --> DB
    RADAR --> DB
    REPLY --> DB
    REPORT --> DB

    COLLECTION --> RAW["JSONL 原始证据"]
    REPORT --> EXPORTS["本地 Excel 导出"]
```

### 6.1 模块边界

| 模块 | 只负责 | 不负责 |
| --- | --- | --- |
| Collection Service | 任务生命周期、Sidecar 准备、导入、去重、计数 | AI 判断和发送 |
| Analysis Run Service | 固定版本、固定范围的评论分析 | 修改原始评论 |
| Benchmark Research Service | 公开账号快照和公开作品指标 | 私密资料和联系方式 |
| Demand Radar Service | 可比较批次聚合和趋势 | 把不可比较样本拼成趋势 |
| Draft Service | 知识库依据、草稿版本、内容审批 | 外部发送权限 |
| Reply Service | 目标核对、短时批准、单次发送、回读 | 自动重发 |
| Report Export Service | 预检、字段清单、XLSX、导出记录 | Cookie 和私密字段 |

### 6.2 前端拆分

`index.tsx` 只保留工作台壳、顶级导航、全局状态和错误边界。页面按领域拆分：

```text
apps/desktop/src/app/douyin-lead-agent/
├── index.tsx
├── workspace-nav.tsx
├── queries.ts
├── workspace-error.tsx
├── task-center/
├── comment-insights/
├── benchmark-accounts/
├── demand-radar/
├── reply-review/
└── report-export/
```

共享 UI 使用现有 Button、Badge、Alert、Dropdown、Skeleton 和 Codicon，不建立第二套组件库，也不重建聊天界面。

## 7. 浏览器身份、登录和服务生命周期

### 7.1 两套身份

| 身份 | 存储 | 用途 | 启动方式 |
| --- | --- | --- | --- |
| 批量采集账号 | MediaCrawler 专用 Chrome `userDataDir` | 搜索、作品和评论只读采集 | “打开采集登录页”或显式“开始采集”按需准备 Sidecar |
| 实时操作账号 | Hermes `persist:` Electron partition | 登录、直播只读监听、经批准的单次回复 | “打开操作浏览器” |

两个身份永久隔离。系统保存“是否打开、是否通过真实任务验证、最后验证时间”等非秘密元数据，不读取或导出原始 Cookie。

### 7.2 用户可理解的状态

采集服务：

```text
未启动 -> 启动中 -> 已就绪/当前空闲 -> 正在采集 -> 正在停止 -> 错误
```

登录状态：

```text
尚未打开 -> 等待用户登录 -> 已保存/待任务验证 -> 已被真实任务验证 -> 错误
```

页面打开只执行健康检查。只有以下显式动作可以改变外部状态：

- 启动、重启或停止采集服务。
- 打开采集登录页。
- 开始采集任务。
- 打开操作浏览器。
- 开始直播监听。
- 批准并执行一次回复。

### 7.3 浏览器忙的恢复指引

遇到 `COLLECTOR_BROWSER_BUSY` 时，页面固定显示：

> 登录已经保存。请完全退出 Google Chrome for Testing；只关闭标签页不够。退出后点击“我已退出，重新检查”。

不得把此错误翻译成“网络连接失败”或要求用户重复扫码。

## 8. 数据模型

### 8.1 保留的现有表

继续使用：

- `collection_jobs`
- `collection_events`
- `content_items`
- `comments`
- `collection_job_content_items`
- `collection_job_comments`
- `leads`
- `reply_drafts`
- `reply_actions`
- `live_sessions`
- `live_events`
- `audit_events`

`douyin_lead.db` 仍是业务事实来源；Hermes `state.db` 只保存会话。原始证据继续写入 `$HERMES_HOME/douyin-lead/raw/`。

### 8.2 新增分析批次

#### `analysis_runs`

| 字段 | 含义 |
| --- | --- |
| `id`, `workspace_id` | 主键和租户 |
| `collection_job_id` | 来源任务 |
| `status` | `queued/running/completed/partial/failed/cancelled` |
| `model_ref` | 实际模型和提供商 |
| `taxonomy_version` | 需求分类版本 |
| `prompt_version` | 分析规则版本 |
| `trigger_kind` | `after_collection/manual/reanalysis` |
| `comparison_key` | 关键词、筛选、采集上限和版本生成的比较键 |
| `eligible_for_trend` | 是否允许进入趋势 |
| `input_count`, `analyzed_count`, `failed_count` | 分析覆盖率 |
| `started_at`, `completed_at` | 时间 |
| `error_code`, `error_message` | 稳定错误和可读信息 |

采集任务完成与分析批次完成严格分开。一个采集任务可以被不同模型或分类版本重新分析，不修改原始评论。

新建任务提供两个研究模式：

- `collect_and_analyze`：默认。用户点击“创建并开始”时同时授权本次只读采集和本地分析；采集成功后自动创建一个 `after_collection` 分析批次。
- `collect_only`：只采集公开证据。任务停在“已采集”，由用户后续点击“开始分析”。

自动创建分析批次属于用户已经明确启动的任务范围，不授予任何外部写权限。重新分析始终需要单独的显式动作。

#### `comment_insights`

每条记录绑定 `analysis_run_id + comment_id`，保存：

- 需求类型
- 意向程度
- 是否真实需求
- 置信度
- 证据片段
- 判断理由
- 风险标签
- 模型引用
- 创建时间

`leads` 继续作为当前可操作线索投影；历史和趋势使用 `comment_insights`，避免一次重评分覆盖历史。

#### `insight_reviews`

人工复核采用追加式记录：复核人、原值、新值、备注和时间。最新复核结果作为 UI 当前值，原始 AI 结果仍可追溯。

### 8.3 新增公开对标账号

#### `benchmark_accounts`

保存用户主动添加的公开账号目标：平台账号 ID、公开主页 URL、公开昵称、研究状态和创建时间。不保存联系方式或私信资料。

#### `benchmark_snapshots`

保存某次公开快照的主页可见指标、采集覆盖范围、数据时间和来源。指标缺失时保存 `null`，不猜测。

#### `benchmark_item_snapshots`

关联 `content_items`，保存当次可见点赞、评论等公开指标、采集时间和原始证据引用。同一作品允许多个时间快照。

V2 首版一次深度研究一个公开账号。跨账号比较留到后续，避免在数据覆盖不一致时给出虚假排名。

### 8.4 新增需求聚合

#### `demand_clusters`

每个聚类绑定一个 `analysis_run_id`，保存稳定 `cluster_key`、名称、摘要、支持数、支持率、平均置信度和风险分布。

#### `demand_cluster_members`

保存聚类与 `comment_insights` 的成员关系以及成员权重。所有聚合都能回到具体公开评论。

趋势不单独复制原始数据。`Demand Radar Service` 只对满足以下条件的批次聚合：

1. `eligible_for_trend=true`
2. `status=completed`
3. `comparison_key` 一致
4. 分类版本一致
5. 覆盖率达到配置阈值

部分批次默认排除。用户手动包含时，图表必须明显标记“部分数据”。

### 8.5 新增导出记录

#### `report_export_templates`

保存本地常用字段、工作表和隐私设置，不保存文件内容或用户完整路径。

#### `report_exports`

保存导出 ID、任务范围、分析批次、字段清单、计数清单、文件名、相对位置、大小、SHA-256、状态、错误码和时间。

导出文件默认写入 `$HERMES_HOME/douyin-lead/exports/` 或用户通过系统保存对话框选择的位置。前端只展示友好相对位置；打开文件和显示所在文件夹通过受限 Desktop IPC 完成。

## 9. 统一数据流

```mermaid
sequenceDiagram
    actor U as 用户
    participant UI as Desktop 工作台
    participant API as Douyin Lead API
    participant C as Collection Service
    participant M as MediaCrawler
    participant A as Analysis Service
    participant DB as SQLite/JSONL
    participant H as Hermes Agent

    U->>UI: 创建并开始任务
    UI->>API: POST /jobs + /start
    API->>C: ensure Sidecar ready
    C->>M: 执行只读采集
    M-->>C: 公开作品和评论
    C->>DB: 原始证据、标准化、去重、任务关联
    C-->>UI: 采集完成与真实计数
    C->>API: 按任务研究模式创建 analysis run
    API->>A: 固定范围和版本
    A->>H: 结构化分析
    H-->>A: 需求、置信度、证据和风险
    A->>DB: insights、clusters、coverage
    A-->>UI: 分析完成或部分完成
    U->>UI: 人工复核
    UI->>DB: 追加 review
```

关键规则：

- 采集完成不代表分析完成。
- 评论数不等于需求线索数。
- 0 条需求线索可以是有效分析结果。
- 0 个作品且 0 条评论不能只显示“完成”；必须显示“采集完成但无数据”和原因入口。
- 所有 AI 结论必须能回到具体公开证据。

## 10. 页面详细设计

### 10.1 任务中心

布局为 65% 当前任务与最近任务、35% 新建任务。

顶部状态条显示：

- 抖音采集账号：登录有效/待验证/需要登录
- 采集服务：已就绪、正在采集、未启动或错误
- 操作浏览器：已连接或未连接
- 研究模式：智能洞察或只读采集

当前任务使用五阶段：

```text
已创建 -> 正在采集 -> 已采集 -> AI 分析中 -> 待人工复核
```

“已采集”显示真实作品和评论数量；“AI 分析中”显示覆盖率和剩余数量。新建任务支持关键词、指定视频和公开创作者。页面进入、刷新和打开 Agent 均不能启动采集。

零结果任务显示“采集完成但无数据”，提供“查看原因”，不显示绿色成功。V2 不新增数据库任务状态；现有 `failed + COLLECTOR_EMPTY_RESULT` 在界面映射为这条专用业务提示，其他失败仍显示“采集失败”。

### 10.2 评论洞察

主区是证据表格，右侧是评论详情。表格列为：

- 评论内容
- 来源作品
- 互动
- 需求判断
- 证据
- 操作

右侧详情按顺序显示原评论与公开来源、二级回复上下文、AI 判断及证据、置信度、人工修正和备注。

批量操作只允许：

- 加入人工复核
- 标记为非需求
- 导出当前筛选

不允许从批量选择直接发送回复。生成回复草稿是单条证据动作，草稿仍进入回复审核。

### 10.3 对标账号

首版采用单个公开账号深度研究：

- 公开主页快照
- 采集覆盖范围与数据时间
- 作品列表和公开互动指标
- 内容主题、评论需求和表现差异
- 可追溯的代表作品与代表评论
- Agent 研究摘要草稿

“账号风格”“受众需求”等只能标记为基于公开内容的推断，并显示证据和置信度。页面不得展示手机号、地址、私信信息或跨站身份拼接。

### 10.4 需求雷达

需求雷达默认选择同一个 `comparison_key` 下最近多个已完成分析批次。

每个主题同时显示：

- 支持评论数
- 支持率
- 相比上一可比批次的变化
- 代表证据
- 覆盖率和数据时间

“数量上升但比例下降”必须如实显示，不能只用一个红绿箭头概括。AI 只生成“趋势解读草稿”；正式结论由用户编辑和确认。

部分批次、分类版本变化和采集范围变化默认从趋势排除，并在页面解释原因。

### 10.5 回复审核

布局为左侧审核队列、右侧详情工作区。

右侧固定顺序：

1. 原评论和公开来源
2. 上下文、知识依据和策略风险
3. 可编辑回复草稿和版本
4. 内容审批
5. 外部回复动作
6. 审计时间线

编辑草稿创建新版本并重新进入内容审核。内容批准只表示文案可用，不授予发送权限。

外部回复动作固定为：

```text
创建动作 -> 核对目标 -> 限时批准 -> 发送一次 -> 平台回读核验
```

批准有效期默认 5 分钟。`dispatched`、`verification_failed` 和 `unknown` 都不能再次发送；UI 只显示“只核验，不重发”。

### 10.6 报告导出

布局为 30% 数据来源、47% 导出前预览、23% Excel 设置。

左侧支持单任务或多任务合并，逐条分开展示采集和分析状态。中央显示作品、评论、需求线索、重复和无法关联计数，并预览作品、评论、需求线索和导出说明工作表。

右侧默认工作表：

1. 任务摘要
2. 作品
3. 评论
4. 需求线索
5. 字段说明

默认保留公开昵称和来源链接，不导出平台内部 ID；Cookie、凭据和私密资料永不进入字段清单。

导出前检查：

- 任务仍在采集：阻止导出。
- 数据计数不一致：阻止导出并要求刷新。
- 采集完成但分析未完成：允许用户等待完整报告，或明确选择导出部分分析；任务摘要必须标记。
- 采集结果全为 0：警告将生成空表并要求二次确认。
- 无法关联和重复记录：保留并标记，不静默丢弃。

成功或失败结果使用持久结果栏，不使用自动消失的 Toast。成功提供“打开文件”“打开所在文件夹”“重新导出”；失败保留原因和“重试导出”。

## 11. API 增量

保留现有 API，增加以下契约：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `POST` | `/analysis-runs` | 为一个已采集任务创建固定分析批次 |
| `GET` | `/analysis-runs` | 查询状态、版本和覆盖率 |
| `GET` | `/comment-insights` | 按任务、需求、置信度和复核状态分页查询 |
| `GET` | `/comment-insights/{id}` | 原评论、来源、上下文、AI 证据和人工记录 |
| `POST` | `/comment-insights/{id}/reviews` | 追加人工复核 |
| `POST` | `/comment-insights/reviews` | 对明确选择的记录执行批量内部复核 |
| `GET/POST` | `/benchmark-accounts` | 查询或添加公开对标账号 |
| `POST` | `/benchmark-accounts/{id}/runs` | 启动一次受限公开研究 |
| `GET` | `/benchmark-accounts/{id}` | 快照、作品和洞察 |
| `GET` | `/demand-radar` | 返回可比较批次、主题和趋势 |
| `POST` | `/report-previews` | 返回范围、工作表、字段和完整性检查 |
| `POST` | `/exports/xlsx` | 创建多任务 Excel 导出 |
| `GET` | `/exports` | 查询本地导出历史 |
| `GET` | `/exports/{id}/download` | 下载已生成文件 |

现有 `/jobs/{id}/exports/xlsx` 保留为单任务兼容入口，内部调用新的 Report Export Service。

任何 API 都不返回 Cookie、登录令牌、完整浏览器命令、用户完整本地路径或审批秘密。

## 12. 错误与恢复

### 12.1 展示层级

| 层级 | 例子 | 展示方式 |
| --- | --- | --- |
| 页面阻断 | 数据库不可用、配置缺失 | 页面顶部 Alert，说明修复动作 |
| 功能阻断 | Sidecar 未启动、操作浏览器未连接 | 对应区域内提示，不遮挡只读数据 |
| 任务错误 | 超时、空结果、页面结构变化 | 任务行保留状态、原因和安全重试 |
| 记录警告 | 低置信度、来源缺失、风险标签 | 行内状态和详情说明 |
| 外部动作不确定 | 发送后无法回读 | 进入 `unknown`，只允许核验 |

### 12.2 新增稳定错误码

建议新增：

- `ANALYSIS_INCOMPLETE`
- `ANALYSIS_VERSION_MISMATCH`
- `COMPARISON_NOT_ELIGIBLE`
- `BENCHMARK_UNSUPPORTED`
- `BENCHMARK_NOT_PUBLIC`
- `EXPORT_EMPTY`
- `EXPORT_COUNT_MISMATCH`
- `EXPORT_PATH_UNAVAILABLE`
- `EXPORT_FAILED`

前端流程判断只使用错误码；用户界面显示可读信息和下一步，不显示 Python 异常、堆栈或被截断的原始上游错误。

### 12.3 重试规则

- 健康检查和只读查询可以自动退避重试。
- 采集任务只在用户点击后启动或继续。
- 分析失败只重试未完成项，已完成结果按批次幂等保存。
- 导出失败可以用同一预览清单重试，不重复创建业务数据。
- 任何已经派发的回复都不能重发；重试按钮只能调用核验。

## 13. 权限、隐私和合规

- 所有采集限定公开页面和用户明确提供的目标。
- 未获得 MediaCrawler 商业授权时，固定 POC 限额和许可提示继续生效。
- 批量采集账号没有外部写权限。
- Agent 没有外部发送工具。
- 每次回复必须经过内容审批和独立短时外部审批。
- 网站设备权限继续默认拒绝；本功能不需要相机、麦克风、位置、USB、HID 或屏幕捕获。
- 日志和审计只保存必要的非秘密元数据，原始证据保留在本地隔离目录。
- Excel 导出只包含用户勾选的公开数据和 AI/人工判断；字段说明工作表解释每个推断字段。

## 14. 测试设计

### 14.1 Python 单元和集成测试

- 数据库迁移可从现有版本升级，重复执行无副作用。
- `analysis_runs` 状态机、覆盖率、幂等和版本固定。
- 同一评论在不同分析批次保留独立结果。
- 人工复核追加写入，不能覆盖原始 AI 结果。
- 对标账号只接受公开 HTTPS 主页，缺失指标保持 `null`。
- 需求趋势只纳入可比较的完整批次。
- Report Export Service 的工作表、字段、行数和隐私排除正确。
- 生成的 XLSX 可解压、工作表名称正确、表头冻结、行数与预览清单一致。
- API 鉴权、workspace 隔离和稳定错误码。
- 现有 Sidecar、采集、直播、草稿和回复防重测试保持通过。

### 14.2 TypeScript 和组件测试

- 顶级六页导航、URL 查询状态和返回行为。
- 页面挂载只读，不启动 Sidecar、采集、登录、直播或回复。
- 任务中心区分采集与分析状态，零结果不显示为普通成功。
- 评论筛选、详情、批量内部复核和单条草稿入口。
- 对标账号缺数据、部分数据和完成状态。
- 需求雷达支持数、支持率、覆盖率和不可比较提示。
- 回复文案审批、外部审批、倒计时、过期和“只核验”。
- 报告预览、阻断校验、字段隐私、导出结果持久栏。
- 错误边界不破坏其他只读页面。
- 桌面宽度和窄窗口不裁切主操作。

### 14.3 隔离端到端测试

使用临时 `HERMES_HOME`、临时 Electron `userData`、fake collector 和固定 JSONL：

1. 创建关键词任务并导入 3 个作品、58 条评论。
2. 重放同一 fixture，验证作品和评论不重复增长，任务关联保留。
3. 创建分析批次，验证完成、部分失败和重试覆盖率。
4. 人工修正一条洞察，验证 AI 原值和人工值都存在。
5. 生成需求聚类，验证成员能回到原评论。
6. 生成 Excel，验证 5 个工作表、预览计数和实际行数一致。
7. 创建草稿、批准文案、创建动作、使审批过期，验证不能发送。
8. 模拟已派发但回读未知，验证再次操作只调用 `verify`。

### 14.4 真实小样本冒烟测试

真实测试必须继续使用隔离 profile 和测试账号：

1. 启动 `hermes-dev-desktop start` 并核对实际监听和健康状态。
2. 第一次打开采集登录页完成扫码，完全退出 Chrome for Testing 后验证会话可复用。
3. 在 Sidecar 停止状态点击“开始采集”，验证服务按需启动。
4. 采集一个低风险关键词，不超过 3 个作品、每个不超过 20 条公开评论。
5. 在任务中心和评论洞察中看到同一真实计数和真实公开信息。
6. 导出 Excel，实际打开文件并核对工作表、表头和行数。
7. 若 MediaCrawler 当前能力支持公开创作者模式，再验证一个公开对标账号；否则 UI 必须显示能力不可用，不能伪造结果。
8. 直播只读监听执行 30 分钟，验证无重复事件、无发送动作。
9. 回复测试仅在用户再次明确批准的测试目标上执行一次；无法确认时保持 `unknown`，禁止重发。

### 14.5 完成证据

每个实施阶段必须保存：

- 测试命令与退出码
- 实际 HTTP 健康状态
- 任务 ID 和脱敏计数
- SQLite 查询计数
- XLSX 文件名、大小、SHA-256 和工作表行数
- 回复测试的审批、派发和回读审计；不保存 Cookie

“页面能打开”“任务显示完成”或“脚本退出码为 0”都不是单独的完成证据。

## 15. 可观察指标

所有指标默认只保存在本地：

- 采集任务成功率、空结果率、重复率和恢复次数
- 分析覆盖率、低置信度率和人工修改率
- 可比较批次数量和被排除原因
- 草稿批准率、审批过期数和平台核验率
- 导出成功率、预览与文件计数不一致次数

不把完整评论正文、Cookie 或账号凭据发送到遥测系统。

## 16. 实施边界和顺序

这是跨页面的产品总设计，不应被当作一个原子实施计划。用户批准本文档后，先为实施单元 1 编写详细实施计划；单元 1 真实验收通过后，再依次为后续单元编写各自计划，避免一次修改六个页面和全部数据模型。

本设计拆成以下可独立验收的实施单元：

1. **工作台壳与真实状态**：六页导航、任务中心、只读挂载和错误指引。
2. **分析批次与评论洞察**：新表、API、证据详情和人工复核。
3. **报告导出**：预览清单、多任务 XLSX、隐私字段和导出历史。
4. **公开对标账号**：适配器能力检查、单账号快照和深度研究。
5. **需求雷达**：可比较批次、聚类和趋势解读草稿。
6. **回复审核 UI 对齐**：在现有安全协议上完成已确认布局，不改变回复安全边界。
7. **真实运行验收**：登录持久化、按需 Sidecar、真实采集、Excel、直播 soak 和受控单次回复。

每个单元先完成契约和测试，再修改行为。前一单元没有真实证据时，不用 UI 占位假装后续功能已经可用。

## 17. 发布门槛

V2 进入可用状态必须同时满足：

1. 六页可独立打开并显示真实或明确空状态。
2. 页面挂载不产生外部副作用。
3. 采集与分析状态、评论与线索计数一致且可解释。
4. 登录状态在对应隔离 profile 中可持久复用，不传输 Cookie。
5. 需求趋势只使用可比较完整批次。
6. 评论洞察和对标结论都能回到公开证据。
7. 内容批准和发送批准保持分离。
8. `unknown` 回复结果无法再次发送。
9. Excel 预览计数与真实文件一致，隐私字段未出现。
10. 真实冒烟测试、自动化测试和审计证据全部通过。

## 18. 明确决策

- 产品对用户显示“抖音需求研究工作台”；侧栏可暂时保留“抖音获客”以兼容现有入口。
- MediaCrawler 是可替换的只读采集适配器，不是产品本身。
- 本地 SQLite 和原始 JSONL 是事实来源，Agent 输出是版本化分析结果。
- 评论洞察先服务研究和人工复核，再进入回复草稿。
- 对标账号只做公开内容研究，首版一次一个账号。
- 需求雷达必须展示支持数和支持率，部分批次默认排除。
- 回复发送永远是单次、短时批准、目标绑定和发送后回读。
- 报告首版只支持 Excel；不增加 PDF、CSV 或云端分享。
- V2 不以“功能越多”为完成标准，以真实数据、清楚状态、可追溯证据和可验证输出为完成标准。
