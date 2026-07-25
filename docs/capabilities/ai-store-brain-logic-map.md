# AI 店脑逻辑地图

> 产品：Hermes Desktop「AI 店脑」  
> 路由：`/ai-store-brain`  
> 状态：生产实现与真实商户验收 v2.4（M0—M5 本地闭环、经营总览完整自然日回归、真实会话失效恢复、Dreamina 真实产物链、Yunwu 图片 Provider 本地链、正式专用 Agent/profile、命名空间技能 Cron 的首次自然运行和生产组件视觉审计已通过；Yunwu 指定 Gemini 模型当前无可用渠道，平台异步审核真实 A→B→A 仍待外部验收）
> PRD：`docs/superpowers/specs/2026-07-20-ai-store-brain-design.md`  
> 原型：`.superpowers/ai-store-brain-prototype/`  
> 维护要求：本地图是后续增删改查的强制变更索引；代码、测试和地图必须在同一开发批次同步更新。

## 0. 地图治理

### 0.1 编号体系

AI 店脑统一使用领域码 `SB`（Store Brain），避免与仓库其他逻辑地图的 `CAP-001` 等编号冲突。

| 前缀        | 类型 | 说明                                        |
| ----------- | ---- | ------------------------------------------- |
| `CAP-SB-*`  | 能力 | 用户可感知的产品能力                        |
| `PAGE-SB-*` | 页面 | Desktop 页面、Tab、Drawer、Modal 或关键区域 |
| `BTN-SB-*`  | 按钮 | 可点击、可选择或可提交的控件                |
| `ACT-SB-*`  | 动作 | UI、Agent、定时任务或接口执行的原子动作     |
| `FLOW-SB-*` | 流程 | 多动作组成的业务闭环                        |
| `DATA-SB-*` | 数据 | DTO、业务实体、状态、快照和审计对象         |
| `API-SB-*`  | 接口 | REST、Electron IPC、站点适配器或 CLI 边界   |
| `RULE-SB-*` | 规则 | 架构、安全、业务和交互约束                  |
| `TEST-SB-*` | 测试 | 单元、契约、组件、集成、E2E、安全和视觉验收 |

### 0.2 状态体系

| 状态                      | 含义                                        |
| ------------------------- | ------------------------------------------- |
| `PROTO-PASS`              | 交互原型已通过设计 QA，但尚不代表生产能力   |
| `PLANNED-M0`~`PLANNED-M5` | 已纳入对应开发阶段，尚未完成                |
| `IMPLEMENTED`             | 生产代码已完成，尚未通过全部验收            |
| `LOCAL-VERIFIED`          | 生产代码及自动/隔离测试通过，待真实平台验收 |
| `VERIFIED`                | 自动测试和规定的 E2E 已通过，有证据         |
| `PARTIAL`                 | 只完成安全子集，未开放的范围在证据表列明    |
| `BLOCKED-EXTERNAL`        | 代码已就绪，但真实授权、积分或测试商品阻塞  |
| `DEFERRED`                | 明确延期，编号与依赖保留                    |
| `DEPRECATED`              | 已停止使用；编号永久保留，不得复用          |

### 0.3 强制维护规则

1. 开发任何功能前，先定位现有编号；没有编号时先追加编号，再写代码。
2. 每次变更必须检查完整链路：`CAP → PAGE → BTN → ACT → FLOW → DATA → API → RULE → TEST`。
3. 删除功能只把编号标记为 `DEPRECATED`，不得重排或复用编号。
4. 生产能力只有在代码和对应测试通过后才能从 `PLANNED-*` 改为 `VERIFIED`。
5. 每条 `RULE-SB-*` 至少被一个 `TEST-SB-*` 覆盖；高风险规则至少要有单元测试和 E2E/安全测试各一个。
6. 新增接口必须同时补充请求/响应对象、错误码、权限规则和契约测试。
7. 新增按钮必须定义禁用态、加载态、成功态、失败态以及触发动作。
8. 页面原型、PRD 与生产实现不一致时，以已验证生产代码为事实，并立即回写本地图和 PRD。

---

## 1. 能力地图

| ID           | 能力                       | 用户结果                                            | 页面                         | 主流程        | 关键测试                                                                                 | 目标阶段 | 当前状态           |
| ------------ | -------------------------- | --------------------------------------------------- | ---------------------------- | ------------- | ---------------------------------------------------------------------------------------- | -------- | ------------------ |
| `CAP-SB-001` | AI 店脑入口与五 Tab 工作台 | 从 Hermes 一级导航进入完整经营工作台                | `PAGE-SB-001`~`PAGE-SB-006`  | `FLOW-SB-001` | `TEST-SB-001`~`TEST-SB-003`, `TEST-SB-088`, `TEST-SB-114`                                | M0       | `VERIFIED`         |
| `CAP-SB-002` | 抖音来客授权登录           | 通过正常登录或本地 Cookie 文件连接授权门店          | `PAGE-SB-002`                | `FLOW-SB-002` | `TEST-SB-006`~`TEST-SB-012`                                                              | M0       | `VERIFIED`         |
| `CAP-SB-003` | 会话健康与失效重连         | 清楚知道连接是否可用，失效后安全恢复                | `PAGE-SB-001`, `PAGE-SB-002` | `FLOW-SB-003` | `TEST-SB-008`, `TEST-SB-014`, `TEST-SB-023`, `TEST-SB-080`                               | M0       | `VERIFIED`         |
| `CAP-SB-004` | 授权经营数据同步           | 读取门店、商品和聚合交易数据并显示新鲜度            | `PAGE-SB-001`, `PAGE-SB-003` | `FLOW-SB-004` | `TEST-SB-013`, `TEST-SB-015`, `TEST-SB-025`~`TEST-SB-028`, `TEST-SB-099`, `TEST-SB-113`, `TEST-SB-114` | M0       | `VERIFIED`         |
| `CAP-SB-005` | 经营总览                   | 查看 GMV、订单、转化、退款与优先动作                | `PAGE-SB-003`, `PAGE-SB-004` | `FLOW-SB-005` | `TEST-SB-016`, `TEST-SB-017`, `TEST-SB-029`~`TEST-SB-033`, `TEST-SB-099`                 | M1       | `VERIFIED`         |
| `CAP-SB-006` | 商品诊断                   | 定位单个商品的问题、证据、机会值和建议动作          | `PAGE-SB-005`, `PAGE-SB-007` | `FLOW-SB-006` | `TEST-SB-018`, `TEST-SB-031`, `TEST-SB-034`, `TEST-SB-103`                               | M1       | `VERIFIED`         |
| `CAP-SB-007` | 同行对标                   | 基于公开/授权样本分析封面、标题、权益和价格差距     | `PAGE-SB-006`, `PAGE-SB-008` | `FLOW-SB-007` | `TEST-SB-039`, `TEST-SB-040`, `TEST-SB-042`, `TEST-SB-044`, `TEST-SB-049`, `TEST-SB-100` | M2       | `VERIFIED`         |
| `CAP-SB-008` | 商品优化草稿               | 编辑封面、标题、简介、标签、价格和权益并实时预览    | `PAGE-SB-009`                | `FLOW-SB-008` | `TEST-SB-037`, `TEST-SB-038`, `TEST-SB-047`, `TEST-SB-052`~`TEST-SB-055`, `TEST-SB-060`  | M3       | `VERIFIED`         |
| `CAP-SB-009` | 图片 Provider 封面生成     | 使用本店素材通过 Dreamina/Yunwu 生成可审核候选      | `PAGE-SB-010`                | `FLOW-SB-009` | `TEST-SB-045`, `TEST-SB-046`, `TEST-SB-050`, `TEST-SB-051`, `TEST-SB-098`, `TEST-SB-102` | M3       | `VERIFIED`         |
| `CAP-SB-010` | 人工审批                   | 对字段 Diff、证据、利润和风险做明确决策             | `PAGE-SB-011`, `PAGE-SB-012` | `FLOW-SB-010` | `TEST-SB-056`, `TEST-SB-061`, `TEST-SB-063`, `TEST-SB-074`                               | M4       | `VERIFIED`         |
| `CAP-SB-011` | 受控执行与回滚             | 审批后修改平台并验证结果，异常时可回滚              | `PAGE-SB-011`, `PAGE-SB-013` | `FLOW-SB-011` | `TEST-SB-062`, `TEST-SB-072`~`TEST-SB-079`, `TEST-SB-105`~`TEST-SB-107`, `TEST-SB-110`~`TEST-SB-112` | M4       | `BLOCKED-EXTERNAL` |
| `CAP-SB-012` | 专用 AI 店脑 Agent         | 交互式追问经营报告、诊断和方案                      | `PAGE-SB-001`, `PAGE-SB-014` | `FLOW-SB-012` | `TEST-SB-019`, `TEST-SB-020`, `TEST-SB-041`, `TEST-SB-104`                               | M1       | `VERIFIED`         |
| `CAP-SB-013` | 定时巡店                   | 使用 Hermes Cron 定时分析已同步数据、生成诊断和提醒 | `PAGE-SB-011`, `PAGE-SB-015` | `FLOW-SB-013` | `TEST-SB-057`~`TEST-SB-059`, `TEST-SB-064`~`TEST-SB-066`, `TEST-SB-104`, `TEST-SB-108`   | M5       | `VERIFIED`         |
| `CAP-SB-014` | 实验复盘与审计             | 验证改动是否提升转化和毛利润，并追溯所有动作        | `PAGE-SB-011`, `PAGE-SB-013` | `FLOW-SB-014` | `TEST-SB-067`~`TEST-SB-071`, `TEST-SB-109`                                               | M5       | `BLOCKED-EXTERNAL` |

---

## 2. 页面地图

| ID            | 页面/区域                         | 建议生产文件                                            | 关键按钮                   | 读写数据                                    | 当前状态         |
| ------------- | --------------------------------- | ------------------------------------------------------- | -------------------------- | ------------------------------------------- | ---------------- |
| `PAGE-SB-001` | AI 店脑页面壳、顶部连接栏、五 Tab | `apps/desktop/src/app/ai-store-brain/index.tsx`         | `BTN-SB-001`~`BTN-SB-008`  | `DATA-SB-001`, `DATA-SB-002`                | `LOCAL-VERIFIED` |
| `PAGE-SB-002` | 抖音来客连接区                    | `apps/desktop/src/app/ai-store-brain/index.tsx`         | `BTN-SB-009`~`BTN-SB-016`  | `DATA-SB-002`, `DATA-SB-003`                | `LOCAL-VERIFIED` |
| `PAGE-SB-003` | 经营总览 Tab                      | `apps/desktop/src/app/ai-store-brain/overview-tab.tsx`  | `BTN-SB-017`~`BTN-SB-024`  | `DATA-SB-004`, `DATA-SB-005`                | `VERIFIED`       |
| `PAGE-SB-004` | 指标详情/巡店报告区               | `apps/desktop/src/app/ai-store-brain/patrol-tab.tsx`    | `BTN-SB-025`~`BTN-SB-027`  | `DATA-SB-005`, `DATA-SB-006`                | `LOCAL-VERIFIED` |
| `PAGE-SB-005` | 商品诊断 Tab                      | `apps/desktop/src/app/ai-store-brain/diagnosis-tab.tsx` | `BTN-SB-028`~`BTN-SB-035`  | `DATA-SB-007`, `DATA-SB-008`                | `LOCAL-VERIFIED` |
| `PAGE-SB-006` | 同行对标 Tab                      | `apps/desktop/src/app/ai-store-brain/peer-tab.tsx`      | `BTN-SB-036`~`BTN-SB-043`  | `DATA-SB-009`, `DATA-SB-010`                | `LOCAL-VERIFIED` |
| `PAGE-SB-007` | 证据与版本历史区                  | `apps/desktop/src/app/ai-store-brain/diagnosis-tab.tsx` | `BTN-SB-044`~`BTN-SB-046`  | `DATA-SB-008`, `DATA-SB-011`                | `LOCAL-VERIFIED` |
| `PAGE-SB-008` | 同行详情区                        | `apps/desktop/src/app/ai-store-brain/peer-tab.tsx`      | `BTN-SB-047`, `BTN-SB-048` | `DATA-SB-009`                               | `LOCAL-VERIFIED` |
| `PAGE-SB-009` | 优化方案 Tab 与商品预览           | `apps/desktop/src/app/ai-store-brain/optimizer-tab.tsx` | `BTN-SB-049`~`BTN-SB-061`  | `DATA-SB-011`, `DATA-SB-012`                | `LOCAL-VERIFIED` |
| `PAGE-SB-010` | Dreamina 生成区                   | `apps/desktop/src/app/ai-store-brain/optimizer-tab.tsx` | `BTN-SB-062`~`BTN-SB-067`  | `DATA-SB-013`                               | `LOCAL-VERIFIED` |
| `PAGE-SB-011` | 巡店与审批 Tab                    | `apps/desktop/src/app/ai-store-brain/patrol-tab.tsx`    | `BTN-SB-068`~`BTN-SB-076`  | `DATA-SB-014`~`DATA-SB-018`                 | `LOCAL-VERIFIED` |
| `PAGE-SB-012` | 审批卡片与预约执行区              | `apps/desktop/src/app/ai-store-brain/patrol-tab.tsx`    | `BTN-SB-077`~`BTN-SB-081`  | `DATA-SB-012`, `DATA-SB-015`, `DATA-SB-023` | `LOCAL-VERIFIED` |
| `PAGE-SB-013` | 执行详情、实验与审计区            | `apps/desktop/src/app/ai-store-brain/patrol-tab.tsx`    | `BTN-SB-082`~`BTN-SB-087`, `BTN-SB-093` | `DATA-SB-016`~`DATA-SB-019`              | `LOCAL-VERIFIED` |
| `PAGE-SB-014` | AI 店脑 Agent 会话入口            | 复用 Desktop Chat + `ai-store-brain` profile            | `BTN-SB-008`               | `DATA-SB-020`                               | `LOCAL-VERIFIED` |
| `PAGE-SB-015` | 巡店计划区                        | `apps/desktop/src/app/ai-store-brain/patrol-tab.tsx`    | `BTN-SB-088`~`BTN-SB-092`  | `DATA-SB-017`                               | `LOCAL-VERIFIED` |

---

## 3. 按钮地图

### 3.1 全局与登录

| ID           | 控件                    | 页面          | 触发动作     | 主要规则                     |
| ------------ | ----------------------- | ------------- | ------------ | ---------------------------- |
| `BTN-SB-001` | Sidebar「AI 店脑」      | `PAGE-SB-001` | `ACT-SB-001` | `RULE-SB-001`                |
| `BTN-SB-002` | Tab「经营总览」         | `PAGE-SB-001` | `ACT-SB-002` | `RULE-SB-002`                |
| `BTN-SB-003` | Tab「商品诊断」         | `PAGE-SB-001` | `ACT-SB-002` | `RULE-SB-002`                |
| `BTN-SB-004` | Tab「同行对标」         | `PAGE-SB-001` | `ACT-SB-002` | `RULE-SB-002`                |
| `BTN-SB-005` | Tab「优化方案」         | `PAGE-SB-001` | `ACT-SB-002` | `RULE-SB-002`                |
| `BTN-SB-006` | Tab「巡店与审批」       | `PAGE-SB-001` | `ACT-SB-002` | `RULE-SB-002`                |
| `BTN-SB-007` | 连接状态 / 连接抖音来客 | `PAGE-SB-001` | `ACT-SB-003` | `RULE-SB-003`                |
| `BTN-SB-008` | 打开 AI 店脑 Agent      | `PAGE-SB-001` | `ACT-SB-004` | `RULE-SB-004`, `RULE-SB-005` |
| `BTN-SB-009` | 打开 Hermes 登录窗口    | `PAGE-SB-002` | `ACT-SB-005` | `RULE-SB-006`, `RULE-SB-007` |
| `BTN-SB-010` | 我已完成登录            | `PAGE-SB-002` | `ACT-SB-006` | `RULE-SB-008`                |
| `BTN-SB-011` | 使用 Cookie 文件        | `PAGE-SB-002` | `ACT-SB-007` | `RULE-SB-009`~`RULE-SB-012`  |
| `BTN-SB-012` | 确认导入 Cookie         | `PAGE-SB-002` | `ACT-SB-008` | `RULE-SB-009`~`RULE-SB-012`  |
| `BTN-SB-013` | 重新验证会话            | `PAGE-SB-002` | `ACT-SB-006` | `RULE-SB-008`                |
| `BTN-SB-014` | 打开抖音来客后台        | `PAGE-SB-002` | `ACT-SB-009` | `RULE-SB-006`                |
| `BTN-SB-015` | 切换门店                | `PAGE-SB-002` | `ACT-SB-010` | `RULE-SB-013`                |
| `BTN-SB-016` | 断开连接                | `PAGE-SB-002` | `ACT-SB-011` | `RULE-SB-014`                |

### 3.2 经营总览与诊断

