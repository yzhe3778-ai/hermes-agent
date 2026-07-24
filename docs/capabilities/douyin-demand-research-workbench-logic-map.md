# 抖音需求研究工作台 V2 逻辑地图

> 状态：2026-07-24 六页功能实现与自动化回归版  
> 范围：`plugins/douyin_lead`、`apps/shared/src/douyin-lead`、`apps/desktop/src/app/douyin-lead-agent`  
> 事实边界：代码和自动化测试已通过；真实 Sidecar、真实抖音小样本、Excel 实际打开、直播 soak 和受控单次回复仍需单独验收。

## 0. 编号体系

| 前缀        | 类型 | 说明                            |
| ----------- | ---- | ------------------------------- |
| `CAP-DY-*`  | 能力 | 用户可感知能力                  |
| `PAGE-DY-*` | 页面 | 六页工作台页面                  |
| `FLOW-DY-*` | 流程 | 跨服务业务流程                  |
| `DATA-DY-*` | 数据 | SQLite 表或隔离文件             |
| `API-DY-*`  | 接口 | `/api/plugins/douyin-lead` 契约 |
| `RULE-DY-*` | 规则 | 比较、隐私、审批和副作用边界    |
| `TEST-DY-*` | 测试 | 自动化或真实验收项              |

## 1. 能力与页面地图

| ID           | 页面     | 路由参数                      | 能力                                     | 状态                        |
| ------------ | -------- | ----------------------------- | ---------------------------------------- | --------------------------- |
| `PAGE-DY-01` | 任务中心 | `view=tasks`                  | 健康、Sidecar、登录、任务、采集/分析阶段 | 已实现                      |
| `PAGE-DY-02` | 评论洞察 | `view=comments&job=&comment=` | 公开证据、AI 洞察、人工追加复核          | 已实现                      |
| `PAGE-DY-03` | 对标账号 | `view=benchmarks&account=`    | 单公开账号 creator 研究、白名单快照      | 已实现；真实 creator 待验收 |
| `PAGE-DY-04` | 需求雷达 | `view=radar&cohort=`          | 可比较批次、支持数/率、趋势、代表证据    | 已实现                      |
| `PAGE-DY-05` | 回复审核 | `view=replies`                | 左队列、右详情、内容审批、外部动作、审计 | 已实现；真实发送待单独批准  |
| `PAGE-DY-06` | 报告导出 | `view=reports&job=`           | 预检、多任务 XLSX、历史和下载            | 已实现；真实文件核验待执行  |

页面入口：`apps/desktop/src/app/douyin-lead-agent/index.tsx`。页面挂载只读，不启动 Sidecar、采集、登录、直播或回复。

## 2. 需求雷达数据地图

| ID           | 数据                     | 关键字段                                                             | 说明                           |
| ------------ | ------------------------ | -------------------------------------------------------------------- | ------------------------------ |
| `DATA-DY-01` | `analysis_runs`          | `comparison_key`, `taxonomy_version`, `eligible_for_trend`, coverage | 固定范围和版本的分析批次       |
| `DATA-DY-02` | `comment_insights`       | `demand_type`, `is_real_demand`, `confidence`                        | AI 原始洞察，不被复核覆盖      |
| `DATA-DY-03` | `insight_reviews`        | `previous_json`, `next_json`, `note`                                 | 追加式人工复核                 |
| `DATA-DY-04` | `demand_clusters`        | `cluster_key`, `support_count`, `support_rate`, `average_confidence` | 每个分析批次的需求主题物化结果 |
| `DATA-DY-05` | `demand_cluster_members` | `demand_cluster_id`, `comment_insight_id`, `member_weight`           | 聚类回溯到具体公开评论         |

迁移：`MIGRATION_11` 新增 `DATA-DY-04`、`DATA-DY-05`。

### `FLOW-DY-01` 分析到聚类

