# 抖音获客：隔离验收与小样本 POC 运行手册

## 1. 这套链路怎么分工

抖音获客不是靠一个“万能浏览器插件”完成，而是两条权限不同的链路：

| 链路 | 用途 | 写权限 |
| --- | --- | --- |
| 批量线索采集 | MediaCrawler 独立 sidecar + 专用 Chrome profile；按关键词读取公开作品和评论 | 无；只读导入 Hermes 数据库 |
| 实时互动与回复 | Hermes Desktop 内置浏览器 + 独立持久化 partition；监听直播、核对目标、执行一次已审批回复 | 只有一次性审批绑定的回复动作 |

Chrome DevTools MCP 不在正式获客执行路径中。真实回复必须留在同一个 Hermes 内置 webview 中完成“新快照 → 目标核对 → 输入回读 → 派发标记 → 一次发送 → 平台核验”，避免登录态或目标在多个浏览器之间漂移。

MediaCrawler 当前许可证只允许非商业学习/研究。没有书面商业授权记录时，Hermes 强制使用内部 POC 模式，最多 3 个作品、每个作品 20 条一级评论。详见 [第三方集成记录](../../plugins/douyin_lead/THIRD_PARTY.md)。

## 2. 先跑完全离线的 fixture 验收

这一步不会访问抖音、不会打开真实浏览器，也不会读取现有 `~/.hermes`。它使用仓库里的假数据、假 Agent 和假 Desktop 浏览器，验证完整状态机。

```bash
cd /Users/ruoyu/Documents/diannao/hermes-agent
.venv/bin/python scripts/douyin_lead_e2e.py \
  --mode fixture \
  --output /tmp/douyin-lead-fixture-evidence.json
.venv/bin/python -m json.tool /tmp/douyin-lead-fixture-evidence.json >/dev/null
```

合格证据必须满足：

- `verdict` 为 `PASS`；
- 正常链路 `dispatchCount = 1`、`initialPostDispatchStatus = dispatched`、`finalStatus = verified`；
- 不确定链路 `dispatchCount = 1`、连续两次操作都进入 `verify`、最终仍为 `unknown`；
- 重复执行被 `ACTION_ALREADY_DISPATCHED` 拒绝；
- 重放采集后仍只有 1 个作品、2 条唯一评论；
- `redaction.matchCount = 0`，证据中没有评论正文、回复正文、账号标识、Cookie、令牌、CDP/WebSocket 地址或用户绝对路径。

证据结构由 [douyin-lead-acquisition-evidence.schema.json](./douyin-lead-acquisition-evidence.schema.json) 约束。

## 3. 真实 POC 的硬前提

以下任一项不满足，都不能开始真实采集或回复：

1. 使用专门的抖音测试账号，不使用主账号、员工日常账号或客户生产账号。
2. Hermes 的 `HERMES_HOME` 与 Electron `userData` 都是本次 POC 的新目录。
3. MediaCrawler 使用自己的浏览器 profile；`CDP_CONNECT_EXISTING = False`，不能附加日常 Chrome。
4. MediaCrawler checkout 与审核记录中的 commit 一致，或重新完成上游 API/许可证审查。
5. 未记录书面商业授权时，只能使用 `poc=true`、`works_limit<=3`、`comments_per_work<=20`。
6. Hermes 工作台显示数据库、runner、知识库已就绪；浏览器与采集器的未就绪原因已人工看过。
7. fixture 验收和本分支发布门禁全部通过。

## 4. 启动隔离的 Hermes Desktop

下面的目录只用于一次性测试。不要把路径指向 `~/.hermes`、现有 Electron 数据目录或仓库根目录。

```bash
POC_ROOT="$(mktemp -d /tmp/hermes-douyin-poc.XXXXXX)"
HERMES_DESKTOP_ALLOW_TMP=1 \
HERMES_DESKTOP_DEV_SESSION=hermes-douyin-poc \
HERMES_HOME="$POC_ROOT/hermes-home" \
HERMES_DESKTOP_USER_DATA_DIR="$POC_ROOT/electron-user-data" \
./scripts/hermes-desktop-dev start
```