| ID           | 控件                  | 页面          | 触发动作                   | 主要规则                     |
| ------------ | --------------------- | ------------- | -------------------------- | ---------------------------- |
| `BTN-SB-017` | 同步数据 / 重试同步   | `PAGE-SB-003` | `ACT-SB-012`               | `RULE-SB-015`                |
| `BTN-SB-018` | 时间范围              | `PAGE-SB-003` | `ACT-SB-013`               | `RULE-SB-016`                |
| `BTN-SB-019` | KPI 卡                | `PAGE-SB-003` | `ACT-SB-014`               | `RULE-SB-017`                |
| `BTN-SB-020` | 对比上周期            | `PAGE-SB-003` | `ACT-SB-015`               | `RULE-SB-016`                |
| `BTN-SB-021` | 查看证据              | `PAGE-SB-003` | `ACT-SB-016`               | `RULE-SB-018`                |
| `BTN-SB-022` | 立即优化              | `PAGE-SB-003` | `ACT-SB-017`               | `RULE-SB-019`                |
| `BTN-SB-023` | 查看完整报告          | `PAGE-SB-003` | `ACT-SB-018`               | `RULE-SB-018`                |
| `BTN-SB-024` | 商品行 / 查看全部商品 | `PAGE-SB-003` | `ACT-SB-019`               | `RULE-SB-002`                |
| `BTN-SB-025` | 复制报告              | `PAGE-SB-004` | `ACT-SB-020`               | `RULE-SB-020`                |
| `BTN-SB-026` | 导出报告              | `PAGE-SB-004` | `ACT-SB-021`               | `RULE-SB-020`                |
| `BTN-SB-027` | 交给 Agent 继续分析   | `PAGE-SB-004` | `ACT-SB-004`               | `RULE-SB-004`                |
| `BTN-SB-028` | 商品搜索              | `PAGE-SB-005` | `ACT-SB-022`               | `RULE-SB-021`                |
| `BTN-SB-029` | 分类/状态筛选         | `PAGE-SB-005` | `ACT-SB-022`               | `RULE-SB-021`                |
| `BTN-SB-030` | 商品排序              | `PAGE-SB-005` | `ACT-SB-022`               | `RULE-SB-021`                |
| `BTN-SB-031` | 商品列表行            | `PAGE-SB-005` | `ACT-SB-023`               | `RULE-SB-022`                |
| `BTN-SB-032` | 查看诊断证据          | `PAGE-SB-005` | `ACT-SB-016`               | `RULE-SB-018`                |
| `BTN-SB-033` | 找同行对标            | `PAGE-SB-005` | `ACT-SB-024`               | `RULE-SB-019`                |
| `BTN-SB-034` | 生成优化方案          | `PAGE-SB-005` | `ACT-SB-025`               | `RULE-SB-019`                |
| `BTN-SB-035` | 重新诊断 / 版本历史   | `PAGE-SB-005` | `ACT-SB-026`, `ACT-SB-027` | `RULE-SB-018`, `RULE-SB-023` |

### 3.3 同行、优化、Dreamina

| ID           | 控件                | 页面          | 触发动作     | 主要规则                     |
| ------------ | ------------------- | ------------- | ------------ | ---------------------------- |
| `BTN-SB-036` | 城市/距离           | `PAGE-SB-006` | `ACT-SB-028` | `RULE-SB-024`                |
| `BTN-SB-037` | 品类/价格带/场景    | `PAGE-SB-006` | `ACT-SB-028` | `RULE-SB-024`                |
| `BTN-SB-038` | 搜索同行            | `PAGE-SB-006` | `ACT-SB-029` | `RULE-SB-024`, `RULE-SB-025` |
| `BTN-SB-039` | 同行卡片复选框      | `PAGE-SB-006` | `ACT-SB-030` | `RULE-SB-026`                |
| `BTN-SB-040` | 查看同行详情        | `PAGE-SB-006` | `ACT-SB-031` | `RULE-SB-025`                |
| `BTN-SB-041` | 保存样本组          | `PAGE-SB-006` | `ACT-SB-032` | `RULE-SB-025`                |
| `BTN-SB-042` | 生成对标结论        | `PAGE-SB-006` | `ACT-SB-033` | `RULE-SB-026`, `RULE-SB-027` |
| `BTN-SB-043` | 换一批              | `PAGE-SB-006` | `ACT-SB-029` | `RULE-SB-024`                |
| `BTN-SB-044` | 查看原始聚合记录    | `PAGE-SB-007` | `ACT-SB-034` | `RULE-SB-010`, `RULE-SB-018` |
| `BTN-SB-045` | 查看版本 Diff       | `PAGE-SB-007` | `ACT-SB-027` | `RULE-SB-023`                |
| `BTN-SB-046` | 恢复历史为新草稿    | `PAGE-SB-007` | `ACT-SB-035` | `RULE-SB-023`                |
| `BTN-SB-047` | 加入/移出同行样本   | `PAGE-SB-008` | `ACT-SB-030` | `RULE-SB-026`                |
| `BTN-SB-048` | 打开公开来源        | `PAGE-SB-008` | `ACT-SB-036` | `RULE-SB-025`                |
| `BTN-SB-049` | 上传参考图          | `PAGE-SB-009` | `ACT-SB-037` | `RULE-SB-028`                |
| `BTN-SB-050` | 从商品素材选择      | `PAGE-SB-009` | `ACT-SB-038` | `RULE-SB-028`                |
| `BTN-SB-051` | 即梦生成封面        | `PAGE-SB-009` | `ACT-SB-039` | `RULE-SB-029`                |
| `BTN-SB-052` | 标题候选 / 重新生成 | `PAGE-SB-009` | `ACT-SB-040` | `RULE-SB-030`                |
| `BTN-SB-053` | 简介编辑            | `PAGE-SB-009` | `ACT-SB-041` | `RULE-SB-030`                |
| `BTN-SB-054` | 标签增删            | `PAGE-SB-009` | `ACT-SB-041` | `RULE-SB-030`                |
| `BTN-SB-055` | 到手价 / 价格锚点   | `PAGE-SB-009` | `ACT-SB-042` | `RULE-SB-031`, `RULE-SB-032` |
| `BTN-SB-056` | 权益与有效期        | `PAGE-SB-009` | `ACT-SB-042` | `RULE-SB-032`                |
| `BTN-SB-057` | 选择封面候选        | `PAGE-SB-009` | `ACT-SB-043` | `RULE-SB-028`                |
| `BTN-SB-058` | 恢复线上版本        | `PAGE-SB-009` | `ACT-SB-044` | `RULE-SB-023`                |
| `BTN-SB-059` | 查看版本历史        | `PAGE-SB-009` | `ACT-SB-027` | `RULE-SB-023`                |
| `BTN-SB-060` | 保存草稿            | `PAGE-SB-009` | `ACT-SB-045` | `RULE-SB-033`                |
| `BTN-SB-061` | 提交审批            | `PAGE-SB-009` | `ACT-SB-046` | `RULE-SB-031`~`RULE-SB-034`  |
| `BTN-SB-062` | Dreamina 模型       | `PAGE-SB-010` | `ACT-SB-047` | `RULE-SB-029`                |
| `BTN-SB-063` | 2K / 4K             | `PAGE-SB-010` | `ACT-SB-047` | `RULE-SB-029`                |
| `BTN-SB-064` | 数量 1 / 3 / 4      | `PAGE-SB-010` | `ACT-SB-047` | `RULE-SB-029`                |
| `BTN-SB-065` | 提示词编辑          | `PAGE-SB-010` | `ACT-SB-047` | `RULE-SB-028`, `RULE-SB-030` |
| `BTN-SB-066` | 开始生成            | `PAGE-SB-010` | `ACT-SB-048` | `RULE-SB-029`                |
| `BTN-SB-067` | 查询/重试/下载结果  | `PAGE-SB-010` | `ACT-SB-049` | `RULE-SB-029`                |

### 3.4 巡店、审批、执行与审计

| ID           | 控件              | 页面          | 触发动作     | 主要规则                     |
| ------------ | ----------------- | ------------- | ------------ | ---------------------------- |
| `BTN-SB-068` | 立即巡店          | `PAGE-SB-011` | `ACT-SB-050` | `RULE-SB-035`                |
| `BTN-SB-069` | 新建巡店计划      | `PAGE-SB-011` | `ACT-SB-051` | `RULE-SB-035`                |
| `BTN-SB-070` | 计划开关          | `PAGE-SB-011` | `ACT-SB-052` | `RULE-SB-035`, `RULE-SB-036` |
| `BTN-SB-071` | 查看待审批方案    | `PAGE-SB-011` | `ACT-SB-053` | `RULE-SB-034`                |
| `BTN-SB-072` | 查看运行详情      | `PAGE-SB-011` | `ACT-SB-054` | `RULE-SB-037`                |
| `BTN-SB-073` | 复盘实验          | `PAGE-SB-011` | `ACT-SB-055` | `RULE-SB-038`                |
| `BTN-SB-074` | 导出审计          | `PAGE-SB-011` | `ACT-SB-056` | `RULE-SB-010`, `RULE-SB-039` |
| `BTN-SB-075` | 暂停/恢复任务     | `PAGE-SB-011` | `ACT-SB-057` | `RULE-SB-036`                |
| `BTN-SB-076` | 删除计划          | `PAGE-SB-011` | `ACT-SB-058` | `RULE-SB-040`                |
| `BTN-SB-077` | 审批确认复选框    | `PAGE-SB-012` | `ACT-SB-059` | `RULE-SB-034`                |
| `BTN-SB-078` | 批准并执行        | `PAGE-SB-012` | `ACT-SB-060` | `RULE-SB-034`, `RULE-SB-041` |
| `BTN-SB-079` | 批准并预约        | `PAGE-SB-012` | `ACT-SB-061` | `RULE-SB-034`, `RULE-SB-041` |
| `BTN-SB-080` | 驳回              | `PAGE-SB-012` | `ACT-SB-062` | `RULE-SB-042`                |
| `BTN-SB-081` | 请求修改          | `PAGE-SB-012` | `ACT-SB-063` | `RULE-SB-042`                |
| `BTN-SB-082` | 重试失败字段      | `PAGE-SB-013` | `ACT-SB-064` | `RULE-SB-041`, `RULE-SB-043` |
| `BTN-SB-083` | 创建回滚审批      | `PAGE-SB-013` | `ACT-SB-065` | `RULE-SB-044`                |
| `BTN-SB-084` | 标记人工处理      | `PAGE-SB-013` | `ACT-SB-066` | `RULE-SB-045`                |
| `BTN-SB-085` | 结束实验          | `PAGE-SB-013` | `ACT-SB-067` | `RULE-SB-038`                |
| `BTN-SB-086` | 按商品/状态筛选   | `PAGE-SB-013` | `ACT-SB-068` | `RULE-SB-021`                |
| `BTN-SB-087` | 查看执行字段 Diff | `PAGE-SB-013` | `ACT-SB-069` | `RULE-SB-023`                |
| `BTN-SB-088` | 频率/时间/时区    | `PAGE-SB-015` | `ACT-SB-070` | `RULE-SB-035`                |
| `BTN-SB-089` | 数据范围          | `PAGE-SB-015` | `ACT-SB-070` | `RULE-SB-036`                |
| `BTN-SB-090` | 自动动作范围      | `PAGE-SB-015` | `ACT-SB-070` | `RULE-SB-034`, `RULE-SB-036` |
| `BTN-SB-091` | 保存巡店计划      | `PAGE-SB-015` | `ACT-SB-071` | `RULE-SB-035`, `RULE-SB-036` |
| `BTN-SB-092` | 取消计划编辑      | `PAGE-SB-015` | `ACT-SB-072` | `RULE-SB-040`                |
| `BTN-SB-093` | 检查平台审核结果  | `PAGE-SB-013` | `ACT-SB-073` | `RULE-SB-061`, `RULE-SB-065` |

---

## 4. 动作地图

