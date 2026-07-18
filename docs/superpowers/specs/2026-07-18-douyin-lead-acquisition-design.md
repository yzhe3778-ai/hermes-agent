# Hermes 抖音获客工作台设计

## 1. 目标

在 Hermes Desktop 内增加一个独立的“抖音获客”工作台，把以下能力组成一条可观察、可暂停、可审核的业务链路：

1. 按关键词检索抖音作品并采集公开评论。
2. 将评论标准化、去重、聚类并识别潜在线索。
3. 结合用户配置的知识库生成回复草稿。
4. 使用 Hermes 内置浏览器保持抖音登录态、监听指定直播间的新评论。
5. 在真正向抖音发送回复前，重新核验页面、目标评论和审批凭证。
6. 保存任务、线索、草稿、审批、执行结果和审计证据。

第一条可交付链路是：

```text
创建关键词任务
→ MediaCrawler 只读采集
→ 标准化和去重
→ Hermes Agent 评分
→ 生成知识库回复草稿
→ 人工审核
→ 内置浏览器定位原评论
→ 单次审批
→ 回复一次
→ 回读页面核验
```

本功能服务于公开内容调研、客户需求识别和经人工确认的公开回复，不实现验证码绕过、批量骚扰、自动私信或规避平台风控。

## 2. 已确认的产品形态

新增独立一级页面“抖音获客”，不把 MediaCrawler 的 WebUI 嵌入 Hermes，也不继续扩张现有“企业获客”页面。现有页面可在后续通过统一的 `business_entities`/lead adapter 汇总已筛选线索，但两个工作流在首版保持隔离。

页面包含六个区域：

1. **运行准备**：抖音操作账号登录态、MediaCrawler 连接、知识库、Desktop Runner 和商业许可状态。
2. **任务创建器**：关键词、时间范围、作品上限、评论上限、排除词、目标画像、语言和回复语气。
3. **采集任务**：排队、运行、暂停、失败、完成进度和可读日志。
4. **线索池**：评论证据、来源作品、意向分、风险标签、去重关系和负责人决策。
5. **直播监听**：指定直播间、连接状态、事件流、命中关键词和回复草稿。
6. **回复审核**：原评论、上下文、知识库依据、草稿、审批状态、执行状态和核验结果。

工作台不是第二个聊天界面。需要 Agent 深度分析时，它创建或打开绑定 `douyin-lead-agent` profile 的正常 Hermes 会话；聊天仍由现有 TUI/会话系统承载。

## 3. 为什么采用混合架构

三个候选工具承担的职责不同，不能互相替代：

| 能力 | 主工具 | 原因 |
| --- | --- | --- |
| 关键词批量检索、历史评论采集 | MediaCrawler | 已实现中文平台检索和评论采集，适合批处理和结构化输出 |
| 线索识别、知识库检索、草稿生成 | Hermes Agent | 适合业务判断、上下文综合和可解释产出 |
| 登录态、直播评论监听、发送及回读 | Hermes 内置浏览器 | 登录态已经保存在 Hermes 的持久化 browser partition，动作可与当前会话和审批绑定 |
| DOM、网络、性能问题诊断 | Chrome DevTools MCP | 适合开发诊断，但不作为业务采集或发送的主数据平面 |

Chrome DevTools MCP 权限很高，能读取页面、Cookie 可见上下文、网络请求和修改页面。它只能连接独立的诊断 Chrome profile，默认关闭，不能与 MediaCrawler 或 Hermes 内置浏览器共享同一用户数据目录，也不能成为定时获客任务的必需依赖。

## 4. 浏览器身份和权限边界

### 4.1 两个运行身份

| 身份 | 用途 | 允许动作 | 禁止动作 |
| --- | --- | --- | --- |
| `douyin-crawler` | MediaCrawler 只读检索 | 搜索、翻页、读取作品和评论 | 评论、私信、点赞、关注、礼物、支付 |
| `douyin-operator` | Hermes 内置浏览器人工操作 | 登录、直播监听、经审批的单次公开回复 | 自动私信、批量回复、支付、验证码绕过 |

两个身份使用不同的浏览器 profile/partition。Cookie、LocalStorage、IndexedDB、验证码和设备授权不进入业务数据库、Agent 提示词或日志。

### 4.2 网站权限

所有 `persist:hermes-browser*` session 必须安装显式权限策略：

