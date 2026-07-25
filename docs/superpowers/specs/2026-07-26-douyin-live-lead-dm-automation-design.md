# 抖音直播高价值用户识别、ID 核对与私信设计

状态：产品设计已由用户逐段确认，等待用户审阅设计文档

目标分支：`SaaS1-2`

日期：2026-07-26

## 1. 结论

在现有“获客流程”页面内完成一条可恢复、可审批、可验证的业务链路：

```text
实时直播评论
→ 关键词命中
→ 自动创建高价值用户
→ 自动核对公开主页和抖音号
→ 根据知识库规则生成私信
→ 测试期逐条人工批准
→ 单次发送
→ 回读验证
→ 审计与页面回显
```

采用“插件保存业务状态，Skill 执行浏览器动作”的混合架构：

- `plugins/douyin_lead` 负责关键词规则、候选用户、ID 核对任务、草稿、审批、幂等、发送状态和审计。
- `douyin-native-profile-id-handoff` Skill 继续负责通过隔离 Native Chrome 核对公开主页和可见抖音号。
- `douyin-dm-lead-recommendation` Skill 继续负责在真实抖音页面执行一次私信并回读验证。
- Hermes Desktop 页面只展示持久状态并发起明确动作，不再把“成功打开 Agent 窗口”当作“审批已创建”或“消息已发送”。

首期固定使用逐条人工审批。连续完成至少 10 次真实、人工批准且发送已验证的流程，并满足本设计的安全门槛后，才允许用户显式开启自动审批。

## 2. 与现有设计的关系

本设计扩展以下已有设计和实现：

- `docs/superpowers/specs/2026-07-18-douyin-lead-acquisition-design.md`
- `docs/superpowers/specs/2026-07-20-douyin-demand-research-workbench-design.md`
- `plugins/douyin_lead`
- `apps/desktop/src/app/douyin-lead-agent`
- Hermes Dev 的 `douyin-native-profile-id-handoff` 与 `douyin-dm-lead-recommendation` Skills

此前设计把自动私信列为非目标。本设计只在以下受限范围内替代该结论：

- 只处理用户明确配置的直播间和关键词规则；
- 只使用公开直播评论、公开主页和公开抖音号；
- 首期每条私信都由用户在页面明确批准；
- 后续自动审批必须经过真实验收门槛、每日上限、单目标去重和自动熔断；
- 不关注、点赞、送礼、支付、绕过登录墙、验证码或平台风控；
- 不采集或推断手机号、微信号、私密联系方式或其他非公开身份信息。

已有公开评论回复动作仍保持独立。`douyinReply` 不能被复用或伪装成私信动作；私信使用新的 `douyin_direct_message` 动作类型。

## 3. 目标与非目标

### 3.1 产品目标

- 根据页面配置的启用关键词确定性识别高价值评论。
- 关键词命中后自动创建持久高价值用户记录，刷新或重启不丢失。
- 自动创建公开 ID 核对任务，并完整展示核对中的状态和失败原因。
- ID 验证成功后，根据命中的知识库规则自动生成可编辑私信。
- 测试期要求用户逐条批准，批准后只允许发送一次。
- 发送后回读真实对话页面，区分“已发送并验证”“发送未验证”“已阻止”。
- 所有状态可恢复，所有外部写操作可审计，任何不确定结果都不自动重发。
- 满足门槛后允许用户显式切换到自动审批模式，同时保留相同幂等、验证和熔断链路。

### 3.2 非目标

- 不做全站用户抓取、批量昵称搜索或私人身份扩展。
- 不因昵称、地域、头像、性别推测或其他敏感特征判断用户价值。
- 不自动关注、点赞、评论、送礼、充值、支付或删除内容。
- 不绕过登录、验证码、风控、陌生人消息限制或平台权限。
- 不在发送结果未知时自动重试。
- 不新增 Hermes 核心 model tool，不让此能力增加所有会话的工具 schema。
- 不把 Skill 文本、Agent 回复或 Chrome 点击成功当作最终业务成功。