```text
完成/部分完成 analysis run
  -> 读取该 run 的 comment_insights
  -> 合并每条 insight 的最新人工复核
  -> 只纳入 effective isRealDemand=true
  -> 以稳定 demandType 作为 clusterKey
  -> 计算支持数、支持率、平均置信度和风险分布
  -> 替换该 run 的 clusters + members
```

人工复核后只重建对应 run 的聚类，不修改 `comment_insights` 原值。

### `FLOW-DY-02` 可比较趋势读取

```text
GET /demand-radar
  -> 选择 comparisonKey
  -> 锁定组内主 taxonomyVersion
  -> 默认纳入 completed + eligible_for_trend
  -> 默认排除 partial / incomplete / taxonomy mismatch
  -> 按完成时间生成主题 series
  -> 同时返回 supportCount 和 supportRate 的独立变化
  -> 从 cluster members 回读代表评论和作品 URL
```

`includePartial=true` 只影响当前只读查询；部分点在 UI 使用警示样式，不会被伪装成完整趋势。

## 3. 回复审核流程地图

### `FLOW-DY-03` 内容与外部动作分离

```text
左侧审核队列选择草稿
  -> 右侧公开评论/来源
  -> 知识依据和策略风险
  -> 编辑后创建新版本
  -> 内容批准或拒绝
  -> 创建外部回复动作（冻结目标和草稿哈希）
  -> 5 分钟短时批准
  -> 核对目标并发送一次
  -> 平台回读核验
```

| 状态                                             | UI 允许操作                                      |
| ------------------------------------------------ | ------------------------------------------------ |
| `needs_review`                                   | 批准文案、拒绝文案、编辑后新版本                 |
| `approved`（无 action）                          | 创建外部动作；不自动发送                         |
| `pending_approval`                               | 单独批准本次外部动作                             |
| `approved`（action）                             | 仅在审批有效、目标绑定、操作浏览器就绪时发送一次 |
| `dispatched` / `verification_failed` / `unknown` | 只核验，不重发                                   |
| `verified`                                       | 只读展示审计结果                                 |

## 4. API 与共享契约

| ID          | 方法与路径                                      | 返回/行为                                 |
| ----------- | ----------------------------------------------- | ----------------------------------------- |
| `API-DY-01` | `GET /demand-radar`                             | 比较组、纳入/排除批次、主题趋势、代表证据 |
| `API-DY-02` | `GET /leads`, `GET /leads/{id}`                 | 回复队列和公开证据                        |
| `API-DY-03` | `GET /reply-actions`, `GET /reply-actions/{id}` | 外部动作及审计时间线                      |
| `API-DY-04` | draft approve/reject/revisions                  | 内容审批与版本化                          |
| `API-DY-05` | reply-action prepare/approval/execute/verify    | 单次外部动作状态机                        |

共享类型：`DemandRadar`、`DemandRadarTopic`、`DemandRadarPoint`、`DemandRadarExcludedRun`、`GetDemandRadarInput`。稳定错误码增加 `COMPARISON_NOT_ELIGIBLE`。

## 5. 规则地图

| ID           | 规则                                                                        |
| ------------ | --------------------------------------------------------------------------- |
| `RULE-DY-01` | 页面挂载只读；只有显式按钮可以启动或改变外部状态。                          |
| `RULE-DY-02` | 趋势默认只使用同 `comparisonKey`、同分类版本、完整且可比较的批次。          |
| `RULE-DY-03` | 支持数和支持率分别展示；禁止用单一红绿箭头掩盖方向相反。                    |
| `RULE-DY-04` | 所有主题必须通过成员关系回到公开评论和公开作品 URL。                        |
| `RULE-DY-05` | 人工复核 append-only；AI 原始判断保留。                                     |
| `RULE-DY-06` | 内容批准不授予发送权限；外部动作需要独立短时批准。                          |
| `RULE-DY-07` | `dispatched`、`verification_failed`、`unknown` 均禁止重发，只允许核验。     |
| `RULE-DY-08` | API/UI 不展示 Cookie、Token、`raw_ref`、完整本地路径、手机号或内部平台 ID。 |
| `RULE-DY-09` | MediaCrawler 与 Hermes 操作浏览器身份隔离。                                 |