- 默认拒绝相机、麦克风、地理位置、通知、剪贴板读取、屏幕捕获、USB、HID、Serial、Bluetooth 和 MIDI。
- 本功能不需要上述权限，不为抖音放宽设备权限。
- `will-attach-webview` 强制 `nodeIntegration=false`、`contextIsolation=true`、`sandbox=true`，拒绝未知 preload、未知 partition 前缀和 `allowpopups`。
- 新窗口、外部协议和下载默认拒绝或要求用户确认。

### 4.3 外部写操作

每次回复必须绑定：

```text
workspace_id
+ task_id
+ run_id
+ action_id
+ approval_id
+ target_url
+ target_comment_id 或稳定目标指纹
+ reply_sha256
+ expires_at
```

执行前同时验证 URL、页面类型、目标评论、作者、文本摘要、审批未过期和草稿哈希。任一项不匹配即停止。执行使用 `action_id` 作为幂等键；同一 action 已经进入 `dispatched` 后，重试只能走核验，不能再次按 Enter 或点击发送。

## 5. 总体架构

```mermaid
flowchart LR
    UI["Hermes Desktop 抖音获客页"] --> CLIENT["DouyinLeadClient"]
    CLIENT --> API["/api/plugins/douyin-lead"]
    API --> DOMAIN["任务与领域服务"]
    DOMAIN --> DB[("douyin_lead.db")]
    DOMAIN --> RAW["JSONL 原始证据"]

    DOMAIN --> MC["MediaCrawlerAdapter"]
    MC --> MCS["MediaCrawler Sidecar"]
    MCS --> CPROFILE["douyin-crawler profile"]

    DOMAIN --> AGENT["douyin-lead-agent profile"]
    AGENT --> KB["知识库检索"]
    AGENT --> DRAFT["评分与回复草稿"]

    DOMAIN --> BRIDGE["Desktop Browser Adapter"]
    BRIDGE --> WEBVIEW["Hermes 内置浏览器"]
    WEBVIEW --> OPROFILE["douyin-operator partition"]

    DOMAIN --> APPROVAL["统一审批"]
    APPROVAL --> BRIDGE
    BRIDGE --> AUDIT["追加式审计"]

    CDP["Chrome DevTools MCP"] -. "仅诊断" .-> CPROFILE
```

### 5.1 前端共享契约

新增：

```text
apps/shared/src/douyin-lead/
├── types.ts
├── states.ts
├── errors.ts
├── client.ts
└── index.ts
```

`DouyinLeadClient` 是页面唯一依赖：

```text
DesktopDouyinLeadClient -> window.hermesDesktop.api -> 当前 backend
WebDouyinLeadClient     -> authenticated fetch/WebSocket
```

页面不得硬编码 `127.0.0.1`、MediaCrawler 端口或本地文件路径。

### 5.2 后端插件

新增仓库内插件：

```text
plugins/douyin_lead/
├── plugin.yaml
├── __init__.py
├── config.py
├── domain/
├── storage/
├── adapters/
├── tools/
├── skills/
├── dashboard/
│   ├── manifest.json
│   └── plugin_api.py
└── tests/
```

插件只通过通用 plugin/dashboard 接口接入，不在 `run_agent.py`、`model_tools.py` 或其他 Agent Core 文件中加入抖音专用逻辑。

### 5.3 本地存储

所有路径通过 `get_hermes_home()` 获取：

```text
$HERMES_HOME/douyin-lead/douyin_lead.db
$HERMES_HOME/douyin-lead/raw/<job_id>/*.jsonl
$HERMES_HOME/douyin-lead/exports/
```

SQLite 启用 WAL、外键和显式迁移。Hermes 的 `state.db` 继续只保存会话；抖音业务表不能加入 `state.db`。

原始评论证据默认只保留在本机。未来同步 SaaS 时只同步用户选中的结构化线索和脱敏证据摘要，不同步 Cookie、完整浏览器存储或未经筛选的高容量原始数据。

## 6. 领域模型

### 6.1 核心表

| 表 | 关键字段 | 用途 |
| --- | --- | --- |
| `collection_jobs` | `id`, `workspace_id`, `kind`, `query_json`, `status`, `cursor`, `created_at`, `updated_at` | 关键词和直播任务 |
| `content_items` | `id`, `platform_item_id`, `url`, `author_id`, `title`, `published_at`, `raw_ref` | 作品证据 |
| `comments` | `id`, `platform_comment_id`, `content_item_id`, `author_id`, `text`, `published_at`, `canonical_hash`, `raw_ref` | 标准化评论 |
| `live_sessions` | `id`, `room_url`, `browser_partition`, `status`, `started_at`, `ended_at` | 直播监听会话 |
| `live_events` | `id`, `live_session_id`, `event_type`, `event_key`, `payload_json`, `observed_at` | 去重后的直播事件 |
| `leads` | `id`, `source_kind`, `source_id`, `intent_score`, `intent_labels`, `risk_labels`, `status`, `rationale` | 候选线索 |
| `reply_drafts` | `id`, `lead_id`, `knowledge_refs`, `text`, `text_sha256`, `model_ref`, `status` | 可审核草稿 |
| `reply_actions` | `id`, `draft_id`, `approval_id`, `idempotency_key`, `target_fingerprint`, `status`, `verification_json` | 外部回复动作 |
| `audit_events` | `id`, `workspace_id`, `actor`, `action`, `target`, `result`, `payload_json`, `created_at` | 追加式审计 |