## 4. 方案选择

| 方案 | 优点 | 缺点 | 结论 |
| --- | --- | --- | --- |
| 全部由 Skill 临场完成 | 改动小、演示快 | 状态不稳定，刷新难恢复，失败和重复发送难控制 | 不采用 |
| 插件保存状态，Skill 执行浏览器动作 | 复用现有 Skills，页面可观察，可审批、幂等和测试 | 需要补齐数据模型、工具契约和页面状态 | 采用 |
| 独立后台浏览器服务全自动执行 | 自动化程度高 | 登录、风控、维护和账号安全成本最高 | 作为后续独立演进，不作为首期 |

选定方案符合 Hermes 的能力足迹原则：扩展现有 Douyin Lead 插件和插件自带工具，不新增核心工具；浏览器操作仍通过已配置的边缘能力完成。

## 5. 总体架构

```mermaid
flowchart LR
    WATCH["Desktop 直播监听"] --> EVENTS["live_events"]
    EVENTS --> MATCHER["Keyword Match Service"]
    RULES["Message Rules"] --> MATCHER

    MATCHER --> LEADS["leads"]
    LEADS --> LOOKUPS["Profile Lookup Coordinator"]
    LOOKUPS --> LOOKUP_SKILL["douyin-native-profile-id-handoff"]
    LOOKUP_SKILL --> PROFILES["native_profile_lookups"]

    PROFILES --> DRAFTS["DM Draft Service"]
    RULES --> DRAFTS
    DRAFTS --> APPROVAL["Approval Policy"]

    APPROVAL -->|manual| UI["获客流程页面"]
    APPROVAL -->|eligible auto mode| ACTIONS["reply_actions"]
    UI -->|approve| ACTIONS
    UI -->|reject or edit| DRAFTS

    ACTIONS --> DM_SKILL["douyin-dm-lead-recommendation"]
    DM_SKILL --> CHROME["Isolated Native Chrome"]
    CHROME --> VERIFY["Read-back Verification"]
    VERIFY --> ACTIONS
    ACTIONS --> AUDIT["append-only audit_events"]
```

### 5.1 模块边界

| 模块 | 负责 | 不负责 |
| --- | --- | --- |
| Live Monitor | 读取公开直播事件、去重、保存匹配证据 | 私信、身份猜测 |
| Keyword Match Service | 规则归一化、确定性匹配、创建高价值线索 | LLM 自由判断用户价值 |
| Profile Lookup Coordinator | 核对任务生命周期、失败状态、结果写回 | 浏览器登录或验证码处理 |
| Profile Lookup Skill | 在隔离 Chrome 中核对公开主页和可见抖音号 | 私信和关注 |
| DM Draft Service | 根据规则版本生成草稿、保存知识引用 | 直接发送 |
| Approval Policy | 人工或受限自动审批、频率与熔断判断 | 浏览器点击 |
| DM Skill | 目标复核、一次发送、回读验证 | 决定谁是高价值用户 |
| Desktop UI | 配置规则、展示状态、编辑和批准 | 自己维护临时业务真相 |

## 6. 规则与高价值用户识别

### 6.1 消息规则

页面中的知识库规则从 `localStorage` 迁移为插件持久数据。每条规则至少包含：

- `id`
- `name`
- `enabled`
- `trigger_keywords`
- `reply_template`
- `version`
- `created_at`
- `updated_at`

草稿保存实际使用的规则 ID、版本和模板摘要。规则后续修改不能静默改变已经等待审批的草稿。

### 6.2 匹配算法

匹配是确定性的，不调用 LLM：

1. 评论和关键词执行 Unicode NFKC 归一化。
2. 合并连续空白，拉丁字母转小写。
3. 仅匹配已启用、非空关键词。
4. 任一关键词命中即视为高价值评论。
5. 保存全部命中的规则 ID、关键词和规则版本。