| ID           | 动作                    | 输入                           | 输出                | 接口/实现                                | 后续流程                     |
| ------------ | ----------------------- | ------------------------------ | ------------------- | ---------------------------------------- | ---------------------------- |
| `ACT-SB-001` | 打开 AI 店脑路由        | route                          | `PAGE-SB-001`       | Desktop Router                           | `FLOW-SB-001`                |
| `ACT-SB-002` | 切换主 Tab              | tab id                         | active tab          | nanostore/route state                    | `FLOW-SB-001`                |
| `ACT-SB-003` | 打开连接 Drawer         | 无                             | `PAGE-SB-002`       | UI state                                 | `FLOW-SB-002`                |
| `ACT-SB-004` | 打开专用 Agent 会话     | store/product/plan context IDs | Chat session        | profile/session API                      | `FLOW-SB-012`                |
| `ACT-SB-005` | 打开隔离登录窗口        | login URL                      | WebView             | `API-SB-001`                             | `FLOW-SB-002`                |
| `ACT-SB-006` | 验证登录会话            | store hint?                    | `DATA-SB-002`       | `API-SB-002`, `API-SB-005`               | `FLOW-SB-002`, `FLOW-SB-003` |
| `ACT-SB-007` | 选择 Cookie 文件        | 无                             | file handle in main | `API-SB-003`                             | `FLOW-SB-002`                |
| `ACT-SB-008` | 解析并导入 Cookie       | file handle + confirmation     | sanitized summary   | `API-SB-004`                             | `FLOW-SB-002`                |
| `ACT-SB-009` | 打开授权后台            | URL                            | WebView             | `API-SB-001`                             | `FLOW-SB-003`                |
| `ACT-SB-010` | 切换门店                | store id                       | active store        | `API-SB-006`                             | `FLOW-SB-004`                |
| `ACT-SB-011` | 断开并清凭证            | delete-data flag               | disconnected        | `API-SB-007`                             | `FLOW-SB-003`                |
| `ACT-SB-012` | 同步授权数据            | expected store + range         | sync run            | `API-SB-044` → `API-SB-038`, `API-SB-008`, `API-SB-009` | `FLOW-SB-004`                |
| `ACT-SB-013` | 设置数据区间            | range                          | query state         | local state                              | `FLOW-SB-005`                |
| `ACT-SB-014` | 读取指标详情            | metric + range                 | evidence            | `API-SB-011`                             | `FLOW-SB-005`                |
| `ACT-SB-015` | 切换周期对比            | boolean                        | chart series        | local query                              | `FLOW-SB-005`                |
| `ACT-SB-016` | 打开证据                | evidence ids                   | `PAGE-SB-007`       | `API-SB-013`                             | `FLOW-SB-005`, `FLOW-SB-006` |
| `ACT-SB-017` | 将机会带入优化          | product + diagnosis            | plan seed           | local route state                        | `FLOW-SB-008`                |
| `ACT-SB-018` | 读取巡店报告            | run id                         | report              | `API-SB-012`                             | `FLOW-SB-005`                |
| `ACT-SB-019` | 选择/跳转商品           | product id                     | selected product    | local state                              | `FLOW-SB-006`                |
| `ACT-SB-020` | 复制脱敏报告            | report id                      | clipboard text      | renderer clipboard                       | `FLOW-SB-005`                |
| `ACT-SB-021` | 导出报告                | report id + format             | artifact            | `API-SB-012`                             | `FLOW-SB-005`                |
| `ACT-SB-022` | 搜索/筛选/排序商品      | query                          | product page        | `API-SB-014`                             | `FLOW-SB-006`                |
| `ACT-SB-023` | 读取商品诊断            | product id + range             | diagnosis           | `API-SB-015`                             | `FLOW-SB-006`                |
| `ACT-SB-024` | 将商品带入对标          | product context                | benchmark query     | local route state                        | `FLOW-SB-007`                |
| `ACT-SB-025` | 创建方案种子            | diagnosis id                   | draft               | `API-SB-019`                             | `FLOW-SB-008`                |
| `ACT-SB-026` | 重新诊断                | product + data version         | diagnosis           | `API-SB-016`                             | `FLOW-SB-006`                |
| `ACT-SB-027` | 读取版本历史/Diff       | product/plan id                | versions            | `API-SB-017`                             | `FLOW-SB-008`, `FLOW-SB-011` |
| `ACT-SB-028` | 编辑同行查询            | filters                        | query               | local state                              | `FLOW-SB-007`                |
| `ACT-SB-029` | 搜索同行样本            | filters + cursor               | peer candidates     | `API-SB-018`                             | `FLOW-SB-007`                |
| `ACT-SB-030` | 选择同行样本            | peer id                        | selected set        | local state                              | `FLOW-SB-007`                |
| `ACT-SB-031` | 读取同行详情            | peer id                        | detail              | `API-SB-018`                             | `FLOW-SB-007`                |
| `ACT-SB-032` | 保存同行样本组          | selected ids + name            | peer group          | `API-SB-018`                             | `FLOW-SB-007`                |
| `ACT-SB-033` | 生成对标结论            | product + peer group           | findings            | `API-SB-019`                             | `FLOW-SB-007`, `FLOW-SB-008` |
| `ACT-SB-034` | 读取聚合证据记录        | evidence id                    | sanitized rows      | `API-SB-013`                             | `FLOW-SB-006`                |
| `ACT-SB-035` | 恢复版本为新草稿        | version id                     | draft               | `API-SB-020`                             | `FLOW-SB-008`                |
| `ACT-SB-036` | 打开同行公开来源        | source URL                     | external browser    | Electron safe open                       | `FLOW-SB-007`                |
| `ACT-SB-037` | 上传本店参考图          | file                           | asset               | `API-SB-021`                             | `FLOW-SB-009`                |
| `ACT-SB-038` | 选择本店素材            | asset id                       | selected asset      | `API-SB-021`                             | `FLOW-SB-009`                |
| `ACT-SB-039` | 打开 Dreamina 参数页    | plan id                        | `PAGE-SB-010`       | UI state                                 | `FLOW-SB-009`                |
| `ACT-SB-040` | 生成标题候选            | plan + direction               | candidates          | `API-SB-019`                             | `FLOW-SB-008`                |
| `ACT-SB-041` | 编辑内容字段            | field + value                  | dirty draft         | nanostore                                | `FLOW-SB-008`                |
| `ACT-SB-042` | 编辑价格/权益并重算利润 | values                         | profit preview      | client rule + API validation             | `FLOW-SB-008`                |
| `ACT-SB-043` | 选择封面候选            | asset id                       | draft cover         | nanostore                                | `FLOW-SB-008`                |
| `ACT-SB-044` | 恢复线上基线            | plan id                        | draft reset         | `API-SB-020`                             | `FLOW-SB-008`                |
| `ACT-SB-045` | 保存优化草稿            | draft                          | saved plan          | `API-SB-020`                             | `FLOW-SB-008`                |
| `ACT-SB-046` | 提交审批                | plan id                        | approval            | `API-SB-022`                             | `FLOW-SB-010`                |
| `ACT-SB-047` | 配置 Dreamina 任务      | model/resolution/count/prompt  | task input          | local state + CLI help catalog           | `FLOW-SB-009`                |
| `ACT-SB-048` | 提交 Dreamina 任务      | task input                     | submit id           | `API-SB-023`                             | `FLOW-SB-009`                |
| `ACT-SB-049` | 查询 Dreamina 结果      | submit id                      | assets/status       | `API-SB-023`                             | `FLOW-SB-009`                |
| `ACT-SB-050` | 创建一次巡店运行        | store + scope                  | run id              | `API-SB-024`                             | `FLOW-SB-013`                |
| `ACT-SB-051` | 打开计划编辑            | schedule?                      | `PAGE-SB-015`       | UI state                                 | `FLOW-SB-013`                |
| `ACT-SB-052` | 启停巡店计划            | schedule id + enabled          | updated schedule    | `API-SB-025`                             | `FLOW-SB-013`                |
| `ACT-SB-053` | 打开审批详情            | approval id                    | `PAGE-SB-012`       | `API-SB-026`                             | `FLOW-SB-010`                |
| `ACT-SB-054` | 读取运行/执行详情       | run id                         | detail              | `API-SB-027`                             | `FLOW-SB-011`, `FLOW-SB-014` |
| `ACT-SB-055` | 计算实验结果            | experiment id                  | analysis            | `API-SB-028`                             | `FLOW-SB-014`                |
| `ACT-SB-056` | 导出审计                | filters                        | artifact            | `API-SB-029`                             | `FLOW-SB-014`                |
| `ACT-SB-057` | 暂停/恢复运行           | run id                         | status              | `API-SB-024`                             | `FLOW-SB-013`                |
| `ACT-SB-058` | 删除计划                | schedule id                    | deleted             | `API-SB-025`                             | `FLOW-SB-013`                |
| `ACT-SB-059` | 确认审批风险            | checkbox                       | local confirmation  | UI state                                 | `FLOW-SB-010`                |
| `ACT-SB-060` | 批准并创建执行          | approval id                    | execution id        | `API-SB-026`, `API-SB-030`               | `FLOW-SB-010`, `FLOW-SB-011` |
| `ACT-SB-061` | 批准并预约执行          | approval id + time             | scheduled execution | `API-SB-037`                             | `FLOW-SB-011`                |
| `ACT-SB-062` | 驳回方案                | approval id + reason           | rejected            | `API-SB-026`                             | `FLOW-SB-010`                |
| `ACT-SB-063` | 请求修改                | approval id + notes            | draft revision      | `API-SB-026`                             | `FLOW-SB-010`                |
| `ACT-SB-064` | 重试失败字段            | execution id                   | new approval plan   | `API-SB-035`                             | `FLOW-SB-011`                |
| `ACT-SB-065` | 创建回滚审批            | execution id                   | rollback approval   | `API-SB-032`                             | `FLOW-SB-011`                |
| `ACT-SB-066` | 标记人工处理并复核      | execution id + fresh snapshot  | verified state      | `API-SB-036`                             | `FLOW-SB-011`                |
| `ACT-SB-067` | 结束实验                | experiment id                  | closed result       | `API-SB-028`                             | `FLOW-SB-014`                |
| `ACT-SB-068` | 筛选运行/审计           | filters                        | page                | local query/API                          | `FLOW-SB-014`                |
| `ACT-SB-069` | 读取执行字段 Diff       | execution id                   | diff                | `API-SB-027`                             | `FLOW-SB-011`                |
| `ACT-SB-070` | 编辑巡店计划            | form                           | draft schedule      | local state                              | `FLOW-SB-013`                |
| `ACT-SB-071` | 保存巡店计划            | schedule                       | cron job            | `API-SB-025`, `API-SB-033`               | `FLOW-SB-013`                |
| `ACT-SB-072` | 放弃计划编辑            | dirty flag                     | closed/confirm      | UI state                                 | `FLOW-SB-013`                |
| `ACT-SB-073` | 重读平台审核结果        | execution + product ids        | pending/succeeded   | `API-SB-040`, `API-SB-041`               | `FLOW-SB-011`                |

---

## 5. 流程地图

### `FLOW-SB-001` 页面进入与数据门禁

```text
BTN-SB-001 → ACT-SB-001 → PAGE-SB-001
→ API-SB-010 读取连接状态
→ connected: 显示五 Tab 数据
→ disconnected/expired: 锁定业务数据 + BTN-SB-007
```

### `FLOW-SB-002` 登录与首次同步

```text
BTN-SB-007 → PAGE-SB-002
→ 正常登录: BTN-SB-009 → ACT-SB-005 → 用户完成平台验证 → BTN-SB-010
或 Cookie: BTN-SB-011 → ACT-SB-007 → 脱敏摘要 → BTN-SB-012 → ACT-SB-008
→ ACT-SB-006 验证账号 + 门店 + 授权数据接口
→ connected → ACT-SB-012 首次同步 → FLOW-SB-004
```

### `FLOW-SB-003` 会话健康、失效与断开

```text
connected → 定时/动作前 ACT-SB-006
→ valid: 更新 lastVerifiedAt
→ expiring/expired: 暂停写任务与 Cron → 提醒用户重新登录
→ CAPTCHA/风控: 自动动作立即停止
→ BTN-SB-016 → ACT-SB-011 → 清专用分区凭证 → 锁定数据
```

### `FLOW-SB-004` 授权数据同步

```text
ACT-SB-012 → 站点适配器在已登录 WebView 读取白名单数据
→ API-SB-044 由 Electron 主进程串行读取、创建同步并入库；Renderer 只接收 sync run
→ 主进程调用 API-SB-009 接收脱敏批次 → DATA-SB-004
→ 数据质量检查 + 游标提交 → DATA-SB-005 / DATA-SB-007
→ 更新 dataAsOf、sync run、错误摘要
```

### `FLOW-SB-005` 总览与报告

```text
PAGE-SB-003 → API-SB-011 overview
→ KPI + 趋势 + AI 今日结论 + 优先商品
→ BTN-SB-021 追证据 / BTN-SB-022 进入优化 / BTN-SB-023 查看报告
→ API-SB-012 汇总同一指标区间、数据截止、覆盖率和最多 3 项优先动作
→ BTN-SB-025 复制 Markdown / BTN-SB-026 导出 Markdown，并保留非因果声明
```

### `FLOW-SB-006` 商品诊断

```text
ACT-SB-022 商品检索 → ACT-SB-023 读取诊断
→ 漏斗 + 问题 + 证据 + 机会值
→ ACT-SB-024 同行对标 或 ACT-SB-025 优化草稿
```

### `FLOW-SB-007` 同行对标

```text
用户点击“AI 搜索公开同行” → 专用 ai-store-brain Agent 使用 web_search
→ CLI 严格 JSON schema 导入 1~5 条公开 HTTPS 结构化摘要（禁止凭证、DOM、图片和同行原文）
→ 价格必须标注 exact/starting_from/range/unknown 与 package/per_person/per_hour/unknown；只有 exact + package 进入套餐中位价
→ ACT-SB-028 查询条件 → ACT-SB-029 公开/授权样本
→ 样本质量与来源检查 → ACT-SB-030 选择 2~5 个
→ ACT-SB-033 生成可借鉴结构、差距、不建议照搬、待验证假设
```

### `FLOW-SB-008` 优化草稿

```text
诊断/对标 seed → DATA-SB-012 draft
→ 编辑封面、标题、简介、标签、价格、权益
→ 利润/事实/平台限制校验 → ACT-SB-045 保存
→ ACT-SB-046 提交审批
```

### `FLOW-SB-009` Dreamina 封面生成

```text
本店参考图 → 文件签名/大小/MIME 校验 → 去重 → 人工批准为可用素材
→ 只把批准素材的本地路径交给 Dreamina image2image；无参考图时才走 text2image
→ dreamina 子命令 help 能力探测
→ 显示当前支持模型/分辨率/数量和预计积分
→ 用户确认付费参数 → ACT-SB-048 submit
→ 必须获得 submit_id + querying/success
→ ACT-SB-049 query_result → 校验签名/大小/路径并落盘 → 仅通过素材 ID 加载预览/下载
→ 审核候选 → ACT-SB-043 设为草稿封面
```

### `FLOW-SB-010` 审批

```text
ACT-SB-046 → DATA-SB-015 pending
→ PAGE-SB-012 展示字段 Diff、证据、利润、风险、回滚点
→ ACT-SB-059 明确确认
→ 批准 / 预约 / 驳回 / 请求修改
```

### `FLOW-SB-011` 执行、验证与回滚

```text
approved → 执行前重验登录 + 权限 + baselineVersion + 利润线
→ 立即执行；或 ACT-SB-061 预约在审批有效期内的时间
→ Desktop 到点按数据库租约只领取一次，临时生成 5 分钟授权；关闭期间在下次启动后处理
→ API-SB-030 创建幂等执行 → API-SB-034 后端原子核销一次性授权
→ API-SB-005 编译期白名单站点动作 → 主进程重读线上值
→ 若当前编辑页只有“提交审核”，默认在改写输入前返回 PLATFORM_REVIEW_REQUIRED
→ 用户在原生二次确认中明确接受异步风险后才填写并提交；执行保持 running / pending_review
→ BTN-SB-093 → API-SB-040 专用会话重读 → API-SB-041 串行验真
→ 仍为基线：继续等待；已变为批准值：succeeded；第三个值：BASELINE_CONFLICT
→ API-SB-031 主进程回传逐字段验证结果
→ success: verified + rollback snapshot
→ partial/failed: API-SB-035 只把未成功字段生成新审批；或 API-SB-036 人工处理后重读
→ 预约失败：记录终态失败并使未核销审批过期，不自动反复写平台
→ rollback: ACT-SB-065 → 新审批 → 受控恢复
```

### `FLOW-SB-012` 专用 Agent 交互

```text
BTN-SB-008/BTN-SB-027 → ai-store-brain profile 新会话
→ 只传 storeId/productId/planId/range
→ Agent 通过 service-gated 能力读取脱敏业务数据
→ 生成报告/诊断/草稿；写操作仍进入 FLOW-SB-010
```

### `FLOW-SB-013` 定时巡店

```text
PAGE-SB-015 → ACT-SB-070 → ACT-SB-071 → Hermes Cron job
→ Desktop 立即巡店：FLOW-SB-003 会话检查 → FLOW-SB-004 同步 → FLOW-SB-006
→ Headless Cron：只读取最近脱敏同步；超过 24 小时失败关闭并提醒回 Desktop 同步
→ 只生成诊断/草稿/提醒；永不无审批写平台
```

### `FLOW-SB-014` 实验与审计

```text
执行 verified + 目标指标已授权 → 创建 DATA-SB-018 实验
→ 保存变量、基线区间、实验周期、利润保护线、停止条件
→ 只有同步到晚于基线期的新经营数据才允许复盘
→ ACT-SB-055 复盘 → 保留 / 再实验 / 回滚
→ 所有阶段写 DATA-SB-019 审计事件
```

---

## 6. 数据地图

| ID            | 数据                                         | 建议位置/存储                                                       | 生产方           | 消费方          | 敏感级别             |
| ------------- | -------------------------------------------- | ------------------------------------------------------------------- | ---------------- | --------------- | -------------------- |
| `DATA-SB-001` | 页面查询状态                                 | feature nanostores                                                  | UI               | 五 Tab          | 低                   |
| `DATA-SB-002` | `ConnectionStatus`                           | Electron IPC + service summary                                      | `API-SB-002`     | 全局/登录       | 中，必须脱敏         |
| `DATA-SB-003` | Cookie 导入摘要                              | Electron main memory only                                           | `API-SB-004`     | 登录 Drawer     | 高；禁止值回传       |
| `DATA-SB-004` | `SyncBatch`                                  | 插件本地数据库                                                      | `API-SB-009`     | 同步/计算       | 中                   |
| `DATA-SB-005` | `StoreMetricDaily`                           | 插件本地数据库                                                      | 同步计算         | 总览/实验       | 中                   |
| `DATA-SB-006` | `OverviewReport`                             | 插件本地数据库                                                      | Agent/规则引擎   | 总览/导出       | 中                   |
| `DATA-SB-007` | `Product` + `ProductMetricDaily`             | 插件本地数据库                                                      | 同步             | 诊断/优化       | 中                   |
| `DATA-SB-008` | `Diagnosis` + `Evidence[]`                   | 插件本地数据库                                                      | 诊断引擎         | 总览/诊断/Agent | 中                   |
| `DATA-SB-009` | `PeerSample`（来源日期、价格口径、计价单位） | 插件本地数据库                                                      | 同行适配器       | 对标            | 公开/低              |
| `DATA-SB-010` | `PeerGroup` + `BenchmarkFinding`             | 插件本地数据库                                                      | 对标流程         | 优化            | 低                   |
| `DATA-SB-011` | `ProductVersion` + `FieldDiff`               | 插件本地数据库                                                      | 同步/执行        | 历史/回滚       | 中                   |
| `DATA-SB-012` | `OptimizationPlan`                           | 插件本地数据库                                                      | 优化编辑器       | 审批/执行       | 中                   |
| `DATA-SB-013` | `GeneratedAssetTask`                         | 插件 DB + 本地资产目录                                              | Dreamina adapter | 优化/审计       | 中                   |
| `DATA-SB-014` | `PatrolRun`                                  | 插件本地数据库                                                      | Agent/Cron       | 巡店页          | 中                   |
| `DATA-SB-015` | `Approval` + one-time token digest           | 插件本地数据库                                                      | 审批 API         | 执行服务        | 高；不存明文令牌     |
| `DATA-SB-016` | `Execution` + `FieldResult[]`（含 `pending_review`） | 插件本地数据库                                                 | 执行服务         | 执行详情        | 高                   |
| `DATA-SB-017` | `PatrolSchedule`                             | 插件 DB + Hermes Cron job id                                        | 计划 API         | Cron/巡店页     | 中                   |
| `DATA-SB-018` | `Experiment`                                 | 插件本地数据库                                                      | 执行/分析        | 实验复盘        | 中                   |
| `DATA-SB-019` | `AuditEvent`                                 | append-only 本地表                                                  | 所有写流程       | 审计页          | 高；无敏感值         |
| `DATA-SB-020` | `AgentContextRef`                            | 会话消息中的 ID 引用                                                | UI               | 专用 Agent      | 低；禁止 DOM/Cookie  |
| `DATA-SB-021` | `AdapterResult<T>`                           | WebView → Electron → service                                        | 站点适配器       | 同步/执行       | 高；严格白名单       |
| `DATA-SB-022` | `RollbackSnapshot`                           | 插件本地数据库                                                      | 执行前           | 回滚流程        | 高                   |
| `DATA-SB-023` | `ScheduledPlanExecution`                     | 插件本地数据库 + Electron 非敏感唤醒标记                            | 审批/桌面调度    | 执行服务/审批页 | 高；不存授权明文     |
| `DATA-SB-024` | `OwnedAsset`                                 | 插件 DB + `<HERMES_HOME>/ai-store-brain/assets/owned`               | 素材导入         | Dreamina/优化页 | 中；仅本店有权素材   |
| `DATA-SB-025` | `GeneratedAssetOutput`                       | 插件 DB + `<HERMES_HOME>/ai-store-brain/assets/generated/{task_id}` | Dreamina adapter | 优化页预览/下载 | 中；路径仅服务端可见 |

---

## 7. 接口地图

### 7.1 Electron IPC / Browser Adapter