所有业务对象从第一天包含 `workspace_id`。HTTP 层从已认证上下文确定工作空间，不信任前端提交的租户 ID。

### 6.2 状态机

采集任务：

```text
draft -> queued -> running -> completed
                    |  |  |
                    |  |  +-> failed
                    |  +----> paused -> queued
                    +-------> cancelled
```

回复草稿：

```text
generated -> needs_review -> approved -> superseded
                         \-> rejected
```

回复动作：

```text
pending_approval
-> approved
-> target_verified
-> dispatched
-> verified | verification_failed | unknown
```

`dispatched` 表示页面已经收到发送动作，不等于平台最终成功。只有回读找到匹配回复，才能进入 `verified`。`unknown` 必须由人工处理，系统不能自动重发。

## 7. MediaCrawler 适配

MediaCrawler 保持为外部 sidecar，不复制其源码到 Hermes。适配器只依赖一个内部协议：

```python
class CollectorAdapter(Protocol):
    def health(self) -> CollectorHealth: ...
    def start(self, spec: CollectionSpec) -> ExternalRun: ...
    def status(self, external_run_id: str) -> ExternalRunStatus: ...
    def logs(self, external_run_id: str, cursor: str | None) -> LogPage: ...
    def stop(self, external_run_id: str) -> None: ...
    def iter_records(self, external_run_id: str) -> Iterator[RawRecord]: ...
```

V1 使用 MediaCrawler 官方 API 的 `/crawler/start`、`/crawler/status`、`/crawler/logs` 和 `/crawler/stop`；配置保存 sidecar base URL、checkout/data 目录和运行模式，但不保存抖音 Cookie。测试使用 fake adapter 和 JSON fixture，不访问抖音。

适配器把上游变化限制在一处，领域层只接收 Hermes 自己的 `RawContentItem` 和 `RawComment`。每条原始记录先写 JSONL，再在同一事务内创建标准化记录和导入游标，以便断点恢复。

去重顺序：

1. 有平台 ID 时使用 `platform + object_type + platform_id`。
2. 无平台 ID 时使用来源 URL、作者稳定 ID、标准化文本和发布时间桶生成 SHA-256。
3. 同一批次和跨批次都使用数据库唯一约束兜底。

### 7.1 许可门槛

MediaCrawler 当前仓库声明 `NON-COMMERCIAL LEARNING LICENSE 1.1`。因此：

- 未获得书面商业授权前，只允许内部 POC、测试账号和小样本验证。
- 工作台固定显示许可状态，不把内部 POC 描述成可直接商用。
- `commercial_use_authorized=false` 时，计划任务、批量采集和自动外部回复保持禁用。
- 获得授权后记录授权主体、范围、日期和凭证引用；凭证原件不进入 Git。

## 8. Agent 和知识库

新增 profile 模板 `douyin-lead-agent`，职责仅包括：

1. 根据结构化评论及作品上下文计算意向分。
2. 输出命中的需求、问题、地域、预算、时间和风险标签。
3. 检索用户选定的知识库片段。
4. 生成一到三条候选回复及依据。

Agent 不直接获得发送工具。其输出必须符合稳定 schema：

```json
{
  "intentScore": 0,
  "intentLabels": [],
  "riskLabels": [],
  "rationale": "",
  "knowledgeRefs": [],
  "drafts": [
    {"text": "", "tone": "helpful", "claims": []}
  ]
}
```

回复原则：

- 不编造知识库中不存在的价格、资质、案例或效果承诺。
- 不把公开评论中的敏感信息扩散到其他页面。
- 不使用“加微信”“私信我”等规避平台规则的话术模板作为默认策略。
- 出现未成年人、医疗、金融、法律、高额承诺、攻击性内容或明显垃圾信息时打风险标签并停止自动草稿。
- 每条草稿保存所依据的知识片段 ID 和版本，知识库更新后旧草稿不自动变更。