空关键词、只包含空白的规则和被禁用规则不得命中。

### 6.3 去重

- `live_events` 继续以持久 `event_key` 去重，同一直播事件只能触发一次业务处理。
- `leads` 继续使用 `(workspace_id, source_kind, source_id)` 唯一约束，同一评论只能创建一个线索。
- 同一用户多次发表评论时可以保留多个证据线索；ID 验证后，页面按 `douyin_id` 聚合展示。
- 私信资格和每日上限按经过验证的 `douyin_id` 判断，而不是按昵称判断。

昵称相同但无法证明是同一公开主页时不得合并。

## 7. 数据模型

### 7.1 复用 `live_events`

事件 payload 已保存：

- `author_id`
- `author_label`
- `source_id`
- `text`
- `matched_keywords`
- `replyable`

关键词匹配服务消费持久事件，不依赖当前 React 组件仍然挂载。

### 7.2 复用 `leads`

命中评论创建：

- `source_kind = live_event`
- `source_id = live_event.id`
- `status = qualified`
- `intent_labels` 保存规则标识与命中关键词
- `rationale` 明确记录“由启用关键词规则命中”，不得伪装成模型评分

### 7.3 扩展 `native_profile_lookups`

增加：

- `lead_id`
- `source_live_event_id`
- `failure_code`
- `failure_message`
- `attempt_count`
- `resolved_at`

状态机：

```text
queued -> resolving
resolving -> verified | ambiguous | not_found | blocked | failed
blocked | failed -> queued    仅允许用户明确重试
verified                       终态，不覆盖
```

必须新增结构化失败写回工具。当前只有 `queued -> verified` 的入口不足以支撑真实页面。

### 7.4 扩展 `reply_drafts`

增加：

- `delivery_kind = douyin_direct_message`
- `profile_lookup_id`
- `message_rule_id`
- `message_rule_version`

草稿仍复用现有 `generated → needs_review → approved/rejected/superseded` 状态。

编辑草稿时建立新版本并把旧草稿标记为 `superseded`，不原地修改已经批准的文本。

### 7.5 扩展 `reply_actions`

增加：

- `action_kind = douyin_direct_message`
- `profile_lookup_id`
- `target_douyin_id`
- `dispatch_mode = manual_approval | automatic_approval`

继续复用现有状态：

```text
pending_approval
-> approved
-> target_verified
-> dispatched
-> verified | verification_failed | unknown
```

私信不要求 `target_comment_id`，但必须绑定：

- 已验证的 `profile_lookup_id`
- 公开 `profile_url`
- `douyin_id`
- 草稿文本摘要
- 目标身份指纹
- 幂等键

### 7.6 审计

使用现有 append-only `audit_events`，至少记录：

- 规则命中与线索创建
- ID 核对入队、开始、验证或失败
- 草稿创建、修改、批准或拒绝
- 自动审批资格判断
- 发送动作认领
- 目标重新验证
- 单次发送结果
- 回读验证结果
- 熔断开启或人工恢复

审计不得保存 Cookie、Token、浏览器存储、密码或完整页面正文。

## 8. 服务、API 与 Agent 工具

### 8.1 页面 API

在现有 `/api/plugins/douyin-lead` 下扩展：

- 消息规则的创建、读取、更新、启停；
- 高价值直播线索列表和详情；
- ID 核对状态与明确重试；
- 私信草稿创建、编辑和拒绝；
- 私信动作批准、读取和验证状态；
- 审批模式和自动化健康状态。

打开页面只读，不自动启动直播、Chrome 或发送任务。

### 8.2 插件 Agent 工具

扩展 Douyin Lead 插件工具集，而不是新增核心工具：

- 读取一个明确的 profile lookup；
- 认领一个 queued lookup；
- 提交 verified 或结构化失败结果；
- 读取一个明确的 DM action；
- 认领一个 approved DM action；
- 提交目标验证、dispatch 和 read-back 结果。

所有写工具都要求明确记录 ID、当前合法状态和调用方身份。状态不匹配时失败关闭。