| ID           | 接口                                  | 方法/动作 | 输入                             | 输出                        | 状态             |
| ------------ | ------------------------------------- | --------- | -------------------------------- | --------------------------- | ---------------- |
| `API-SB-001` | `storeBrain.session.openLogin`        | IPC       | 固定登录 URL                     | window state                | `LOCAL-VERIFIED` |
| `API-SB-002` | `storeBrain.session.verify`           | IPC       | 无                               | `DATA-SB-002`               | `LOCAL-VERIFIED` |
| `API-SB-003` | `storeBrain.session.selectCookieFile` | IPC       | 无                               | import ID + 脱敏摘要        | `LOCAL-VERIFIED` |
| `API-SB-004` | `storeBrain.cookies.commit/cancel`    | IPC       | import ID + confirm              | sanitized status            | `LOCAL-VERIFIED` |
| `API-SB-005` | `storeBrain.adapter.execute`          | IPC       | 已批准的 plan id                 | 验真后的 `DATA-SB-016`      | `LOCAL-VERIFIED` |
| `API-SB-006` | `PUT /stores/{id}/select`             | HTTP      | store id                         | connection summary          | `LOCAL-VERIFIED` |
| `API-SB-007` | `storeBrain.session.disconnect`       | IPC       | 无                               | disconnected result         | `LOCAL-VERIFIED` |
| `API-SB-038` | `storeBrain.session.readSnapshot`     | IPC       | Asia/Shanghai 自然日区间         | 商品 + 门店聚合指标脱敏快照 | `VERIFIED`       |
| `API-SB-040` | `storeBrain.adapter.verifyPendingReview` | IPC     | execution + product ids          | `DATA-SB-016`               | `LOCAL-VERIFIED` |
| `API-SB-042` | `hermes:api` AI 店脑敏感路径防火墙    | IPC       | Renderer API 请求/响应           | 放行或失败关闭              | `LOCAL-VERIFIED` |
| `API-SB-043` | `storeBrain.adapter.verifyManualHandling` | IPC    | execution + product ids          | `DATA-SB-016`               | `LOCAL-VERIFIED` |
| `API-SB-044` | `storeBrain.adapter.syncAuthorizedSnapshot` | IPC   | range + expected store id        | `DATA-SB-004` sync run      | `LOCAL-VERIFIED` |

`API-SB-005` 只接受已批准的 plan ID。Electron 主进程从服务端取得一次性授权，再调用编译期注册的 title action；不允许 Renderer、Agent 或后端提交任意 JavaScript，也不把授权返回页面进程。

### 7.2 AI 店脑服务 API

统一前缀：`/api/plugins/ai-store-brain`

| ID           | 方法与路径                                                                             | 用途                                                 | 主要数据                                    | 状态             |
| ------------ | -------------------------------------------------------------------------------------- | ---------------------------------------------------- | ------------------------------------------- | ---------------- |
| `API-SB-008` | `POST /sync-runs`                                                                      | 创建同步运行                                         | `DATA-SB-014`                               | `VERIFIED`       |
| `API-SB-009` | `POST /sync-runs/{id}/ingest`                                                          | 接收编译适配器脱敏快照                               | `DATA-SB-004`                               | `VERIFIED`       |
| `API-SB-010` | `GET /connection`                                                                      | 获取业务侧连接摘要                                   | `DATA-SB-002`                               | `VERIFIED`       |
| `API-SB-011` | `GET /overview`                                                                        | 获取总览与指标详情                                   | `DATA-SB-005`, `DATA-SB-006`                | `VERIFIED`       |
| `API-SB-012` | `GET /reports/{run_id}` + UI export                                                    | 读取/复制/导出巡店报告                               | `DATA-SB-006`                               | `LOCAL-VERIFIED` |
| `API-SB-013` | `GET /evidence/{id}`                                                                   | 读取脱敏证据摘要                                     | `DATA-SB-008`                               | `LOCAL-VERIFIED` |
| `API-SB-014` | `GET /products`                                                                        | 商品列表、搜索、筛选、排序                           | `DATA-SB-007`                               | `LOCAL-VERIFIED` |
| `API-SB-015` | `GET /products/{id}/diagnoses`                                                         | 读取商品诊断                                         | `DATA-SB-008`                               | `LOCAL-VERIFIED` |
| `API-SB-016` | `POST /products/{id}/diagnoses`                                                        | 重新诊断                                             | `DATA-SB-008`                               | `LOCAL-VERIFIED` |
| `API-SB-017` | `GET /products/{id}/versions`                                                          | 版本历史                                             | `DATA-SB-011`                               | `LOCAL-VERIFIED` |
| `API-SB-018` | `/peer-samples` + `/peer-groups`                                                       | 公开样本、筛选和样本组                               | `DATA-SB-009`, `DATA-SB-010`                | `LOCAL-VERIFIED` |
| `API-SB-019` | `POST /analysis/generate`                                                              | 生成结构化对标结论                                   | `DATA-SB-010`, `DATA-SB-012`                | `LOCAL-VERIFIED` |
| `API-SB-020` | `POST/PATCH /plans`                                                                    | 创建、保存和策略化草稿                               | `DATA-SB-012`                               | `LOCAL-VERIFIED` |
| `API-SB-021` | `GET/POST /assets/owned` + decision                                                    | 本店素材导入、去重、审核与选择                       | `DATA-SB-024`                               | `LOCAL-VERIFIED` |
| `API-SB-022` | `POST /plans/{id}/submit`                                                              | 校验并提交审批                                       | `DATA-SB-015`                               | `LOCAL-VERIFIED` |
| `API-SB-023` | `POST/GET /assets/dreamina`                                                            | Dreamina 提交和查询                                  | `DATA-SB-013`                               | `LOCAL-VERIFIED` |
| `API-SB-024` | `GET/POST /runs`                                                                       | 只读巡店运行与记录                                   | `DATA-SB-014`                               | `LOCAL-VERIFIED` |
| `API-SB-025` | `GET/PUT/DELETE /schedules/{store}`                                                    | 巡店计划                                             | `DATA-SB-017`                               | `LOCAL-VERIFIED` |
| `API-SB-026` | `/approvals` + `/{id}/decision`                                                        | 审批详情、批准、驳回、请求修改                       | `DATA-SB-015`                               | `LOCAL-VERIFIED` |
| `API-SB-027` | `GET /executions/{id}`                                                                 | 执行详情和字段状态                                   | `DATA-SB-016`                               | `LOCAL-VERIFIED` |
| `API-SB-028` | `GET/POST /experiments` + complete                                                     | 实验创建、复盘、再实验和结束                         | `DATA-SB-018`                               | `LOCAL-VERIFIED` |
| `API-SB-029` | `GET /audit-events` + UI export                                                        | 审计查询与脱敏导出                                   | `DATA-SB-019`                               | `LOCAL-VERIFIED` |
| `API-SB-030` | `POST /executions`                                                                     | 从有效审批创建幂等执行                               | `DATA-SB-016`                               | `LOCAL-VERIFIED` |
| `API-SB-031` | `POST /executions/{id}/verify`                                                         | 主进程回传逐字段重读验证                             | `DATA-SB-016`                               | `LOCAL-VERIFIED` |
| `API-SB-032` | `POST /executions/{id}/rollback`                                                       | 创建回滚审批                                         | `DATA-SB-022`                               | `LOCAL-VERIFIED` |
| `API-SB-033` | Hermes Cron jobs API                                                                   | 创建/更新/停用巡店 job                               | `DATA-SB-017`                               | `LOCAL-VERIFIED` |
| `API-SB-034` | `POST /executions/{id}/authorize`                                                      | 写入前原子核销一次性授权                             | `DATA-SB-015`, `DATA-SB-016`                | `LOCAL-VERIFIED` |
| `API-SB-035` | `POST /executions/{id}/retry`                                                          | 仅为未成功字段创建新审批                             | `DATA-SB-012`, `DATA-SB-015`                | `LOCAL-VERIFIED` |
| `API-SB-036` | `POST /executions/{id}/manual-verify`                                                  | 人工处理后用新快照逐字段复核                         | `DATA-SB-016`                               | `LOCAL-VERIFIED` |
| `API-SB-037` | `POST /approvals/{id}/schedule` + `/scheduled-executions` claim/complete + Desktop IPC | 人工批准预约、租约领取、到点执行和终态回写           | `DATA-SB-015`, `DATA-SB-016`, `DATA-SB-023` | `LOCAL-VERIFIED` |
| `API-SB-039` | `GET /assets/generated/{task_id}/outputs/{asset_id}`（兼容旧 Dreamina 路由）            | 以任务/素材 ID 返回校验后的 data URL，不暴露本地路径 | `DATA-SB-025`                               | `LOCAL-VERIFIED` |
| `API-SB-041` | `POST /executions/{id}/review-verify`                                                  | 以专用会话新快照解析异步审核结果                   | `DATA-SB-016`                               | `LOCAL-VERIFIED` |

### 7.3 Dreamina CLI 边界

- `dreamina -h`：能力发现。
- `dreamina <subcommand> -h`：每次真实提交前确认当前模型、尺寸和参数支持。
- 图片生成按实际能力选择 `text2image` 或 `image2image`。
- `query_result --submit_id=<id>`：异步结果查询。
- `user_credit`：显示预算或积分前检查。
- 不在前端硬编码“所有命令都支持 5.0/5.0Pro/4K”；用户指定模型时，以当前 CLI help 为准。

### 7.4 Yunwu 图片 Provider 边界

- API Key 只从隔离 `ai-store-brain` profile 的 `YUNWU_API_KEY` 读取，不进入 Renderer、SQLite、审计、错误响应或 Git。
- 默认模型固定为 `gemini-3.1-flash-lite-image`，页面不能提交任意 base URL 或模型名。
- 有 1—4 张已审核本店素材时使用 `/v1/images/edits` 图生图；没有参考图时使用 `/v1/images/generations` 文生图兜底。
- 仅接受 `data[].b64_json` 或公网 HTTPS 图片 URL；下载禁止自动重定向，每一跳先验证公网地址，最多 3 次重定向。
- 生成图片必须通过 PNG/JPEG/WebP 文件签名、8 MB 上限、任务目录归属与 SHA-256 校验；页面只按素材 ID 读取 data URL。
- 2026-07-25 真实最小请求已到达 Yunwu，但指定模型返回 HTTP 503“无可用渠道”；不得改用其他模型冒充通过。

---

## 8. 规则地图