## 9. 直播监听

直播监听只运行在 Hermes 内置浏览器当前可见的抖音直播页，不使用 MediaCrawler 执行实时发送。

从 `browser-pane.tsx` 中抽取抖音站点适配器：

```text
apps/desktop/src/app/chat/right-rail/site-adapters/douyin/
├── snapshot.ts
├── live-events.ts
├── reply-target.ts
├── types.ts
└── fixtures/
```

`live-events.ts` 将 DOM 变化转换为稳定事件，事件键优先使用平台事件 ID；没有 ID 时使用直播间、作者、文本、事件类型和时间桶生成哈希。MutationObserver 只负责发现变化，所有事件仍经过批次去重和数据库唯一约束。

只读阶段必须完成至少 30 分钟测试账号直播间 soak test，验收：断线后可恢复、无重复事件、页面导航后旧监听器停止、未触发任何发送动作。

## 10. 回复执行协议

### 10.1 准备

1. Reviewer 在工作台确认草稿。
2. 服务端生成短时审批，包含目标指纹和草稿哈希。
3. 工作台要求用户把内置浏览器打开到目标作品或直播间。
4. Desktop browser adapter 获取同一 webview 的新快照。

### 10.2 执行

1. 重新解析当前 URL 和页面类型。
2. 查找目标评论并核对作者、文本摘要和稳定 ID。
3. 将输入框、目标评论和发送控件绑定到同一快照版本。
4. 写入草稿后重新读取输入框值。
5. 记录 `dispatched`，再执行一次发送动作。
6. 发送后回读评论区；命中作者、文本和目标上下文后记录 `verified`。

### 10.3 防重规则

- `reply_actions.idempotency_key` 唯一。
- 任何 `dispatched`、`verified`、`verification_failed` 或 `unknown` 动作都不能再次派发。
- 超时、renderer 重载、网络断开和快照失败统一进入核验分支。
- UI 的“重试”实际调用 `verify`，只有人工创建新的草稿和新的审批才能形成新 action。
- Enter/Return 必须绑定经核验的输入目标，不接受脱离元素上下文的全局按键。

## 11. API 契约

统一前缀：

```text
/api/plugins/douyin-lead/
```