### 8.3 Skill 输入

页面或调度器只把不可变任务 ID 交给 Skill：

```text
lookup_id: profile_lookup_...
```

或：

```text
action_id: dm_action_...
```

Skill 必须通过插件工具重新读取目标和草稿，不直接信任提示词中携带的昵称、主页、抖音号或消息正文。

## 9. 页面设计

“获客流程”保持左右两栏，但业务状态全部来自插件：

### 9.1 实时评论

- 命中规则的评论自动显示“高价值”标记和命中关键词。
- 不再要求用户点击评论才能进入高价值列表。
- 人工点击可以执行“取消高价值”或“重新纳入”，并写入审计。

### 9.2 高价值用户列表

按公开身份聚合展示：

- 昵称
- 来源评论数量
- 命中关键词
- 抖音号
- ID 核对状态
- 私信草稿状态
- 最近发送状态

状态文案：

```text
待查 ID | 查找中 | 已验证 | 需要人工核对 | 未找到 | 风控阻止
待生成话术 | 待确认 | 已批准 | 发送中 | 已发送并验证 | 发送未验证
```

### 9.3 待确认私信

确认卡必须同时显示：

- 目标昵称、公开主页和抖音号
- 来源直播间和原评论
- 命中的关键词与规则
- 当前草稿
- 知识库规则版本
- 当日是否已经联系
- “编辑”“批准发送”“拒绝”按钮

点击“批准发送”后必须先创建持久动作，再启动执行 Agent。Agent 启动失败时动作保持 `approved`，页面显示可恢复状态，不能显示“发送成功”。

### 9.4 自动模式

首期不显示自动审批开关。满足开放门槛后显示：

- 当前账号
- 每日发送上限
- 允许自动审批的规则
- 最近 10 次真实结果
- 自动暂停原因
- 明确风险说明

用户必须显式开启。打开页面、开始直播监听或启用关键词都不能顺带开启自动审批。

## 10. 安全、幂等与失败处理

### 10.1 幂等

- 每个发送动作拥有数据库唯一 `action_id` 和 `idempotency_key`。
- 默认幂等范围为 `workspace + douyin_id + rule_id + local_date`。
- 同一用户、同一规则、同一天默认最多发送一次。
- 发送前原子认领动作；其他 Worker 或 Agent 只能读取“已认领”。

### 10.2 身份核对

- 当前真实直播 DOM 可能没有 `author_id`，因此昵称查找只能建立 lookup，不能直接证明身份。
- 重名、资料卡不一致或无法到达公开 `/user/` 页面时标记 `ambiguous` 或 `not_found`。
- 发送前必须重新核对公开主页昵称和可见抖音号。

### 10.3 不确定结果

- 浏览器动作超时、进程退出或回读失败时标记 `unknown` 或 `verification_failed`。
- `dispatched` 之后绝不自动再次发送。
- 后续只能执行只读验证，将结果收敛到 `verified`、`verification_failed` 或继续 `unknown`。

### 10.4 风控与熔断

以下任一情况立即停止当前动作：

- 登录墙、CAPTCHA、安全验证；
- 账号功能受限或频率限制；
- 目标身份变化；
- 陌生人消息限制；
- 页面缺少可验证的私信输入或发送后回显。

自动审批模式下，出现一次 `unknown`、`verification_failed`、身份不一致或平台风控即暂停整个自动发送队列，等待人工检查。

## 11. 两阶段发布

### 11.1 阶段 A：人工审批

- 自动识别高价值评论；
- 自动创建并执行 ID 核对任务；
- 自动生成话术；
- 每条私信必须由用户点击批准；
- 完整执行幂等、发送、回读和审计。

### 11.2 阶段 B：受限自动审批

自动审批开关只有满足以下全部条件才出现：