| ID            | 规则                                                                                                                                                                               | 覆盖对象                     | 测试                                        |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------- | ------------------------------------------- |
| `RULE-SB-001` | 新功能以独立路由和 feature 目录接入，不把 route root 变成控制器                                                                                                                    | `CAP-SB-001`                 | `TEST-SB-001`, `TEST-SB-002`                |
| `RULE-SB-002` | 五 Tab 切换保留当前业务上下文；未登录时名称可见但数据锁定                                                                                                                          | `PAGE-SB-001`                | `TEST-SB-003`, `TEST-SB-026`                |
| `RULE-SB-003` | 登录是业务数据硬门槛，不显示模拟“最新数据”                                                                                                                                         | `FLOW-SB-001`                | `TEST-SB-021`, `TEST-SB-026`                |
| `RULE-SB-004` | Agent 只接收业务 ID 和脱敏摘要，不接收 Cookie、DOM、Token                                                                                                                          | `FLOW-SB-012`                | `TEST-SB-019`, `TEST-SB-035`                |
| `RULE-SB-005` | 专用 Agent 系统提示词和工具集在长会话中保持稳定                                                                                                                                    | `CAP-SB-012`                 | `TEST-SB-020`, `TEST-SB-041`                |
| `RULE-SB-006` | 登录与后台复用 `persist:hermes-browser-ai-store-brain` 专用分区                                                                                                                    | `FLOW-SB-002`                | `TEST-SB-006`, `TEST-SB-022`                |
| `RULE-SB-007` | 只允许 HTTPS 抖音必要域名；禁止 file/javascript/data/hermes 等协议                                                                                                                 | `API-SB-001`                 | `TEST-SB-007`, `TEST-SB-036`                |
| `RULE-SB-008` | 登录成功必须验证账号、门店和授权数据接口，不能只看 Cookie 是否存在                                                                                                                 | `ACT-SB-006`                 | `TEST-SB-008`, `TEST-SB-023`                |
| `RULE-SB-009` | Cookie 文件只在 Electron main 本地解析，Renderer/模型/HTTP 不得收到值                                                                                                              | `API-SB-003`, `API-SB-004`   | `TEST-SB-009`, `TEST-SB-035`                |
| `RULE-SB-010` | 日志、报告、审计和错误不得泄露凭证、顾客 PII、完整 DOM 或原始上游响应                                                                                                              | 全链路                       | `TEST-SB-010`, `TEST-SB-035`, `TEST-SB-048` |
| `RULE-SB-011` | Cookie 域名只允许 `douyin.com`、`.douyin.com`、`life.douyin.com`、`.life.douyin.com`                                                                                               | `ACT-SB-008`                 | `TEST-SB-011`, `TEST-SB-036`                |
| `RULE-SB-012` | Cookie 需校验格式、Secure、SameSite、expiry 和重复项；失败默认不导入                                                                                                               | `ACT-SB-008`                 | `TEST-SB-012`, `TEST-SB-023`                |
| `RULE-SB-013` | 切换门店必须清空不兼容缓存并重新同步，不混合不同门店数据                                                                                                                           | `ACT-SB-010`                 | `TEST-SB-013`, `TEST-SB-027`                |
| `RULE-SB-014` | 断开只清专用分区凭证，不影响其他 Hermes Profile；历史数据删除需单独确认                                                                                                            | `ACT-SB-011`                 | `TEST-SB-014`, `TEST-SB-024`                |
| `RULE-SB-015` | 同步批次有游标、幂等键、数据截止时间和部分失败语义                                                                                                                                 | `FLOW-SB-004`                | `TEST-SB-015`, `TEST-SB-028`                |
| `RULE-SB-016` | 指标区间统一，上一周期必须同长度；缺失值不得当 0                                                                                                                                   | `CAP-SB-005`                 | `TEST-SB-016`, `TEST-SB-029`                |
| `RULE-SB-017` | KPI 公式和平台口径可查看；成本不完整时毛利润明确“暂不估算”                                                                                                                         | `DATA-SB-005`                | `TEST-SB-017`, `TEST-SB-030`                |
| `RULE-SB-018` | 每条诊断/建议必须可追到数据区间、证据、来源、新鲜度和置信度                                                                                                                        | `DATA-SB-008`                | `TEST-SB-018`, `TEST-SB-031`                |
| `RULE-SB-019` | 跨 Tab 携带 product/diagnosis/plan ID，不复制大对象或敏感数据                                                                                                                      | `FLOW-SB-005`~`008`          | `TEST-SB-004`, `TEST-SB-032`                |
| `RULE-SB-020` | 导出/复制报告默认脱敏，并标明 dataAsOf 与口径                                                                                                                                      | `DATA-SB-006`                | `TEST-SB-033`, `TEST-SB-048`                |
| `RULE-SB-021` | 搜索、筛选、排序参数使用共享 schema，服务端再次验证                                                                                                                                | 列表页面                     | `TEST-SB-005`, `TEST-SB-034`                |
| `RULE-SB-022` | 切换商品前处理未保存草稿，不静默丢失                                                                                                                                               | `ACT-SB-023`                 | `TEST-SB-037`                               |
| `RULE-SB-023` | 所有修改基于 immutable baselineVersion，历史恢复必须生成新草稿                                                                                                                     | `DATA-SB-011`, `DATA-SB-012` | `TEST-SB-038`, `TEST-SB-043`                |
| `RULE-SB-024` | 同行发现只能由用户显式触发，不自动轮询；样本按城市、距离、价格和关键词在服务端过滤                                                                                                 | `FLOW-SB-007`                | `TEST-SB-039`, `TEST-SB-049`                |
| `RULE-SB-025` | 同行只用公开/授权数据，保留来源、采集时间、字段完整度和样本质量                                                                                                                    | `DATA-SB-009`                | `TEST-SB-040`, `TEST-SB-049`                |
| `RULE-SB-026` | 对标至少 2 个、最多 5 个可比样本；不足时不能生成稳定结论                                                                                                                           | `ACT-SB-030`, `ACT-SB-033`   | `TEST-SB-042`                               |
| `RULE-SB-027` | 不复制同行图片和原文；只输出结构分析和差距                                                                                                                                         | `CAP-SB-007`                 | `TEST-SB-044`, `TEST-SB-049`                |
| `RULE-SB-028` | 生成图只能使用本店有权素材，不得虚构食材、份量或权益                                                                                                                               | `FLOW-SB-009`                | `TEST-SB-045`, `TEST-SB-050`                |
| `RULE-SB-029` | Dreamina 每次提交前查当前 help；付费前显示参数/预计成本；成功需 submit_id + 有效状态                                                                                               | `API-SB-023`                 | `TEST-SB-046`, `TEST-SB-051`                |
| `RULE-SB-030` | 标题/简介/标签需事实校验、平台长度和风险词校验                                                                                                                                     | `FLOW-SB-008`                | `TEST-SB-047`, `TEST-SB-052`                |
| `RULE-SB-031` | 价格修改实时计算毛利；低于配置利润线时禁止提交                                                                                                                                     | `ACT-SB-042`, `ACT-SB-046`   | `TEST-SB-053`, `TEST-SB-060`                |
| `RULE-SB-032` | 原价/锚点/权益必须有可验证依据；价格、库存、有效期、上下架为高风险字段                                                                                                             | `DATA-SB-012`                | `TEST-SB-054`, `TEST-SB-061`                |
| `RULE-SB-033` | 草稿保存不写平台；所有写平台动作必须经过独立审批                                                                                                                                   | `FLOW-SB-008`                | `TEST-SB-055`, `TEST-SB-062`                |
| `RULE-SB-034` | 默认只读；写操作逐方案审批，确认前批准按钮禁用；高风险不得批量审批                                                                                                                 | `FLOW-SB-010`                | `TEST-SB-056`, `TEST-SB-063`                |
| `RULE-SB-035` | Cron 复用现有 jobs API；自然语言频率需显示实际时区和下次运行                                                                                                                       | `FLOW-SB-013`                | `TEST-SB-057`, `TEST-SB-064`                |
| `RULE-SB-036` | 定时任务只可同步、分析、生成草稿和提醒；登录失效时暂停，不得无审批写平台                                                                                                           | `FLOW-SB-013`                | `TEST-SB-058`, `TEST-SB-065`                |
| `RULE-SB-037` | 运行记录必须保存步骤、耗时、条数、失败摘要、产物、模型和费用                                                                                                                       | `DATA-SB-014`                | `TEST-SB-059`, `TEST-SB-066`                |
| `RULE-SB-038` | 效果评估区分相关与因果，保存基线期、实验期、变量、停止条件和利润保护线                                                                                                             | `DATA-SB-018`                | `TEST-SB-067`, `TEST-SB-068`                |
| `RULE-SB-039` | 审计 append-only，记录 actor/action/entity/result/trace，不记录敏感值                                                                                                              | `DATA-SB-019`                | `TEST-SB-069`, `TEST-SB-070`                |
| `RULE-SB-040` | 删除计划不删除历史；关闭有未保存内容的弹窗需要确认                                                                                                                                 | UI/计划                      | `TEST-SB-071`                               |
| `RULE-SB-041` | 执行前校验会话、权限、baselineVersion、利润线、一次性审批令牌和幂等键                                                                                                              | `FLOW-SB-011`                | `TEST-SB-072`, `TEST-SB-073`                |
| `RULE-SB-042` | 驳回必须有原因；请求修改保留版本和批注                                                                                                                                             | `FLOW-SB-010`                | `TEST-SB-074`                               |
| `RULE-SB-043` | 部分成功只重试失败字段，不重复已成功副作用                                                                                                                                         | `ACT-SB-064`                 | `TEST-SB-075`, `TEST-SB-076`                |
| `RULE-SB-044` | 回滚使用执行前快照并再次审批，不允许静默撤销                                                                                                                                       | `DATA-SB-022`                | `TEST-SB-077`, `TEST-SB-078`                |
| `RULE-SB-045` | 人工处理后必须重新读取线上状态验证，不接受仅手工勾选成功                                                                                                                           | `ACT-SB-066`                 | `TEST-SB-079`                               |
| `RULE-SB-046` | 遇到 CAPTCHA、扫码、短信验证、页面漂移或歧义目标必须失败关闭                                                                                                                       | Browser adapter              | `TEST-SB-080`, `TEST-SB-081`                |
| `RULE-SB-047` | 不新增 Core Model Tool；能力通过独立插件/服务和 service-gated 工具提供                                                                                                             | 架构                         | `TEST-SB-082`                               |
| `RULE-SB-048` | 行为配置进 `config.yaml`，只有凭证进 `.env`，不新增非凭证 `HERMES_*`                                                                                                               | 配置                         | `TEST-SB-083`                               |
| `RULE-SB-049` | feature-owned shared state 使用小型 nanostores，不建 monolithic hook                                                                                                               | Desktop UI                   | `TEST-SB-084`                               |
| `RULE-SB-050` | 视觉遵循 Hermes 设计系统、Codicons、键盘和 reduced-motion 规范                                                                                                                     | 全 UI                        | `TEST-SB-085`~`TEST-SB-088`                 |
| `RULE-SB-051` | 一次性授权必须由 Electron 主进程在平台点击前向后端原子核销；核销失败不得触发写入                                                                                                   | `API-SB-005`, `API-SB-034`   | `TEST-SB-090`                               |
| `RULE-SB-052` | 所有分页游标必须在隔离业务库中解析；不能依赖不存在或跨库的隐式读取                                                                                                                 | 列表 API                     | `TEST-SB-091`                               |
| `RULE-SB-053` | 重试只能复制未成功字段并重新审批；人工关单必须通过专用会话新快照匹配批准值                                                                                                         | `API-SB-035`, `API-SB-036`   | `TEST-SB-092`                               |
| `RULE-SB-054` | 实验必须有目标指标基线、变量、区间、周期、利润线和停止条件；无新实验期数据不得复盘                                                                                                 | `DATA-SB-012`, `DATA-SB-018` | `TEST-SB-093`                               |
| `RULE-SB-055` | 预约执行必须显式批准、不得晚于审批到期；Desktop 按租约领取一次，失败终止且不得自动重试                                                                                             | `API-SB-037`                 | `TEST-SB-094`                               |
| `RULE-SB-056` | 本店素材必须校验文件签名、MIME、大小和摘要去重；仅人工批准素材可进入生成任务                                                                                                       | `API-SB-021`, `FLOW-SB-009`  | `TEST-SB-095`, `TEST-SB-098`                |
| `RULE-SB-057` | 同行 Agent 只在用户点击后搜索公开 HTTPS；导入严格 allowlist schema，不接收凭证、DOM、图片或原文                                                                                    | `FLOW-SB-007`                | `TEST-SB-096`                               |
| `RULE-SB-058` | 巡店报告必须统一指标区间、标明 dataAsOf/覆盖率、最多 3 项优先动作且不宣称因果                                                                                                      | `API-SB-012`                 | `TEST-SB-097`                               |
| `RULE-SB-059` | 平台“近 7 日”按北京时间前 7 个完整自然日；区间切换只触发一次并等待卡片刷新；读取失败与未授权分开记录，缺失值不得写成 0                                                             | `API-SB-038`, `DATA-SB-005`  | `TEST-SB-016`, `TEST-SB-029`, `TEST-SB-099` |
| `RULE-SB-060` | 同行价格必须区分精确价/起售价/区间价/未知及整套/每人/每小时/单位未知；采集时间与来源发布日期分开保存；只有精确整套价进入套餐中位价                                                 | `DATA-SB-009`, `API-SB-018`  | `TEST-SB-040`, `TEST-SB-096`, `TEST-SB-100` |
| `RULE-SB-061` | 标题适配器可穿过当前固定商品编辑控件、类目提示和多步表单；若终点只有“提交审核”，默认在改变输入和点击前失败关闭，只有原生二次确认后才可进入异步审核                         | `API-SB-005`, `FLOW-SB-011`  | `TEST-SB-081`, `TEST-SB-101`, `TEST-SB-105` |
| `RULE-SB-062` | Dreamina 成功结果必须兼容真实 `result_json.images`，下载到任务专属目录并校验路径、签名和 8 MB 上限；Renderer/API 只能看到素材 ID、尺寸、MIME、大小和 data URL，不得看到本地路径    | `DATA-SB-025`, `API-SB-039`  | `TEST-SB-098`, `TEST-SB-102`                |
| `RULE-SB-063` | 商品版本内容在 API 边界统一为 camelCase；兼容历史 snake_case 快照，界面不得把缺失或非有限金额显示为 `NaN`                                                                          | `DATA-SB-007`, `PAGE-SB-007` | `TEST-SB-103`                               |
| `RULE-SB-064` | Agent/Cron 加载插件技能必须使用 `ai-store-brain:ai-store-brain-analysis` 完整命名空间；终端子进程必须优先调用启动自身的同一 Hermes 运行时，子命令不可用时失败关闭且不得绕读 SQLite | `CAP-SB-012`, `CAP-SB-013`   | `TEST-SB-104`                               |
| `RULE-SB-065` | 平台审核提交后执行保持 `running/pending_review`；只能由专用会话新快照串行验真，新值上线前禁止回滚；上线后才可创建恢复审批，第三个标题触发基线冲突                            | `DATA-SB-016`, `API-SB-040`, `API-SB-041` | `TEST-SB-105`~`TEST-SB-107` |
| `RULE-SB-066` | 正式巡店 profile 必须是 Cron-only：显式关闭全部消息平台且不得继承其凭据；Gateway 必须在零消息适配器下继续运行并产生 Ticker 心跳，不能与主 Gateway 抢占账号                  | `CAP-SB-013`, `FLOW-SB-013`              | `TEST-SB-108`               |
| `RULE-SB-067` | 一次性执行授权只能存在于后端与 Electron 主进程；shared/Renderer 不定义或接收授权类型，通用 Renderer API 代理必须先按 URL/服务端路由语义规范化路径，再拦截预约创建、授权签发、核销、验真、人工验真、审核验真和预约租约终态接口，并拒绝含授权的响应 | `API-SB-005`, `API-SB-034`, `API-SB-042` | `TEST-SB-110`, `TEST-SB-111` |
| `RULE-SB-068` | 人工处理与平台审核验真只能由 Electron 主进程通过专用会话读取新快照并回传 allowlist 商品内容；Renderer 只能传 execution/product ID，不得读取或上传验真快照 | `API-SB-040`, `API-SB-041`, `API-SB-043` | `TEST-SB-107`, `TEST-SB-112` |
| `RULE-SB-069` | 授权经营快照的读取、门店一致性校验、sync run 创建和入库必须在 Electron 主进程内串行完成；Renderer 只能传 range/expected store 并接收 sync run，不能读取、篡改或直接上传快照，通用 API 必须拦截同步创建与 ingest | `API-SB-008`, `API-SB-009`, `API-SB-038`, `API-SB-042`, `API-SB-044` | `TEST-SB-099`, `TEST-SB-113` |
| `RULE-SB-070` | profile 后台或经营 API 短暂不可用时，Renderer 不得把已验证会话降级为待登录/待选门店，也不得清空上次成功读取的经营数据；必须显示数据截止与非实时警告。若尚无成功数据，则显示可重试的真实错误态 | `PAGE-SB-001`, `PAGE-SB-003`, `API-SB-004` | `TEST-SB-114` |

---

## 9. 测试地图

状态口径：`LOCAL-VERIFIED` 表示已有可重复的本地自动化证据；`IMPLEMENTED` 表示生产路径已实现但缺少该编号的独立自动化测试；`PARTIAL` 表示只覆盖了该编号的一部分；`BLOCKED-EXTERNAL` 表示本地闭环已具备，但仍必须使用真实授权、真实平台或付费服务验收；`PLANNED-M*` 表示仍缺少对应实现或测试。

### 9.1 单元与契约测试

| ID            | 测试                          | 建议位置/命令                         | 覆盖                         | 目标阶段 | 状态             |
| ------------- | ----------------------------- | ------------------------------------- | ---------------------------- | -------- | ---------------- |
| `TEST-SB-001` | 路由 `/ai-store-brain` 映射   | `apps/desktop/src/app/routes.test.ts` | `RULE-SB-001`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-002` | Sidebar 入口与选中态          | Desktop UI test                       | `RULE-SB-001`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-003` | 五 Tab 状态与未登录锁定       | feature component test                | `RULE-SB-002`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-004` | 跨 Tab 只传 ID 上下文         | store/action unit test                | `RULE-SB-019`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-005` | API 查询 schema 拒绝非法筛选  | API contract test                     | `RULE-SB-021`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-006` | 专用 profile 分区稳定         | `browser-pane.test.tsx`               | `RULE-SB-006`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-007` | 浏览器协议/origin allowlist   | Electron hardening tests              | `RULE-SB-007`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-008` | 连接状态机三重验证            | session unit + real recovery E2E      | `RULE-SB-008`                | M0       | `VERIFIED`       |
| `TEST-SB-009` | Cookie parser 输出不含 value  | Electron unit test                    | `RULE-SB-009`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-010` | 错误和日志脱敏                | backend/Electron unit test            | `RULE-SB-010`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-011` | Cookie 域名过滤               | Electron unit test                    | `RULE-SB-011`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-012` | Cookie 格式/过期/重复校验     | Electron unit test                    | `RULE-SB-012`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-013` | 门店切换不混数据              | service repository test               | `RULE-SB-013`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-014` | 断开不影响其他 profile        | Electron session test                 | `RULE-SB-014`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-015` | 同步游标与幂等                | plugin service test                   | `RULE-SB-015`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-016` | 指标区间与缺失值              | analytics unit test                   | `RULE-SB-016`, `RULE-SB-059` | M1       | `VERIFIED`       |
| `TEST-SB-017` | GMV/毛利润/转化/退款公式      | analytics unit test                   | `RULE-SB-017`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-018` | 诊断必须带完整 Evidence       | domain contract test                  | `RULE-SB-018`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-019` | Agent context serializer 脱敏 | shared contract test                  | `RULE-SB-004`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-020` | Agent profile/工具集稳定      | profile contract test                 | `RULE-SB-005`                | M1       | `LOCAL-VERIFIED` |

### 9.2 组件与集成测试

| ID            | 测试                                   | 方式                           | 覆盖                         | 目标阶段 | 状态             |
| ------------- | -------------------------------------- | ------------------------------ | ---------------------------- | -------- | ---------------- |
| `TEST-SB-021` | 未登录页面不发业务请求                 | Vitest + mock client           | `RULE-SB-003`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-022` | 同 profile 跨会话复用专用分区          | BrowserPane integration        | `RULE-SB-006`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-023` | 正常登录/Cookie 登录验证失败分支       | Electron integration           | `RULE-SB-008`, `012`         | M0       | `VERIFIED`       |
| `TEST-SB-024` | 断开、清凭证、历史保留选择             | Electron + service integration | `RULE-SB-014`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-025` | 同步部分失败仍保留成功模块             | service/UI integration         | `RULE-SB-015`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-026` | 五 Tab、空态、错态、加载态             | component tests                | `RULE-SB-002`, `003`         | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-027` | 多门店切换隔离                         | repository/API integration     | `RULE-SB-013`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-028` | 重复同步不重复写入                     | API integration                | `RULE-SB-015`                | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-029` | 总览统一时间范围                       | component/API integration      | `RULE-SB-016`, `RULE-SB-059` | M1       | `VERIFIED`       |
| `TEST-SB-030` | 公式说明和不估算标记                   | component test                 | `RULE-SB-017`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-031` | 证据 Drawer 全链路                     | component/API integration      | `RULE-SB-018`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-032` | 诊断→同行→优化携带 ID                  | component integration          | `RULE-SB-019`                | M2       | `LOCAL-VERIFIED` |
| `TEST-SB-033` | 报告复制/导出含口径和 dataAsOf         | integration                    | `RULE-SB-020`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-034` | 商品/运行筛选服务端复核                | API test                       | `RULE-SB-021`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-035` | Renderer/API/Agent 无 Cookie/Token/DOM | leak scan + contract           | `RULE-SB-004`, `009`, `010`  | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-036` | 非法域名 Cookie 和非法协议拒绝         | Electron integration           | `RULE-SB-007`, `011`         | M0       | `LOCAL-VERIFIED` |
| `TEST-SB-037` | 未保存草稿切商品确认                   | component test                 | `RULE-SB-022`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-038` | 版本恢复创建新草稿                     | service/component              | `RULE-SB-023`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-039` | 同行显式触发与服务端筛选               | component/API                  | `RULE-SB-024`                | M2       | `LOCAL-VERIFIED` |
| `TEST-SB-040` | 同行来源/时间/质量必填                 | contract/component             | `RULE-SB-025`                | M2       | `LOCAL-VERIFIED` |
| `TEST-SB-041` | 长会话不动态改变 Agent tool schema     | Agent integration              | `RULE-SB-005`                | M1       | `LOCAL-VERIFIED` |
| `TEST-SB-042` | 同行少于 2/多于 5 时阻止生成           | component/API                  | `RULE-SB-026`                | M2       | `LOCAL-VERIFIED` |
| `TEST-SB-043` | baselineVersion 冲突返回 409           | API integration                | `RULE-SB-023`                | M4       | `LOCAL-VERIFIED` |
| `TEST-SB-044` | 对标输出无同行原文/素材引用            | analyzer contract              | `RULE-SB-027`                | M2       | `LOCAL-VERIFIED` |
| `TEST-SB-045` | 非本店素材和不实生成提示被拒绝         | asset policy test              | `RULE-SB-028`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-046` | Dreamina help catalog 与提交成功判定   | CLI adapter test               | `RULE-SB-029`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-047` | 文案长度/事实/风险词校验               | domain/component               | `RULE-SB-030`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-048` | 导出和审计敏感词泄漏扫描               | security test                  | `RULE-SB-010`, `020`         | M4       | `LOCAL-VERIFIED` |
| `TEST-SB-049` | 同行显式触发、公开来源和版权边界       | security/compliance            | `RULE-SB-024`, `025`, `027`  | M2       | `VERIFIED`       |
| `TEST-SB-050` | 生成图人工真实性审核门禁               | component/E2E                  | `RULE-SB-028`                | M3       | `VERIFIED`       |
| `TEST-SB-051` | 无 submit_id 或 fail 状态不标成功      | CLI adapter test               | `RULE-SB-029`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-052` | 草稿事实与平台限制全量检查             | API integration                | `RULE-SB-030`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-053` | 利润线阻止提交                         | domain/component               | `RULE-SB-031`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-054` | 无依据价格锚点和高风险字段升级         | domain test                    | `RULE-SB-032`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-055` | 保存草稿不触发平台动作                 | integration                    | `RULE-SB-033`                | M3       | `LOCAL-VERIFIED` |
| `TEST-SB-056` | 审批确认前禁用，高风险不能批量         | component/API                  | `RULE-SB-034`                | M4       | `LOCAL-VERIFIED` |
| `TEST-SB-057` | 计划时区、下次运行和 Cron 映射         | API/Cron contract              | `RULE-SB-035`                | M5       | `LOCAL-VERIFIED` |
| `TEST-SB-058` | Cron 不能配置无审批写平台              | API policy test                | `RULE-SB-036`                | M5       | `LOCAL-VERIFIED` |
| `TEST-SB-059` | 运行记录字段完整                       | contract test                  | `RULE-SB-037`                | M5       | `LOCAL-VERIFIED` |