V1 接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/health` | 数据库、MediaCrawler、浏览器、profile、知识库和许可状态 |
| `GET/PUT` | `/config` | 非秘密配置；秘密只返回是否已配置 |
| `GET/POST` | `/jobs` | 查询或创建采集任务 |
| `GET` | `/jobs/{id}` | 任务、计数和游标 |
| `POST` | `/jobs/{id}/start` | 启动只读采集 |
| `POST` | `/jobs/{id}/pause` | 安全暂停 |
| `POST` | `/jobs/{id}/cancel` | 取消，不删除证据 |
| `GET` | `/jobs/{id}/events` | 任务事件增量页 |
| `GET` | `/leads` | 过滤、分页和排序线索 |
| `GET` | `/leads/{id}` | 线索、原始证据、评分和历史 |
| `POST` | `/leads/{id}/drafts` | 请求 Agent 生成草稿 |
| `POST` | `/live-sessions` | 创建只读监听会话 |
| `POST` | `/live-sessions/{id}/stop` | 停止监听 |
| `GET` | `/live-sessions/{id}/events` | 增量直播事件 |
| `GET` | `/reply-actions` | 审核和执行队列 |
| `POST` | `/reply-actions/{id}/request-approval` | 创建统一审批 |
| `POST` | `/reply-actions/{id}/execute` | Desktop 目标核验和单次发送 |
| `POST` | `/reply-actions/{id}/verify` | 只回读，不发送 |

所有错误使用稳定错误码，例如 `COLLECTOR_UNAVAILABLE`、`LICENSE_NOT_AUTHORIZED`、`TARGET_CHANGED`、`APPROVAL_EXPIRED`、`ACTION_ALREADY_DISPATCHED` 和 `VERIFICATION_UNKNOWN`。可读 message 用于 UI，流程判断只使用 code。

## 12. 前端路由和页面

新增：

```text
apps/desktop/src/app/douyin-lead-agent/
├── index.tsx
├── client.ts
├── profile.ts
├── task-builder.tsx
├── readiness-panel.tsx
├── jobs-table.tsx
├── lead-table.tsx
├── live-monitor.tsx
├── reply-review.tsx
└── *.test.tsx
```

路由为 `/douyin-lead-agent`，侧栏中文标签为“抖音获客”。进入页面只读取状态，不自动启动采集、打开抖音或发送回复。

页面必须清楚区分：

- “采集成功”与“生成线索成功”；
- “草稿已生成”与“已人工批准”；
- “发送动作已派发”与“平台已回读核验”；
- “内部 POC 可用”与“已获得商业授权”。

## 13. 已知浏览器缺口和进入写阶段的硬门槛

在任何真实回复前必须完成以下修复：

1. preview routing 保留并验证 `hermesRef`，避免目标引用在路由中丢失。
2. 动作派发成功与新快照失败解耦，确保超时只核验而不重发。
3. `browser_press` 的 Enter/Return 绑定目标输入元素和新快照。
4. 文件上传成为独立审批动作；虽然抖音回复不用上传，它仍是同一高权限边界的一部分。
5. 为每个 `persist:hermes-browser*` session 安装权限处理器和 guest hardening。
6. 合并 `browser-pane.tsx` 与 `browser-pane-scripts.ts` 的重复脚本来源，避免安全修复只改到一份。

其中 1、2、3、5 是回复功能的发布阻断项；4、6 必须在本分支安全收尾前完成。

## 14. 分阶段交付

### Phase 0：契约和安全基线

- 设计、共享类型、状态机、错误码、数据库迁移和 fake adapters。
- 独立测试 `HERMES_HOME` 和 Electron `userData`。
- MediaCrawler/Operator profile 分离。
- 修复浏览器权限策略和目标/幂等基础缺口。

### Phase 1：关键词只读垂直切片

- 工作台创建任务。
- MediaCrawler sidecar 小样本采集。
- JSONL 证据、标准化、去重、进度和错误恢复。
- 不生成或发送回复。

### Phase 2：线索和知识库草稿

- 意向评分、标签、理由和线索列表。
- 知识库版本化检索和草稿审核。
- Agent 无发送工具。

### Phase 3：直播只读监听

- 抖音站点适配器、事件去重、断线恢复和 30 分钟 soak test。
- 不发送回复。

### Phase 4：审批后的单次回复

- 测试账号、一个目标、一个草稿、一个审批、一次动作。
- 目标核验、幂等、审计和回读验证。
- 遇到验证码、登录墙、风控或页面结构不确定立即停止。

### Phase 5：受控自动化

只有商业授权、平台政策复核、测试账号稳定性和 Phase 4 审计全部通过后才评估。即使进入 Phase 5，默认仍使用账号/域名/关键词 allowlist、小时/日限流、黑名单、退出机制和风险熔断。

## 15. 测试和验收

### 15.1 自动化测试

- Python：迁移、仓储、状态机、MediaCrawler fake adapter、导入幂等、API 鉴权、审批过期、并发决策和回复防重。
- TypeScript：共享契约、client adapter、路由、任务创建、健康状态、线索筛选和回复状态显示。
- Browser：权限默认拒绝、guest hardening、目标绑定、页面变化、派发/核验分离和直播事件去重。
- 隔离：测试只能写临时 `HERMES_HOME` 和临时 Electron `userData`，不得读取或修改生产 `~/.hermes`。

### 15.2 真实小样本验收

1. 使用测试账号登录 `douyin-operator`。
2. 使用一个低风险关键词采集不超过 3 个作品、每个不超过 20 条公开评论。
3. 重跑同一任务，验证评论和线索数量不重复增长。
4. 对 3 条评论生成草稿并人工检查知识依据。
5. 直播监听 30 分钟，验证零重复和零外部动作。
6. 用户再次明确批准后，仅向测试目标回复一次。
7. 读取页面确认回复；若无法确认，状态必须是 `unknown`，且再次点击不会重发。

### 15.3 明确不做

- 自动私信、自动关注、自动点赞、自动送礼、充值和支付。
- 批量删除、账号安全设置和设备权限授权。
- CAPTCHA、登录墙、风控或速率限制绕过。
- 把 Chrome DevTools MCP 作为生产定时任务的主控制器。
- 未获 MediaCrawler 商业授权时对外售卖或规模化运行该能力。

## 16. 成功标准

本项目完成的判断不是“页面能打开”，而是同时满足：

1. 独立页面能创建并观察真实任务。
2. 小样本评论可追溯到本地原始证据，重复运行不产生重复记录。
3. 每条线索有可解释评分和风险标签。
4. 每条草稿可追溯到知识库版本，Agent 无发送权限。
5. 直播监听在 30 分钟内无重复事件和外部副作用。
6. 单次回复具有有效审批、稳定目标、幂等记录和回读证据。
7. 任何不确定结果都不会自动重发。
8. 所有测试和真实验证均使用隔离 profile，不污染生产 Hermes 状态。