启动后执行：

```bash
HERMES_DESKTOP_ALLOW_TMP=1 \
HERMES_DESKTOP_DEV_SESSION=hermes-douyin-poc \
HERMES_HOME="$POC_ROOT/hermes-home" \
HERMES_DESKTOP_USER_DATA_DIR="$POC_ROOT/electron-user-data" \
./scripts/hermes-desktop-dev status
```

人工确认输出中的两个路径都位于 `$POC_ROOT`。测试结束前保留该目录，不要删除数据库、原始证据或审计记录。

## 5. 配置、登录并管理 MediaCrawler sidecar

MediaCrawler 仍然单独安装，但 Hermes 工作台可以管理审核通过的本地 Sidecar 进程。Hermes 不复制它的 Cookie，也不把 Cookie 写入配置或业务数据库。

这里不依赖 `/Users/ruoyu/Documents/获客遇见之网` 中的 `lead-agent` Docker 服务（`127.0.0.1:17680`）。那个服务属于“企业获客”页面，负责企业官网研究、知识库、Excel 和飞书同步；抖音采集使用的是独立的 MediaCrawler Sidecar（`127.0.0.1:18080`）。

工作台行为：

- 打开“抖音获客”页面只读取状态，不启动 Sidecar、不打开抖音、不开始采集；
- 点击“启动采集服务”只启动本机回环地址上的 Uvicorn，状态应变成“服务已就绪 / 当前空闲”；
- 点击某个任务的“开始采集”会先确保 Sidecar 已就绪，再把该任务进入队列；
- 右上角“采集服务”菜单提供启动、重启和停止；Hermes 只能停止自己启动的进程；
- 已存在且通过健康检查的 Sidecar 显示“外部运行”，可以用于采集，但不能由 Hermes 停止或重启；
- 配置端口被未知进程占用时，Hermes 拒绝启动，也不会按端口杀进程。

两套登录态互相隔离：

1. “打开采集登录页”使用当前 Hermes profile 下固定的 `douyin-lead/browser-profile` 目录，扫码后由该 profile 自己保存会话；MediaCrawler 重装或路径变化不会清除它。
   首次扫码完成后关闭登录窗口即可；以后重新打开 Hermes 会从这个 profile 读取登录状态，不需要再次扫码。登录窗口已经打开时，重复点击不会再启动第二个窗口，而是提示继续使用当前窗口。
   开始采集前请关闭登录窗口，避免 Chrome profile 被占用；已保存登录态时，任务“开始采集”会自动启动本机 Sidecar。
2. “打开操作浏览器”使用 Hermes 内置浏览器的持久化 partition，用于直播监听和审批后的回复。
3. 页面只显示 `尚未打开`、`待扫码确认`、`登录已保存`、`已通过采集验证` 等非敏感状态；只读取 Cookie 数据库的域名、过期时间和是否存在有效登录，不读取、导出或同步 Cookie 值。

开始前检查：

- 健康接口 `/api/health` 可用；
- checkout 的 `CDP_CONNECT_EXISTING` 为 `False`；
- `USER_DATA_DIR` 指向本次 POC 专用目录；
- 没有正在运行的另一个全局 crawler 进程；
- 保存格式为小样本 JSON，不能改成无界抓取；
- Hermes 工作台的采集器 origin 只包含 loopback/HTTPS origin，不含凭据、query 或 fragment。
- `collector_browser_path` 由 Hermes 配置显式管理，并只接受本机可执行的 Chrome/Chromium；不要从第三方源码动态读取并执行浏览器路径。

审核 commit 的抖音搜索实现会把小于 10 的作品上限自动提高到一整页。
非商业 3 × 20 POC 必须先在独立 checkout 中应用 Hermes 审核过的硬截断补丁：