- 至少 10 次人工批准的真实 DM 流程；
- 10 次均为正确身份且 `verified`；
- 零重复发送；
- 零 `unknown` 和 `verification_failed`；
- 最近窗口没有登录、验证码、限流或账号安全阻止；
- 用户显式选择允许自动审批的规则；
- 自动模式每日上限默认 10 条；
- 单用户、单规则、单日仍最多一条。

阶段 B 只改变审批策略，不绕过目标核对、幂等、单次执行、回读验证或熔断。

## 12. 测试与验收

### 12.1 单元测试

- NFKC、大小写、空白、多关键词、禁用规则；
- 同一事件只创建一个 lead；
- lookup、draft 和 action 的合法与非法状态迁移；
- 幂等键、每日上限和自动审批资格；
- 一次异常结果触发自动模式熔断；
- 日志和错误中不出现凭证。

### 12.2 数据库与 API 集成测试

- 从 `live_event` 命中到 lead、lookup、draft、action 的真实 SQLite 路径；
- 应用重启后恢复 queued、resolving、needs_review、approved 和 dispatched；
- verified lookup 不可覆盖；
- ambiguous、not_found、blocked 和 failed 可以结构化写回；
- 同一动作并发认领只有一个成功；
- `dispatched` 后重复 execute 被阻止；
- 旧数据库迁移和现有公开评论回复行为保持可用。

### 12.3 Desktop 测试

- 评论自动标记并进入列表；
- 页面刷新后高价值用户仍存在；
- lookup 状态轮询和失败文案；
- 草稿编辑创建新版本；
- 批准、拒绝和 Agent 启动失败；
- 发送状态与审计回显；
- 不满足门槛时不显示自动审批开关。

### 12.4 浏览器夹具测试

- 主页昵称和抖音号一致；
- 重名与身份变化失败关闭；
- 私信输入文本回读；
- 单次发送；
- 消息行出现且输入框清空才算 verified；
- 超时或未知结果不重发；
- 登录、验证码、限流和陌生人消息限制。

### 12.5 真实端到端测试

在用户明确选择的测试直播间、测试目标和无敏感测试文案上执行一次：

1. 目标账号发表包含启用关键词的评论。
2. 页面自动显示高价值标记和持久用户记录。
3. ID 核对得到与目标一致的公开主页和抖音号。
4. 系统根据指定规则生成正确话术。
5. 用户在页面点击一次“批准发送”。
6. 系统只发送一条私信。
7. 新鲜页面快照确认消息出现在对话历史，且输入框已清空。
8. 数据库动作状态为 `verified`，append-only 审计完整。
9. 再次请求相同动作，系统在发送前阻止重复消息。
10. 重启 Desktop 后仍能看到最终结果。

真实测试开始前必须让用户看见目标、文本和发送按钮；点击批准就是该次外部发送的明确授权。测试过程中不得用第二次发送来验证第一次。

### 12.6 阶段 B 验收

完成 10 次不同的人工批准真实流程后，系统从审计计算开放资格。只有全部符合阶段 B 门槛时显示自动审批开关。开启后再用一个用户明确授权的测试目标验证：

- 无需逐条点击即可进入 approved；
- 每日上限和单用户去重生效；
- 一次模拟 `unknown` 会立刻暂停后续自动动作；
- 人工恢复前没有新的外部发送。

## 13. 完成标准

- 关键词命中可以在后端稳定创建高价值用户，不依赖人工点击。
- 刷新和重启不丢失用户、核对、草稿、审批或发送状态。
- ID 核对可以写回成功及全部明确失败状态。
- 知识库规则持久化并带版本，草稿可追溯。
- 页面批准创建正式 DM action，而不是只打开 Agent。
- 一次真实人工批准私信完整发送并回读验证。
- 重复发送、身份错误和未知结果测试全部失败关闭。
- 原有直播监听、需求分析和公开评论回复回归通过。
- 至少 10 次人工批准真实流程满足门槛前，自动审批不可开启。
- Git、数据库、日志、Renderer 和审计中不出现 Cookie、Token、密码或浏览器存储。