### 9.3 E2E、安全与视觉验收

| ID            | 测试                                                                                                                                            | 真实路径                                              | 覆盖                                                       | 目标阶段 | 状态               |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- | ---------------------------------------------------------- | -------- | ------------------ |
| `TEST-SB-060` | 价格低于利润线 E2E                                                                                                                              | 正式数据库 + 授权测试商品价格草稿（零平台写入）       | `RULE-SB-031`                                              | M3       | `VERIFIED`         |
| `TEST-SB-061` | 高风险字段逐项审批                                                                                                                              | 正式数据库 + 授权测试商品单字段价格方案（零平台写入） | `RULE-SB-032`                                              | M4       | `VERIFIED`         |
| `TEST-SB-062` | 无审批令牌平台适配器拒绝                                                                                                                        | 临时 profile                                          | `RULE-SB-033`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-063` | 批准/预约/驳回/请求修改闭环                                                                                                                     | Desktop E2E                                           | `RULE-SB-034`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-064` | Cron 到期运行一次且不重复                                                                                                                       | 临时 `HERMES_HOME` + formal profile natural run        | `RULE-SB-035`                                              | M5       | `VERIFIED`         |
| `TEST-SB-065` | 登录失效暂停 Cron 和执行                                                                                                                        | 临时 profile + 失效注入                               | `RULE-SB-036`                                              | M5       | `LOCAL-VERIFIED`   |
| `TEST-SB-066` | 失败运行仍有完整记录和 trace                                                                                                                    | Desktop/service E2E                                   | `RULE-SB-037`                                              | M5       | `LOCAL-VERIFIED`   |
| `TEST-SB-067` | 实验单变量和组合实验标识                                                                                                                        | analytics E2E                                         | `RULE-SB-038`                                              | M5       | `LOCAL-VERIFIED`   |
| `TEST-SB-068` | 未达停止条件不宣称因果提升                                                                                                                      | analytics policy test                                 | `RULE-SB-038`                                              | M5       | `LOCAL-VERIFIED`   |
| `TEST-SB-069` | 审计 append-only                                                                                                                                | DB integration                                        | `RULE-SB-039`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-070` | 审计无敏感值且 actor/trace 完整                                                                                                                 | security E2E                                          | `RULE-SB-039`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-071` | 删除计划保历史/脏表单确认                                                                                                                       | Desktop E2E                                           | `RULE-SB-040`                                              | M5       | `LOCAL-VERIFIED`   |
| `TEST-SB-072` | 执行前六项安全检查                                                                                                                              | execution integration                                 | `RULE-SB-041`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-073` | 幂等键/令牌重放/基线冲突                                                                                                                        | security integration                                  | `RULE-SB-041`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-074` | 驳回原因和修改批注保留                                                                                                                          | Desktop/API E2E                                       | `RULE-SB-042`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-075` | 部分成功只重试失败字段                                                                                                                          | adapter integration                                   | `RULE-SB-043`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-076` | 已成功副作用不重复                                                                                                                              | adapter idempotency E2E                               | `RULE-SB-043`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-077` | 执行前回滚快照完整                                                                                                                              | service integration                                   | `RULE-SB-044`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-078` | 回滚再次审批并验证线上状态                                                                                                                      | 测试商品 E2E                                          | `RULE-SB-044`                                              | M4       | `BLOCKED-EXTERNAL` |
| `TEST-SB-079` | 人工处理后重新读取才关闭                                                                                                                        | 测试商品 E2E                                          | `RULE-SB-045`                                              | M4       | `BLOCKED-EXTERNAL` |
| `TEST-SB-080` | CAPTCHA/扫码/短信验证立即停机                                                                                                                   | Browser adapter E2E                                   | `RULE-SB-046`                                              | M0/M4    | `BLOCKED-EXTERNAL` |
| `TEST-SB-081` | 页面漂移、零匹配、多匹配拒绝动作                                                                                                                | Browser adapter test                                  | `RULE-SB-046`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-082` | 无新增 Core Tool/核心特判                                                                                                                       | code audit grep                                       | `RULE-SB-047`                                              | 每阶段   | `LOCAL-VERIFIED`   |
| `TEST-SB-083` | 配置无新增非凭证 env var                                                                                                                        | code/config audit                                     | `RULE-SB-048`                                              | 每阶段   | `LOCAL-VERIFIED`   |
| `TEST-SB-084` | feature state 无 monolithic hook                                                                                                                | code review + typecheck                               | `RULE-SB-049`                                              | 每阶段   | `LOCAL-VERIFIED`   |
| `TEST-SB-085` | Desktop typecheck/build + 目标 lint                                                                                                             | Desktop typecheck/build + AI 店脑目标 ESLint          | `RULE-SB-050`                                              | 每阶段   | `LOCAL-VERIFIED`   |
| `TEST-SB-086` | 1487/1280/1024 无横向溢出                                                                                                                       | in-app Browser production-component visual QA         | `RULE-SB-050`                                              | 每阶段   | `LOCAL-VERIFIED`   |
| `TEST-SB-087` | 键盘焦点、Escape、ARIA、reduced motion                                                                                                          | a11y/manual + component                               | `RULE-SB-050`                                              | 每阶段   | `LOCAL-VERIFIED`   |
| `TEST-SB-088` | 同状态参考图对照且 P0/P1/P2 清零                                                                                                                | Product Design QA                                     | `RULE-SB-050`                                              | 每阶段   | `LOCAL-VERIFIED`   |
| `TEST-SB-089` | 逻辑地图关系与实施计划引用审计                                                                                                                  | `node scripts/check-ai-store-brain-logic-map.mjs`     | 地图治理                                                   | 每阶段   | `VERIFIED`         |
| `TEST-SB-090` | 主进程写前核销、写后验真；无授权不点击                                                                                                          | Electron + API integration                            | `RULE-SB-051`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-091` | 审批/运行/实验/审计游标分页                                                                                                                     | API integration                                       | `RULE-SB-052`                                              | M4/M5    | `LOCAL-VERIFIED`   |
| `TEST-SB-092` | 失败字段新审批、幂等重试、人工重读关单                                                                                                          | service/API integration                               | `RULE-SB-053`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-093` | 方案策略、指标基线、新实验期门禁                                                                                                                | service/API/component                                 | `RULE-SB-054`                                              | M3/M5    | `LOCAL-VERIFIED`   |
| `TEST-SB-094` | 预约审批、单次租约、到点验真与失败终止                                                                                                          | service/API/Electron/component                        | `RULE-SB-055`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-095` | 本店素材签名、大小、去重和人工审核门禁                                                                                                          | service/API/component                                 | `RULE-SB-056`                                              | M3       | `LOCAL-VERIFIED`   |
| `TEST-SB-096` | 用户触发同行 Agent、公开来源严格导入                                                                                                            | CLI schema + component                                | `RULE-SB-057`                                              | M2       | `LOCAL-VERIFIED`   |
| `TEST-SB-097` | 巡店报告聚合、复制/导出和非因果口径                                                                                                             | service/API/component                                 | `RULE-SB-020`, `RULE-SB-058`                               | M1/M5    | `LOCAL-VERIFIED`   |
| `TEST-SB-098` | Dreamina image2image 只使用已批准本店素材并 help-first                                                                                          | adapter/service integration                           | `RULE-SB-029`, `RULE-SB-056`                               | M3       | `LOCAL-VERIFIED`   |
| `TEST-SB-099` | 最新 Cookie 在全新 Electron userData 中读取近 7 日门店指标，写入独立 SQLite，并由 overview 返回同一证据值                                       | 真实隔离 Electron + service E2E                       | `RULE-SB-004`, `RULE-SB-009`, `RULE-SB-010`, `RULE-SB-059` | M0/M1    | `VERIFIED`         |
| `TEST-SB-100` | 真实成都商品从已登录 Chrome 可见页核对后，将 3 个公开同行样本严格导入隔离数据库；起售价、每人区间价和来源发布日期原样保留且不进入精确套餐中位价 | 真实公开网页 + isolated CLI/service E2E               | `RULE-SB-024`~`RULE-SB-027`, `RULE-SB-057`, `RULE-SB-060`  | M2       | `VERIFIED`         |
| `TEST-SB-101` | 真实商品编辑页使用当前固定编辑控件并穿过类目提示/多步表单；发现仅有“提交审核”时不改输入、不点击提交，退出后重读线上标题保持原值                 | 已登录 Chrome + Electron adapter test                 | `RULE-SB-041`, `RULE-SB-046`, `RULE-SB-061`                | M4       | `VERIFIED`         |
| `TEST-SB-102` | 真实 Dreamina `result_json.images` 可回读 2048×2048 产物；服务端只接受任务目录内的有效图片并记录积分前后值，页面可预览/下载且响应不泄露路径     | CLI smoke + adapter/service/API/component             | `RULE-SB-029`, `RULE-SB-062`                               | M3       | `VERIFIED`         |
| `TEST-SB-103` | 历史 snake_case 商品版本由服务端规范化为 camelCase；桌面遇到非有限价格显示“金额暂不可用”，真实 Electron 版本历史不出现 `NaN`                    | service/API/component + real Electron IPC             | `RULE-SB-023`, `RULE-SB-063`                               | M1       | `VERIFIED`         |
| `TEST-SB-104` | Desktop Agent 与 Cron 使用完整插件技能名；终端 PATH 优先当前 Hermes 而非旧全局 shim；正式专用 profile Agent 只读返回 evidence ID 并拒绝凭证/DOM | unit/integration + formal profile Agent/Cron          | `RULE-SB-005`, `RULE-SB-035`, `RULE-SB-064`                | M1/M5    | `VERIFIED`         |
| `TEST-SB-105` | 只有原生二次确认返回 true 后标题适配器才填写并点击“提交审核”；未确认继续返回 `PLATFORM_REVIEW_REQUIRED`                                         | Electron adapter unit                                 | `RULE-SB-061`, `RULE-SB-065`                               | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-106` | 异步审核写入 `running/pending_review`，重复验真被拒绝；基线继续等待、第三值冲突、批准值上线后成功且才允许创建回滚审批                              | service/API integration                               | `RULE-SB-044`, `RULE-SB-065`                               | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-107` | 审核中执行只展示“检查平台审核结果”且不展示回滚；专用会话新快照验真成功后才展示“创建回滚审批”                                                       | Electron bridge + Desktop component                   | `RULE-SB-045`, `RULE-SB-065`                               | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-108` | 正式 `ai-store-brain` profile 不包含消息平台凭据，Gateway 日志确认零消息平台下仅运行 Cron；launchd 当前 running、PID/run 次数跨心跳窗口稳定且 Ticker 健康 | formal profile config + LaunchAgent/Cron runtime      | `RULE-SB-035`, `RULE-SB-064`, `RULE-SB-066`                | M5       | `VERIFIED`         |
| `TEST-SB-109` | 真实成功执行后才建立实验基线；出现晚于基线的新经营数据后按周期、利润线和停止条件复盘，不把相关变化宣称为因果提升                                      | authorized product execution + later metric E2E       | `RULE-SB-038`, `RULE-SB-054`                               | M5       | `BLOCKED-EXTERNAL` |
| `TEST-SB-110` | Renderer 只以 plan ID 请求执行；Electron 主进程自行创建执行、取得并核销一次性授权、完成平台重读，最终只返回不含授权的 `PlanExecution`                         | Electron adapter unit + Desktop component             | `RULE-SB-051`, `RULE-SB-067`                               | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-111` | Renderer 通用 API 不能直接创建预约、签发/核销/回传执行授权，也不能直接调用验真/人工验真/审核验真与预约 claim/complete；`../`、编码点段/分隔符、重复斜杠、反斜杠、尾斜杠、方法空白和查询串不能绕过，含 token 的响应同样失败关闭 | Electron security unit                                | `RULE-SB-067`                                              | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-112` | 人工处理时 Renderer 只发送 execution/product ID；Electron 通过专用会话读取当前 allowlist 商品内容后调用人工验真，不接受页面上传的快照                       | Electron adapter unit + Desktop component             | `RULE-SB-045`, `RULE-SB-068`                               | M4       | `LOCAL-VERIFIED`   |
| `TEST-SB-113` | 页面同步和立即巡店只提交 range/expected store；Electron 主进程读取 allowlist 快照、校验门店、创建并完成同步后只返回 sync run；门店不符失败关闭，Renderer 通用 API 不能创建或 ingest 同步 | Electron adapter unit + Desktop component             | `RULE-SB-013`, `RULE-SB-069`                               | M0/M5    | `LOCAL-VERIFIED`   |
| `TEST-SB-114` | 首次经营连接读取失败时显示真实数据错误而非待选门店；成功读取后发生短暂超时仍保留商品与门店，禁用门店切换并显示数据截止/非实时警告；巡店计划已保存但未绑定 Cron 时不得误报“尚未创建” | Desktop component + real Electron UX audit | `RULE-SB-050`, `RULE-SB-070` | M0/M5 | `LOCAL-VERIFIED` |

### 9.4 当前可重复证据（2026-07-20—21）

| 证据              | 命令/入口                                                                                                                                                                      | 结果                                                                                                                                                                                                                                                                                                                                                                                                                                                                | 关联范围                                                                                                                                                      |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `EVIDENCE-SB-001` | `.venv/bin/python -m pytest plugins/ai_store_brain/tests -q`                                                                                                                   | 35 passed                                                                                                                                                                                                                                                                                                                                                                                                                                                           | M0~M5 插件、API、DB、审批、Cron、实验、审计、命名空间技能装载及插件零 model-tool 稳定性                                                                       |
| `EVIDENCE-SB-002` | `npm run test:ui --workspace apps/desktop -- src/app/ai-store-brain src/app/routes.test.ts src/components/chat/intro.test.tsx src/app/chat/sidebar/ai-store-brain-nav.test.ts` | 12 files / 43 tests passed                                                                                                                                                                                                                                                                                                                                                                                                                                          | 五 Tab、加载/空白/错误恢复、跨 Tab 上下文、Agent 完整技能名、同步、同行筛选、优化、审批、巡店、路由与桌面入口/选中态                                          |
| `EVIDENCE-SB-003` | `node --test electron/ai-store-brain-session.test.cjs`（`apps/desktop`）                                                                                                       | 23 passed                                                                                                                                                                                                                                                                                                                                                                                                                                                           | Cookie、专用分区全量清理、账号/门店/授权商品三重验证、系统错误拒绝、恢复重连、商品/门店指标结构化读取、区间门禁、写前授权、当前多步编辑页与审核门禁、预约执行 |
| `EVIDENCE-SB-004` | `npm exec vitest -- run apps/shared/src/ai-store-brain/contracts.test.ts`                                                                                                      | 6 passed                                                                                                                                                                                                                                                                                                                                                                                                                                                            | 连接、北京时间自然日、同步、方案、审批令牌、错误契约                                                                                                          |
| `EVIDENCE-SB-005` | `npm run test:ui -- src/app/routes.test.ts src/app/chat/right-rail/browser-pane.test.tsx src/app/right-sidebar/index.test.tsx`（`apps/desktop`）                               | 3 files / 44 tests passed                                                                                                                                                                                                                                                                                                                                                                                                                                           | 路由、专用浏览器分区、侧栏回归                                                                                                                                |
| `EVIDENCE-SB-006` | `ruff check plugins/ai_store_brain`、AI 店脑目标 ESLint、shared typecheck、`npm exec vite -- build`                                                                            | passed                                                                                                                                                                                                                                                                                                                                                                                                                                                              | 代码质量、类型、生产构建                                                                                                                                      |
| `EVIDENCE-SB-007` | `node scripts/check-ai-store-brain-logic-map.mjs`                                                                                                                              | PASS：14 CAP / 15 PAGE / 93 BTN / 73 ACT / 14 FLOW / 25 DATA / 44 API / 70 RULE / 114 TEST                                                                                                                                                                                                                                                                                                                                                                          | 地图关系与编号治理                                                                                                                                            |
| `EVIDENCE-SB-008` | 隔离 Electron Cookie 导入与失效恢复 E2E：临时 `HERMES_HOME` + 临时 Electron `userData` + `/Users/ruoyu/Downloads/cookies (2).txt`                                              | 首次安全导入 161 条/3 个域，三重验证连接“鑫沅轩茶府”，读取 2 条商品和 1 组经营指标；随后仅清专用分区全部站点存储，验证进入 `expired`，同文件恢复为 `connected` 并再次读到 2 条商品。快照敏感扫描通过，未输出 Cookie 名称/值，临时目录已移入废纸篓                                                                                                                                                                                                                   | `CAP-SB-002`, `CAP-SB-003`, `RULE-SB-006`, `RULE-SB-008`~`RULE-SB-014`, `TEST-SB-008`, `TEST-SB-014`, `TEST-SB-023`, `TEST-SB-024`                            |
| `EVIDENCE-SB-009` | 已登录 Chrome + CDP 只读观测                                                                                                                                                   | 捕获 `life.douyin.com/napi/v1/web/home/biz/view`，DOM 可读今日经营、周经营解读、经营分和本地推聚合数据；未读取 Cookie/LocalStorage、未执行平台写入                                                                                                                                                                                                                                                                                                                  | M1 真实指标接口发现与字段校准                                                                                                                                 |
| `EVIDENCE-SB-010` | 全新临时 Electron userData + 最新 Cookie → 编译期近 7 日读取 → `ReadSnapshot` 严格校验 → 独立 SQLite migration 10 → `GET /overview` 同口径复核                                 | `businessMetricsCapability=true`、`storeMetricsCount=1`、2 个商品、同步 `succeeded`、1 条门店指标证据；GMV/订单/核销/退款与登录后台校准值一致；无 Cookie/DOM/LocalStorage 输出                                                                                                                                                                                                                                                                                      | `CAP-SB-004`, `CAP-SB-005`, `API-SB-038`, `TEST-SB-099`                                                                                                       |
| `EVIDENCE-SB-011` | 已登录 Chrome 只读核对真实 88 元双人功夫茶商品 → web_search 公开来源 → 隔离 `HERMES_HOME` 启用插件 → `peer-import` → `peer-samples` 复核                                       | 3 个成都公开样本成功导入；19/55 元起与 48–68 元/人均保持非精确口径，2024 来源日期与 2026 采集时间分离；未生成自动结论、未读取凭证、未写平台，临时 JSON 已删除                                                                                                                                                                                                                                                                                                       | `CAP-SB-007`, `RULE-SB-057`, `RULE-SB-060`, `TEST-SB-100`                                                                                                     |
| `EVIDENCE-SB-012` | 同一隔离 `HERMES_HOME` 执行 `ai-store-brain patrol`，再用真实 `HermesCronAdapter` 保存/列出/删除每日 09:00 巡店任务                                                            | 本地脱敏商品生成 3 条诊断，巡店 `succeeded`；真实 Cron job 显示 active、技能为 `ai-store-brain:ai-store-brain-analysis`、下次运行时间正确；删除后 `No scheduled jobs`，未访问浏览器凭证、未写平台                                                                                                                                                                                                                                                                   | `CAP-SB-013`, `RULE-SB-035`~`RULE-SB-037`, `RULE-SB-064`, `TEST-SB-057`~`TEST-SB-059`, `TEST-SB-064`~`TEST-SB-066`, `TEST-SB-104`                             |
| `EVIDENCE-SB-013` | `dreamina text2image` help-first → 用户确认积分 → 5.0 / 1:1 / 2K / 1 张 → `query_result --download_dir`                                                                        | `submit_id=1651b5fe-16e1-4eac-81dc-67cb3a03623d`，状态 `success`，原图 2048×2048；人工目检为双人功夫茶、小份果盘、无文字/价格/水印；余额采样前后均为 13122                                                                                                                                                                                                                                                                                                          | `CAP-SB-009`, `RULE-SB-028`, `RULE-SB-029`, `TEST-SB-050`, `TEST-SB-051`                                                                                      |
| `EVIDENCE-SB-014` | 正式 `~/.hermes` 启用插件 → 写入 Chrome 可见页脱敏门店/商品快照 → 创建 `0 9 * * *` → 修复陈旧 Gateway service → `cron run` + `cron tick`                                       | 当时 default-profile job `80de39445861` active，手动同任务运行 `succeeded`，数据库产生 1 次成功巡店、8 条诊断与 append-only audit，Gateway ticker 恢复健康；该历史任务现已按 `EVIDENCE-SB-022` 暂停并迁移到专用 profile；未读取浏览器凭证、未写平台                                                                                                                                                                                                                 | `CAP-SB-013`, `RULE-SB-035`~`RULE-SB-037`, `TEST-SB-057`~`TEST-SB-059`, `TEST-SB-064`, `TEST-SB-066`                                                          |
| `EVIDENCE-SB-015` | 已登录 Chrome 打开真实商品 `1867699113604123` 编辑页                                                                                                                           | 唯一编辑控件现为 `#1867699113604123_edit`，需经过“确认已知悉”与“下一步”；最终只有“提交审核/保存草稿”，没有可即时验证的直接保存。未填写、未提交，选择“不保存”退出后重读仍为原名；适配器新增 `PLATFORM_REVIEW_REQUIRED` 失败关闭与回归测试                                                                                                                                                                                                                            | `CAP-SB-011`, `RULE-SB-041`, `RULE-SB-046`, `RULE-SB-061`, `TEST-SB-101`                                                                                      |
| `EVIDENCE-SB-016` | 生产 `DreaminaCliAdapter` 对既有 submit_id 只读回查（未再次提交）+ service/API/component 自动测试                                                                              | 真实返回 `result_json.images` 被识别为 1 张 2048×2048 且下载成功，余额仍为 13122；任务专属目录落盘、路径/签名/大小校验、积分前后记录、data URL 预览/下载和无本地路径泄漏测试通过                                                                                                                                                                                                                                                                                    | `CAP-SB-009`, `DATA-SB-025`, `API-SB-039`, `RULE-SB-062`, `TEST-SB-102`                                                                                       |
| `EVIDENCE-SB-017` | 正式数据库只执行 migration 14 后，以 `sqlite3` 复核 `schema_migrations`、`patrol_runs` 列和当时正式 Cron                                                                       | migration 14 于 `2026-07-20T12:33:47.859Z` 成功；新增 trace/steps/duration/model/cost/error 字段，旧成功运行完整保留；当时 job `80de39445861` active，随后按 `EVIDENCE-SB-022` 迁移；未运行巡店、未写平台                                                                                                                                                                                                                                                           | `DATA-SB-014`, `RULE-SB-037`, `TEST-SB-059`, `TEST-SB-066`                                                                                                    |
| `EVIDENCE-SB-018` | Product Design audit + in-app Browser 对生产组件只读验收壳执行 1487/1280/1024 截图、DOM 宽度与键盘切换检查                                                                     | 三档 `scrollWidth === clientWidth`；五 Tab 可达，方向键从诊断进入同行；P0/P1/P2 为 0。生产组件截图与报告已保存；真实 Electron IPC 复核见 `EVIDENCE-SB-020`                                                                                                                                                                                                                                                                                                          | `CAP-SB-001`, `RULE-SB-002`, `RULE-SB-050`, `TEST-SB-086`~`TEST-SB-088`                                                                                       |
| `EVIDENCE-SB-019` | Desktop 组件/Sidebar 测试 + 重复 profile/plugin 注册契约 + 当时正式 Cron/SQLite 只读复核                                                                                       | 加载、空态、错误重试和 Sidebar 选中态可重复；两次 Agent 入口保持同一 profile、逐字相同 SOUL、同一 edge plugin，插件 manifest 与注册上下文均为零 model tools；当时 default-profile job active，后续迁移见 `EVIDENCE-SB-022`；migration 14 和测试商品原名保留，未触发巡店、未写平台                                                                                                                                                                                   | `TEST-SB-002`, `TEST-SB-026`, `TEST-SB-037`, `TEST-SB-041`, `TEST-SB-059`, `TEST-SB-066`                                                                      |
| `EVIDENCE-SB-020` | 隔离 Hermes Desktop 真实 Electron IPC 主窗口复核 + service/component 回归                                                                                                      | 三件真实商品、经营总览、诊断与巡店页可达；发现旧同步版本 snake_case 导致 `¥NaN` 后完成接口兼容和界面兜底，重启真实后端后版本历史显示 `¥18.80`。截图 04—08 已保存，未触发同步、巡店或平台写入                                                                                                                                                                                                                                                                        | `CAP-SB-001`, `CAP-SB-006`, `RULE-SB-050`, `RULE-SB-063`, `TEST-SB-088`, `TEST-SB-103`                                                                        |
| `EVIDENCE-SB-021` | 正式 AI 店脑数据库 + 授权测试商品 `1867699113604123` 执行低毛利草稿与单字段高风险审批安全验收                                                                                  | 7000 分价格在成本 6000 分、最低毛利率 30% 下命中 `MARGIN_FLOOR` 并停在 `needs_revision`；10000 分 price-only 方案未勾选确认时返回 `APPROVAL_REQUIRED` 且审批仍为 `pending`，随后“请求修改”成功写入 append-only audit。两个方案执行数均为 0，商品保持原名、8800 分和原基线指纹；未触发平台写入                                                                                                                                                                       | `CAP-SB-008`, `CAP-SB-010`, `RULE-SB-031`, `RULE-SB-032`, `TEST-SB-060`, `TEST-SB-061`                                                                        |
| `EVIDENCE-SB-022` | 创建正式 `ai-store-brain` profile/SOUL/员工元数据 → SQLite 在线备份迁移业务历史 → namespaced skill Cron 迁移 → 专用 Agent 真实只读对话                                         | 专用库 `quick_check=ok`，账号/门店/2 商品/方案/审批/巡店/审计计数与旧库一致；新 job `2f707cbb61be` active、技能 `ai-store-brain:ai-store-brain-analysis`、下一次 `2026-07-21T09:00:00+08:00`，旧 job `80de39445861` paused。修复终端 PATH 优先当前 Hermes 后，正式 Agent session `20260720_222857_1ed588` exit 0，只读返回数据区间、完整度、`evidence_e18768517b0212742cec15c8` 和 3 项建议，明确拒绝 Cookie/Token/LocalStorage/DOM；商品未变、执行数 0、未运行巡店 | `CAP-SB-012`, `CAP-SB-013`, `RULE-SB-005`, `RULE-SB-035`, `RULE-SB-064`, `TEST-SB-020`, `TEST-SB-041`, `TEST-SB-104`                                          |
| `EVIDENCE-SB-023` | 正式专用数据库实验/审计安全复核                                                                                                                                                | 未执行方案启动实验返回 `INVALID_STATE_TRANSITION` 409，实验数与执行数均为 0；14 条审计的 UPDATE/DELETE 都被 append-only trigger 拒绝，计数与原摘要不变，脱敏扫描未发现 Cookie/Authorization/Bearer/LocalStorage/SessionStorage                                                                                                                                                                                                                                      | `CAP-SB-014`, `RULE-SB-038`, `RULE-SB-039`, `TEST-SB-067`~`TEST-SB-070`                                                                                       |
| `EVIDENCE-SB-024` | 平台异步审核串行状态机的 service/API、Electron adapter/bridge 与 Desktop 组件回归                                                                                               | 后端 6 项、Electron 25 项、审批页 4 项通过；二次确认前不填不点，确认后只进入 `pending_review`；基线时继续等待，批准值上线后才成功并开放恢复审批，第三值冲突；本证据未提交真实平台审核                                                                                                                                                                                                                       | `CAP-SB-011`, `API-SB-040`, `API-SB-041`, `RULE-SB-061`, `RULE-SB-065`, `TEST-SB-105`~`TEST-SB-107`                                                          |
| `EVIDENCE-SB-025` | 正式 `ai-store-brain` profile Gateway/LaunchAgent、消息隔离与 Cron 状态复核                                                                                                    | 首次复核发现 job active 但 Gateway stopped；安装 LaunchAgent 后又发现专用 profile 继承 Telegram/微信/飞书凭据并与主 Gateway 冲突。已将专用 profile 收敛为 Cron-only，仅保留模型凭据并显式关闭三类消息平台；日志确认 `No messaging platforms enabled` 且 `Gateway will continue running for cron job execution`，launchd 当前 running、PID/run 次数跨心跳窗口稳定、Ticker 健康。任务仍为 `2f707cbb61be`，下次 `2026-07-21T09:00:00+08:00`；未提前运行巡店 | `CAP-SB-013`, `RULE-SB-035`, `RULE-SB-064`, `RULE-SB-066`, `TEST-SB-057`, `TEST-SB-064`, `TEST-SB-104`, `TEST-SB-108` |
| `EVIDENCE-SB-026` | 当前 HEAD 完成度审计后重跑插件、Desktop、Electron、shared 与静态检查                                                                                                           | 插件 36 passed、Desktop 12 files / 43 tests passed、Electron 25 passed、shared 契约 6 passed；Desktop/shared typecheck、Ruff 与逻辑地图检查通过。首次四组并行时两个 Desktop 用例超过默认 5 秒，单文件串行和完整 Desktop 组串行重跑均通过，确认是资源竞争而非交互卡死；地图状态同步收敛为 109 项测试与三项真实恢复门槛 | `CAP-SB-001`~`CAP-SB-014`, `TEST-SB-001`~`TEST-SB-109` |
| `EVIDENCE-SB-027` | 专用 profile `.env` 凭据边界审计、主动重启与稳定性观察                                                                                                                        | 移除不属于凭证的 `WIKI_PATH` 后，专用 `.env` 只剩模型凭据键；主动 `kickstart -k` 会按 Hermes 设计令旧进程以 1 退出并由 launchd 拉起，不能把该历史退出码当作当前故障。新 PID 与 run 次数跨心跳窗口保持稳定，Cron status 继续报告自动触发，零消息平台日志保持不变 | `RULE-SB-048`, `RULE-SB-066`, `TEST-SB-083`, `TEST-SB-108` |
| `EVIDENCE-SB-028` | 执行授权 Renderer 隔离审计 + Electron/Desktop/shared/plugin 回归                                                                                                              | shared 与 Renderer 已移除执行授权/验真输入类型及对应 HTTP 方法；页面执行只传 plan ID，人工处理只传 execution/product ID。Electron 主进程独占预约创建、授权签发/核销、专用会话新快照与验真，并在通用 Renderer API 代理上按真实路由语义规范化后双向拦截敏感路径/响应；点段、编码分隔符、重复/尾斜杠、反斜杠、方法空白和查询串绕过测试通过。Electron 28、Desktop 11 files / 43 tests、shared 6、plugin 36 均通过；Desktop/shared typecheck、目标 ESLint、Ruff、Node syntax 与 production build 通过 | `CAP-SB-011`, `API-SB-005`, `API-SB-042`, `API-SB-043`, `RULE-SB-067`, `RULE-SB-068`, `TEST-SB-110`~`TEST-SB-112` |
| `EVIDENCE-SB-029` | Renderer 快照完整性边界审计 + Electron/Desktop/shared 回归                                                                                                                    | 页面和 shared client 不再暴露 `readSnapshot`、`startSync` 或 `ingestReadSnapshot`；“首次同步/立即巡店”只传 range/expected store。Electron 主进程串行读取专用会话 allowlist 快照、校验门店、创建并 ingest，同步结果不含商品快照；通用 Renderer API 同时阻断 `/sync-runs` 创建和 `/ingest`。门店冲突与快照不进入页面测试通过 | `CAP-SB-004`, `API-SB-042`, `API-SB-044`, `RULE-SB-069`, `TEST-SB-113` |
| `EVIDENCE-SB-030` | 当前 Hermes Electron 主窗口五 Tab UX 复核 + 后台繁忙故障注入与组件回归                                                                                                         | 真机复核发现 Agent 长任务造成 profile event loop 短暂繁忙时，旧页面会把经营连接当作 disconnected 并抹去已读取门店/商品。修复后连接读取错误不再伪造断开状态：无缓存显示真实可重试错误，有缓存保留上次数据并标注截止时间/非实时；门店切换在错误期间禁用。巡店本地计划未绑定 Cron 时改为准确状态文案；AI 店脑目录 9 文件/42 项、路由/Sidebar/BrowserPane 3 文件/43 项、Electron 28 项、typecheck、目标 ESLint、生产 build 与逻辑地图检查通过 | `CAP-SB-001`, `CAP-SB-004`, `RULE-SB-050`, `RULE-SB-070`, `TEST-SB-114` |
| `EVIDENCE-SB-031` | 正式 `ai-store-brain` profile 的自然 09:00 Cron 运行只读复核                                                                                                                | `agent.log` 记录 job `2f707cbb61be` 于 `2026-07-21 09:00:34 +08:00` 由 scheduler 自然启动并加载完整技能；Cron last run 为 `09:01:39 +08:00 ok`、下一次为 `2026-07-22 09:00 +08:00`。正式库仅新增 1 个成功 patrol run（8 条诊断）与对应 `patrol.run` 审计，没有平台写入；测试商品仍为原名、8800 分、执行数 0，跨后续 tick 未出现重复运行 | `CAP-SB-013`, `RULE-SB-035`~`RULE-SB-037`, `RULE-SB-064`, `RULE-SB-066`, `TEST-SB-064`, `TEST-SB-104`, `TEST-SB-108` |