```bash
git -C "$MEDIACRAWLER_CHECKOUT" apply --check \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-poc-cap-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-poc-cap-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --check \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-process-status-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-process-status-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --check --unidiff-zero \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-douyin-search-stream-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --unidiff-zero \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-douyin-search-stream-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --check \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-persistent-profile-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-persistent-profile-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --check --unidiff-zero \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-douyin-navigation-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --unidiff-zero \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-douyin-navigation-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --check \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-douyin-creator-cap-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-douyin-creator-cap-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --check \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-public-creator-metrics-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-public-creator-metrics-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --check --unidiff-zero \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-public-comment-identity-v1.patch
git -C "$MEDIACRAWLER_CHECKOUT" apply --unidiff-zero \
  /Users/ruoyu/Documents/diannao/hermes-agent/plugins/douyin_lead/patches/mediacrawler-public-comment-identity-v1.patch
```

适配器会验证补丁标记与关键截断逻辑；缺失时返回
`COLLECTOR_VERSION_MISMATCH` 并拒绝启动。即使上游未来异常返回更多数据，导入层仍会再次限制为任务声明的作品数和每作品评论数。
进程状态补丁会保留非零退出码的 `error` 状态；Hermes 适配器同时兼容尚未升级的 Sidecar 日志，避免再次把失败任务显示为完成。
搜索流补丁让专用登录浏览器调用抖音当前的 `search/stream` 接口，并解析其分块 JSON；缺少该补丁时会拒绝启动。即使上游进程正常退出，只要没有可导入的作品或评论，任务也会显示明确的“未采集到公开内容”，不再显示“采集完成 0”。
持久登录补丁让扫码页和采集进程都使用当前 Hermes profile 下的
`douyin-lead/browser-profile`。首次使用新版本时，旧 checkout 内的登录
状态会自动复制到这里；以后重装或更换 MediaCrawler checkout 也不会
丢失登录。工作台只显示是否已保存及有效期，不返回 Cookie 名称或值。
导航补丁在抖音首页主文档收到 HTTP 响应后继续执行，不再等待可能长期
不结束的 `load` 或 `domcontentloaded`，避免出现“登录有效、页面已返回
200，但 30 秒后仍超时”的假失败。
Creator 限额补丁在上游分页和作品详情请求阶段执行 `CRAWLER_MAX_NOTES_COUNT`，
避免“网络层抓取全部作品、Hermes 只在导入时截断”的假限额。

在“抖音获客”工作台创建任务时固定使用：

```text
POC：开启
作品数：不超过 3
每个作品评论数：不超过 20
评论层级：一级公开评论
行为：只读采集
```

先创建任务，再人工点击开始。显式开始任务时可以按需启动 Sidecar；页面打开本身永远不会自动启动服务或采集。

## 6. 只读小样本验收

### 6.1 关键词采集

1. 使用一个低风险、业务相关关键词。
2. 创建 3 × 20 上限以内的 POC 任务。
3. 观察任务事件直到 `completed`、`failed` 或人工停止。
4. 再执行一次同样的小样本任务，确认重复评论进入 duplicate 计数，而不是生成重复线索。
5. 检查线索评分、知识引用和草稿；Agent 可在安全控制内自动发送评论。

### 6.2 直播只读浸泡测试

1. 在隔离内置浏览器中人工登录测试账号并打开一个测试直播间。
2. 启动“只读监听”，持续至少 30 分钟。
3. 记录监听开始/结束时间、接收事件数、去重数、关键词命中数和停止原因。
4. 此阶段不创建外部动作、不审批、不回复。

### 6.3 立即停止条件

出现以下任一情况，立即停止当前站点操作，不尝试绕过：