## 6. 回归证据（2026-07-24）

| ID           | 命令                                                                    | 结果                |
| ------------ | ----------------------------------------------------------------------- | ------------------- |
| `TEST-DY-01` | `./scripts/run_tests.sh plugins/douyin_lead/tests`                      | 22 文件，208 passed |
| `TEST-DY-02` | `npm run test:ui --workspace apps/desktop -- src/app/douyin-lead-agent` | 8 文件，60 passed   |
| `TEST-DY-03` | `npm run typecheck --workspace apps/shared`                             | 通过                |
| `TEST-DY-04` | `npm run typecheck --workspace apps/desktop`                            | 通过                |

覆盖重点：迁移 11、聚类成员回溯、完整/部分/版本不一致过滤、人工复核重聚类、数/率反向变化、六页 URL 路由、只读挂载、审批过期、未知结果只核验。

## 7. 尚未完成的真实验收

| ID                | 验收                                     | 当前状态           | 完成证据                                      |
| ----------------- | ---------------------------------------- | ------------------ | --------------------------------------------- |
| `TEST-DY-LIVE-01` | 按需启动 Sidecar + 关键词/指定视频小样本 | 待执行             | HTTP 健康、任务 ID、SQLite 计数               |
| `TEST-DY-LIVE-02` | creator 对标账号真实采集                 | 待执行             | 最多 3 作品、字段白名单、无 uid/sec_uid/phone |
| `TEST-DY-LIVE-03` | XLSX 实际打开核对                        | 待执行             | 文件名、大小、SHA-256、5 表行数               |
| `TEST-DY-LIVE-04` | 两套登录态重启持久化                     | 待执行             | 状态与 profile 隔离证据，不保存 Cookie        |
| `TEST-DY-LIVE-05` | 直播只读 soak 30 分钟                    | 待执行             | 无重复事件、无发送动作                        |
| `TEST-DY-LIVE-06` | 受控单次回复                             | 待用户再次明确批准 | 审批、派发、回读审计；未知时禁止重发          |

## 8. 下一阶段优化规划

### P0：真实可用性验收

1. 完成 `TEST-DY-LIVE-01` 到 `TEST-DY-LIVE-04`，先证明采集、creator、导出和登录持久化。
2. 真实测试使用隔离 `HERMES_HOME` 和 Electron `userData`，不触碰生产 `~/.hermes`。
3. 受控回复继续保持单独授权，不和只读验收捆绑。

### P1：工作台效率

1. 回复审核增加状态筛选、任务筛选和 `action` 深链接；保持 API 只读加载。
2. 雷达增加时间范围选择、主题排序和批次详情抽屉；不改变比较规则。
3. 在 1024px 和窄窗口做视觉回归，重点检查双栏滚动、按钮换行和图表标签。
4. 给页面查询增加明确的刷新按钮和“上次更新时间”，避免用户把缓存状态当实时状态。

### P2：研究质量

1. 把 `clusterKey=demandType` 升级为版本化语义聚类，但必须保留稳定 key、成员关系和可重算机制。
2. 增加人工确认的趋势解读草稿；Agent 输出不能直接成为正式结论。
3. 增加最小样本量和统计不确定性提示，避免小样本百分比被过度解读。
4. 支持跨账号比较前先建立覆盖范围归一化，不能直接按公开互动量排名。

### 暂不优先

- 自动批量回复、私信、点赞、关注或支付。
- PDF/CSV/云分享导出。
- 跨站身份拼接或私密用户画像。
- 新增 core model tool；本能力继续留在插件/API/Desktop 边缘层。