完整 Desktop typecheck、生产 build、AI 店脑目标 ESLint、shared typecheck 和 Ruff 均通过。全桌面 ESLint 仍有 17 个与 AI 店脑无关的既有错误（视频工作室、聊天侧栏、标题栏等），本批次不改动这些并行开发区域；`TEST-SB-085` 的 AI 店脑发布门槛已通过。

---

## 10. 分阶段能力闭环

| 阶段                  | 必须完成的编号                                                                                                                | 阶段出口                                                        |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| M0 登录与只读同步     | `CAP-SB-001`~`004`、`FLOW-SB-001`~`004`、`API-SB-001`~`010`、相关规则与 `TEST-SB-001`~`028`, `035`, `036`, `080`, `082`~`085` | 测试商户可登录、同步、失效重连；无敏感泄漏；五 Tab 锁定逻辑真实 |
| M1 总览、诊断与 Agent | `CAP-SB-005`, `006`, `012`、`FLOW-SB-005`, `006`, `012`                                                                       | 真实聚合数据可解释；每条结论可追证据；Agent 只读可用            |
| M2 同行对标           | `CAP-SB-007`、`FLOW-SB-007`                                                                                                   | 公开/授权样本、质量分、来源、限频和不抄袭规则通过               |
| M3 优化与 Dreamina    | `CAP-SB-008`, `009`、`FLOW-SB-008`, `009`                                                                                     | 草稿与真实平台隔离；利润保护和 Dreamina 异步链通过              |
| M4 审批、执行、回滚   | `CAP-SB-010`, `011`、`FLOW-SB-010`, `011`                                                                                     | 单测试商品写入、验证、冲突、部分失败、回滚全部通过              |
| M5 Cron、实验、审计   | `CAP-SB-013`, `014`、`FLOW-SB-013`, `014`                                                                                     | 定时巡店稳定，失效停机，实验与审计可追溯                        |