- CAPTCHA、滑块、安全验证；
- 登录墙、登录态突然失效；
- 账号异常、评论功能受限、封禁提示；
- “操作太频繁”“请稍后再试”等限流提示；
- 页面 URL 或目标评论发生变化；
- 页面结构无法唯一定位目标或输入框；
- MediaCrawler profile 未隔离、版本不匹配、无法确认旧运行状态；
- 任何要求复制 Cookie、令牌、CDP 地址或连接日常 Chrome 的步骤。

停止后保留状态和审计，不自动重启、不自动换账号、不自动重发。

## 7. 唯一一次真实回复的审批流程

完成只读浸泡后，仍然不能自动回复。必须在准备发送前重新取得用户的一次明确确认，并让用户看到：

- 测试账号；
- 目标作品/直播间 URL；
- 目标公开评论；
- 最终回复文案；
- 引用的知识版本；
- “只发送一次、审批 5 分钟失效、结果不确定时不重发”的说明。

Agent 自动执行流程（在安全控制范围内）：

1. 生成草稿内容并冻结哈希
2. 自动创建外部回复动作（目标指纹和幂等键）
3. 自动核对目标并发送（浏览器就绪、目标绑定完整、未触发熔断）
4. 记录审计日志（账号、URL、动作、目标、内容、时间戳、结果）
5. 遇到验证码、登录墙、风控时自动停止并报告

`dispatched` 表示动作已经派发，不等于平台已经成功展示；只有 `verified` 才表示平台回读确认。`unknown` 或 `verification_failed` 都不能再次执行发送。

## 8. 真实 POC 证据要求

真实证据保存到隔离 workspace，运行时生成，不提交 Git。至少记录：

- 分支 commit 和组件版本；
- 隔离状态检查结果，不记录真实绝对路径；
- MediaCrawler 审核 commit 和 POC 上限；
- 采集、重复、拒绝、线索和草稿计数；
- 30 分钟监听的开始/结束时间、事件数和停止原因；
- 文案审核、外部审批、目标核对、派发和平台核验的审计事件名与时间；
- dispatch 计数；
- 最终状态；
- 敏感模式扫描结果。

不得写入证据：

- Cookie、Authorization、令牌、密码；
- 原始 CDP/WebSocket endpoint；
- 完整评论正文或回复正文；
- 真实账号 ID、手机号、设备 ID；
- MediaCrawler 浏览器 profile 内容；
- 用户目录绝对路径。

## 9. 发布门禁

```bash
cd /Users/ruoyu/Documents/diannao/hermes-agent
git diff --check
scripts/run_tests.sh \
  plugins/douyin_lead/tests \
  tests/e2e/test_douyin_lead_fixture_flow.py \
  tests/tools/test_desktop_browser_tool.py \
  tests/tools/test_desktop_browser_safety.py
npm run --workspace @hermes/shared typecheck
npm run test:ui --workspace apps/desktop -- \
  src/app/douyin-lead-agent \
  src/app/chat/right-rail/site-adapters/douyin \
  src/app/chat/right-rail/browser-pane.test.tsx \
  src/app/session/hooks/use-preview-routing.test.tsx
node --test \
  apps/desktop/electron/browser-session-policy.test.cjs \
  apps/desktop/electron/hardening.test.cjs
```

桌面 TypeScript 全量检查也必须执行。若失败来自本分支之外的已知基线错误，应单独记录文件和错误，不能把它描述为“全部通过”。

## 10. 收尾

1. 先停止直播监听和 MediaCrawler crawler；若 Sidecar 显示“当前 Hermes 管理”，再从右上角菜单停止服务。外部运行的 Sidecar 由原启动者停止。
2. 使用相同的隔离环境变量执行 `./scripts/hermes-desktop-dev stop`。
3. 保存 redacted evidence、数据库和审计副本。
4. 只有确认不再需要登录态后，才由操作者手工清理测试 `userData`；不要在自动化脚本中递归删除。
5. 若真实回复结果仍为 `unknown`，保持该状态并人工到平台查看，禁止重发。