## 11. 变更影响模板

以后每个 PR/开发批次必须在描述中填写：

```markdown
### AI 店脑逻辑地图影响

- 能力：CAP-SB-\_\_\_
- 页面：PAGE-SB-\_\_\_
- 按钮：BTN-SB-\_\_\_
- 动作：ACT-SB-\_\_\_
- 流程：FLOW-SB-\_\_\_
- 数据：DATA-SB-\_\_\_
- 接口：API-SB-\_\_\_
- 规则：RULE-SB-\_\_\_
- 测试：TEST-SB-\_\_\_
- 地图状态更新：PLANNED / IMPLEMENTED / VERIFIED / DEPRECATED
- 验收证据：测试命令、截图、运行 ID 或审计 trace
```

## 12. 地图自身验收

每次发版前执行以下审计：

1. 所有被引用的 `CAP/PAGE/BTN/ACT/FLOW/DATA/API/RULE/TEST-SB-*` 都有定义。
2. 每个能力至少对应一个流程和一个测试。
3. 每个按钮都有动作；每个动作都有输出或明确副作用。
4. 每个写接口都对应审批、幂等、验证和回滚规则。
5. 每条规则至少映射一个测试；`RULE-SB-003`~`014`、`031`~`046` 必须包含 E2E/安全测试。
6. 只有有测试证据的项目才能标记 `VERIFIED`。
7. 原型状态与生产状态分开，不用 `PROTO-PASS` 冒充真实接入完成。
8. 运行 `node scripts/check-ai-store-brain-logic-map.mjs`，结果必须为 `PASS`。

## 13. 基线审计记录

2026-07-20 实施前基线审计：`PASS`。

| 检查项                         | 结果  |
| ------------------------------ | ----- |
| 能力                           | 14 个 |
| 页面/关键区域                  | 15 个 |
| 按钮/控件                      | 93 个 |
| 动作                           | 73 个 |
| 流程                           | 14 个 |
| 数据对象                       | 25 个 |
| 接口/IPC                       | 41 个 |
| 规则                           | 66 条 |
| 测试                           | 109 项 |
| 引用但未定义的编号             | 0     |
| 没有测试映射的规则             | 0     |
| 实施计划引用但地图未定义的编号 | 0     |

此记录只证明地图结构完整，不代表生产功能已经实现。生产完成度以每个编号的状态和验收证据为准。

## 14. 生产实施与验收记录

### 14.1 2026-07-20 本地生产实现审计

结论：`GO WITH BLOCKERS`。M0—M5 的本地业务骨架、安全边界、五 Tab、插件库、专用 Agent、审批、Cron、实验和审计已实现；真实专用登录、近 7 日经营数据、公开同行、Dreamina 单图和正式每日巡店首次自然运行均已通过。平台异步审核已实现二次确认、`pending_review`、专用会话重读和串行回滚门禁；真实标题尚未提交审核，A→B→A 仍等待新版风险确认与外部平台验收。

| 证据                                                         | 结果                                                                                                                                                         |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `.venv/bin/python -m pytest plugins/ai_store_brain/tests -q` | 36 passed；临时 `HERMES_HOME` 隔离数据库                                                                                                                     |
| `ruff check plugins/ai_store_brain`                          | PASS                                                                                                                                                         |
| `apps/shared` typecheck + contract tests                     | PASS；6 tests                                                                                                                                                |
| Desktop AI 店脑目标 Vitest                                   | PASS；当前 AI 店脑 feature 目录 9 files / 38 tests，另有路由/Sidebar 契约测试                                                                                 |
| Electron AI 店脑 session/预约执行 tests                      | PASS；25 tests                                                                                                                                               |
| BrowserPane 独立回归                                         | PASS；39 tests                                                                                                                                               |
| AI 店脑目标 ESLint                                           | PASS                                                                                                                                                         |
| Desktop 全量 typecheck                                       | PASS；`intro.test.tsx` 已与当前稳定组件契约对齐                                                                                                              |
| 真实隔离经营数据 E2E                                         | PASS；全新 Electron userData + 最新 Cookie 读取 1 组近 7 日门店指标，写入独立 SQLite 后由 overview 返回同一证据值                                            |
| 真实隔离会话失效恢复 E2E                                     | PASS；连接后只清专用 partition 全部站点存储，三重验证进入 expired；重新导入后恢复 connected 并再次读到 2 个商品；系统错误/空商品页不再误报 connected         |
| 真实隔离同行与巡店 E2E                                       | PASS；真实商品 + 3 个成都公开样本严格导入；本地巡店成功生成 3 条诊断；真实 Cron job 保存/列出/删除成功                                                       |
| Dreamina 真实单图                                            | PASS；5.0 / 1:1 / 2K / 1 张，submit_id 与 2048×2048 本地产物已保存并目检；生产 adapter 已用同一任务只读回查真实 `result_json.images`，未二次扣分             |
| 正式 Cron                                                    | PASS；`2f707cbb61be` 已于 2026-07-21 09:00 自然运行并成功产生只读巡店/审计，专用 Gateway 保持 launchd 监管、下次任务为 2026-07-22 09:00               |
| 正式专用 Agent                                               | PASS；profile/SOUL/员工元数据与业务历史已就位，真实只读对话返回 evidence ID 和三项建议，拒绝凭证/DOM，未写平台                                               |
| 正式数据库 migration 14                                      | PASS；新增巡店 trace/steps/duration/model/cost/error 字段，旧运行保留，未运行巡店或平台写入                                                                  |
| 真实标题安全门禁                                             | PASS（本地状态机）；识别当前多步编辑页与“提交审核”，默认不填不点；二次确认后可进入 `pending_review`，专用会话验真前不开放回滚。真实平台仍未提交审核        |
| Product Design 生产组件审计                                  | PASS；1487/1280/1024 生产组件与 1297×768 真实 Electron IPC 主窗口均完成复核；三件真实商品、诊断、版本历史与巡店可达，P0/P1/P2 为 0                           |
| `node scripts/check-ai-store-brain-logic-map.mjs`            | PASS；14 CAP / 15 PAGE / 93 BTN / 73 ACT / 14 FLOW / 25 DATA / 44 API / 70 RULE / 114 TEST                                                                   |

### 14.1.1 2026-07-25 Yunwu Provider 与经营总览回归

| 证据 | 结果 |
| ---- | ---- |
| 经营总览范围回归 | PASS；首次加载、切换门店和手动同步统一使用北京时间前 7 个完整自然日，当前已同步 GMV/订单可直接命中 |
| Yunwu Provider 单元/安全测试 | PASS；文生图、multipart 图生图、base64、401/403/429/503、Key 脱敏、非法图片、私网 URL 与重定向拦截均覆盖 |
| Provider/service/API/component 集成 | PASS；图生图优先、文生图兜底、migration 15、任务落盘、data URL、人工选图和旧 Dreamina 兼容均通过 |
| 真实 Yunwu 模型请求 | `BLOCKED-EXTERNAL`；`/v1/images/generations` 返回 HTTP 503，指定 `gemini-3.1-flash-lite-image` 在当前账户分组下无可用渠道；Key 认证有效，未改用其他模型 |

### 14.2 已验证安全边界

1. 固定专用分区 `persist:hermes-browser-ai-store-brain`；断开只清该分区。
2. Cookie 文件两阶段预览/确认，值不回传；格式、域名、过期、风控和失败回滚有测试。
3. 站点动作是编译期标题 action，不接受 Renderer/Agent/HTTP 提交任意 JavaScript。
4. 一次性授权只保存摘要，且永不进入 Renderer/shared；页面只传 plan ID，Electron 主进程自行签发并在平台点击前调用 `API-SB-034` 原子核销，失败不点击；主进程在专用会话重读后调用 `API-SB-031` 验真，通用页面 API 代理同时拦截敏感路径与响应。
5. 授权经营快照不进入 Renderer：页面只传 range/expected store，Electron 主进程完成 `readSnapshot → sync run → ingest` 并只返回运行摘要；门店不一致和直接同步/ingest 请求失败关闭。
6. 无授权、错误令牌、篡改变更、重放、基线冲突、页面漂移、零/多匹配、验证码/风控都失败关闭。
7. 回滚从执行前快照生成新方案、再次审批，并通过 `rollbackOfExecutionId` 绑定原执行。
8. 失败字段重试只产生新审批，不复用成功副作用；人工处理只有专用会话新快照与批准值一致才能关单。
9. Cron 提示和 CLI 明确只读；超过 24 小时的数据失败关闭；没有任何无审批写平台配置。
10. 实验需要已授权目标指标基线，保存变量/区间/周期/利润线/停止条件；没有晚于基线的新数据不能复盘，结论明确不宣称因果。
11. 平台异步审核必须二次确认并串行验真；新标题未在线生效前不生成恢复审批，避免 A/B 两次审核乱序。
12. 审计表由 SQLite trigger 阻止更新/删除，导出不含 Cookie/Token/DOM。
13. 预约执行绑定审批有效期，SQLite 租约保证单次领取；短期授权只在到点后生成，登录/页面/验真失败会终止并要求重新审批。
14. 本店素材校验 PNG/JPEG/WebP 文件签名、MIME、8 MB 上限和 SHA-256 去重；只有人工批准素材能进入 Dreamina/Yunwu 图生图，Yunwu 最多 4 张。
15. 巡店报告统一指标区间、数据截止和覆盖率，最多输出 3 项优先动作；复制/导出保留“非因果”声明。
16. 公开同行由用户点击后启动专用 Agent；CLI 严格拒绝 schema 外字段、凭证、DOM、图片和同行原文；价格口径、计价单位和来源发布日期独立保存，非精确整套价不进入套餐中位价。
17. 门店聚合指标独立存入 `store_metrics`，不伪装成任一商品指标；平台“近 7 日”映射为北京时间前 7 个完整自然日，点击后等待异步卡片刷新再读取。
18. 业务指标读取失败与“未授权”使用不同状态/错误码；缺失访问人数保留 `null`，不得写成 0。
19. 标题站点动作支持当前固定商品编辑控件、类目提示与多步表单；若终点只有“提交审核”，在改变输入和点击前返回 `PLATFORM_REVIEW_REQUIRED`，不把异步审核冒充即时可回滚写入。
20. 图片 Provider 输出统一落到任务专属目录并校验路径归属、图片签名和大小。Dreamina 兼容 `result_json.images` 并记录积分；Yunwu 支持 base64/公网 HTTPS 输出，逐跳阻止私网重定向。页面只按素材 ID 获取 data URL，不接收本地路径或原始 Provider 响应。
21. 插件技能使用完整命名空间；Agent 子终端 PATH 把当前 Hermes 运行时放在旧全局 shim 之前。AI 店脑 CLI 不可用时立即失败关闭，不允许模型直接定位或读取 SQLite。
22. 会话 connected 必须同时读到脱敏账号、选中门店和至少一个授权商品，不能只依赖 URL 或 Cookie 存在；断开会清除专用 partition 的全部站点存储，恢复导入前关闭旧验证窗口并替换同名 Cookie。系统错误、空商品页和失效态均不得解锁业务数据。
23. profile 后台繁忙或经营 API 短暂超时时，不把已验证会话伪造成断开，也不抹去上次成功读取的数据；界面必须显示截止时间与非实时警告。首次加载尚无缓存时展示可重试的真实错误态。

### 14.3 外部阻塞与恢复动作

| 阻塞                   | 当前证据                                                                                                                                    | 恢复动作                                                                                                                      | 对应编号                                                  |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| 真实写入与回滚         | 已获测试商品授权并进入真实编辑页；当前页面只有“提交审核/保存草稿”，异步审核无法保证 B 生效后立即恢复 A。未填写、未提交，线上仍为 A           | 取得用户对“B 与恢复 A 都可能延迟或被拒”的新版明确确认后，只提交 B；专用会话验真 B 已上线后才创建并审批 A 的回滚，再提交 A 并验真。未确认前继续失败关闭；也可改用免审/沙箱商品 | `CAP-SB-011`, `TEST-SB-078`, `TEST-SB-101`, `TEST-SB-105`~`TEST-SB-107` |
| 真实实验成功复盘       | 正式库已证明未执行方案不能启动实验，实验参数、停止条件、利润线与 append-only 审计的本地测试通过；当前没有真实成功执行和晚于基线的新指标       | 完成串行 A→B→A 中的真实成功执行后建立基线；等待新的经营数据覆盖实验期，再按周期与停止条件验收，不能伪造执行或提前宣称因果提升   | `CAP-SB-014`, `RULE-SB-038`, `RULE-SB-054`, `TEST-SB-109` |
| Yunwu Gemini 图片渠道  | Key 和标准图片端点均可访问，但 `gemini-3.1-flash-lite-image` 不在账户模型列表，真实最小生成返回 HTTP 503“无可用渠道”                        | 由 Yunwu 为当前 Key/分组开通该模型，或由用户明确批准列表中的另一图片模型；开通后重跑文生图与已审核本店素材图生图，不自动写平台 | `CAP-SB-009`, `RULE-SB-029`, `RULE-SB-056`, `TEST-SB-098`, `TEST-SB-102` |

### 14.4 明确未冒充完成的范围

- `API-SB-012` 巡店报告和 `API-SB-021` 本店素材库已本地验证；真实经营指标与 Dreamina 5.0 单张 2K 生成已通过。Yunwu 代码链和安全链已本地验证，但指定 Gemini 模型真实生成仍受渠道阻塞。所有生成图均未写入抖音封面，封面写入能力保持关闭。
- 同行对标已用真实成都商品完成一次公开外网发现、严格 JSON 导入和列表复核；本轮样本没有至少 2 个同口径精确整套价，因此系统诚实保留起售价/每人区间价，只提供结构参考而不输出误导性套餐中位价。
- 正式数据库已用授权测试商品验证低毛利拦截和 price-only 高风险单字段审批，确认前拒绝、请求修改、审计和零执行均符合规则；这不等同于平台价格写入已验收。真实标题页已证明写入进入平台异步审核流，因此自动提交保持关闭；封面、简介、标签、价格、有效期、上下架未经过真实页面逐字段验证前继续关闭。
- `批准并预约` 已具备 Desktop 在线/下次启动领取、一次性授权和失败终止的本地闭环；尚未在真实测试商品上执行，因此不把它标为平台 `VERIFIED`。
- 正式专用数据库已经证明未执行方案不能启动实验、审计不可更新/删除且导出脱敏；实验成功与复盘仍必须等待一个经过真实平台验证的执行，不用伪造执行记录解锁。
