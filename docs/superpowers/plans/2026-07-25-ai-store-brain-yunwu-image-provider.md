# AI 店脑 Yunwu 图片 Provider Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复经营总览自然日查询，并让 AI 店脑以图生图优先、文生图兜底的方式通过 Yunwu `gemini-3.1-flash-lite-image` 生成可审核商品封面。

**Architecture:** 在 `plugins/ai_store_brain` 内新增图片 Provider 接口和 Yunwu HTTP 适配器，保持 Dreamina 兼容；业务服务统一管理任务、素材校验、输出落盘和审计。Renderer 只收到脱敏任务状态和 data URL，不接触 API Key、Provider 原始响应或本地路径。

**Tech Stack:** Python 3.11、urllib/http.client、FastAPI/Pydantic、SQLite migrations、React/TypeScript、Vitest、pytest。

---

### Task 1: 修复经营总览自然日范围

**Files:**
- Modify: `apps/desktop/src/app/ai-store-brain/index.tsx`
- Test: `apps/desktop/src/app/ai-store-brain/index.test.tsx`

- [ ] **Step 1: 写首次加载和切换门店的失败测试**

固定系统时间为 `2026-07-25T08:30:00Z`，渲染已连接页面，断言 `getOverview` 收到：

```ts
{
  from: '2026-07-17T16:00:00.000Z',
  timezone: 'Asia/Shanghai',
  to: '2026-07-24T16:00:00.000Z'
}
```

同一测试切换门店，再次断言相同自然日范围。

- [ ] **Step 2: 运行测试确认当前代码失败**

Run: `npm --workspace apps/desktop run test:ui -- src/app/ai-store-brain/index.test.tsx`

Expected: FAIL，实际范围包含当前分钟而不是北京时间零点边界。

- [ ] **Step 3: 复用统一范围函数**

把首次加载和 `selectStore` 中的滚动七天计算替换为：

```ts
const range = latestCompletedChinaDaysRange()
await client.getOverview(storeId, range)
```

- [ ] **Step 4: 运行目标测试与类型检查**

Run:

```bash
npm --workspace apps/desktop run test:ui -- src/app/ai-store-brain/index.test.tsx
npm --workspace apps/desktop run typecheck
```

Expected: PASS。

- [ ] **Step 5: 提交修复**

```bash
git add apps/desktop/src/app/ai-store-brain/index.tsx apps/desktop/src/app/ai-store-brain/index.test.tsx
git commit -m "fix(ai-store-brain): align overview with synced date range"
```

### Task 2: 建立图片 Provider 契约与 Yunwu 适配器

**Files:**
- Create: `plugins/ai_store_brain/adapters/image_provider.py`
- Create: `plugins/ai_store_brain/adapters/yunwu.py`
- Test: `plugins/ai_store_brain/tests/test_yunwu_image_provider.py`

- [ ] **Step 1: 写 Provider 解析和错误测试**

覆盖：

```python
def test_text_to_image_accepts_b64_json(): ...
def test_image_to_image_sends_reviewed_reference_as_data_url(): ...
def test_rejects_private_or_non_https_output_url(): ...
def test_maps_401_403_429_and_timeout_without_leaking_key(): ...
def test_rejects_invalid_json_missing_image_and_oversized_payload(): ...
```

测试注入 fake transport，不访问外网。断言异常字符串不包含测试 Key。

- [ ] **Step 2: 运行测试确认模块尚不存在**

Run: `.venv/bin/python -m pytest plugins/ai_store_brain/tests/test_yunwu_image_provider.py -q`

Expected: FAIL with import error。

- [ ] **Step 3: 实现统一接口**

`image_provider.py` 定义：

```python
@dataclass(frozen=True)
class GeneratedImage:
    payload: bytes
    mime_type: str
    provider_request_id: str | None

@dataclass(frozen=True)
class ImageGenerationResult:
    images: list[GeneratedImage]
    status: Literal['succeeded']

class ImageProviderError(RuntimeError):
    code: str
    retryable: bool
```

- [ ] **Step 4: 实现 Yunwu 适配器**

要求：

- `YUNWU_API_KEY` 只从环境读取；
- host 固定 `yunwu.ai`，base URL 固定 `/v1`；
- 默认模型 `gemini-3.1-flash-lite-image`；
- 文生图调用经过真实协议测试确认的固定端点；
- 图生图只上传 1 至 4 张已审核参考图；
- 支持 `b64_json`、HTTPS URL 或明确的 chat image part；
- 下载限制 8 MB、超时、重定向和公网 HTTPS；
- 所有错误脱敏。

- [ ] **Step 5: 运行单元测试和 Ruff**

Run:

```bash
.venv/bin/python -m pytest plugins/ai_store_brain/tests/test_yunwu_image_provider.py -q
.venv/bin/ruff check plugins/ai_store_brain/adapters/image_provider.py plugins/ai_store_brain/adapters/yunwu.py
```

Expected: PASS。

### Task 3: 迁移任务表并接入业务服务

**Files:**
- Modify: `plugins/ai_store_brain/storage/migrations.py`
- Modify: `plugins/ai_store_brain/domain/service.py`
- Modify: `plugins/ai_store_brain/dashboard/plugin_api.py`
- Test: `plugins/ai_store_brain/tests/test_m3_plans_and_assets.py`

- [ ] **Step 1: 写迁移与服务失败测试**

覆盖：

```python
def test_migration_accepts_yunwu_provider_and_preserves_dreamina_rows(): ...
def test_yunwu_generation_uses_references_when_approved(): ...
def test_yunwu_generation_falls_back_to_text_when_no_reference(): ...
def test_failed_provider_task_is_audited_without_retry(): ...
def test_api_response_excludes_key_raw_response_and_local_path(): ...
```

- [ ] **Step 2: 运行目标测试确认失败**

Run: `.venv/bin/python -m pytest plugins/ai_store_brain/tests/test_m3_plans_and_assets.py -q`

Expected: FAIL，因为 schema 只允许 `dreamina_cli` 且服务只调用 Dreamina。

- [ ] **Step 3: 添加 migration 15**

SQLite 通过新表复制迁移，把 provider CHECK 改为：

```sql
CHECK(provider IN ('dreamina_cli', 'yunwu'))
```

保留所有已有列、索引、外键和历史数据。

- [ ] **Step 4: 服务选择 Provider**

`StoreBrainService` 注入 `image_provider`，默认：配置了 `YUNWU_API_KEY` 时使用 Yunwu，否则保留 Dreamina。Yunwu 同步结果在创建请求内落盘并标记 `succeeded`；Dreamina 继续使用原异步查询路径。

任务保存真实 `provider` 和 `model_ref`。错误统一映射为 `IMAGE_PROVIDER_UNAVAILABLE`、`IMAGE_AUTH_FAILED`、`IMAGE_QUOTA_EXCEEDED`、`IMAGE_RATE_LIMITED`、`IMAGE_GENERATION_FAILED`。

- [ ] **Step 5: API 输入限制**

`CreateGeneratedAssetTaskRequest` 的默认模型改为 `gemini-3.1-flash-lite-image`，候选数限制为 1 至 4，参考图限制为 4。输出路由从 Provider 名称无关的 `/assets/generated/...` 暴露，同时保留旧 Dreamina 路由兼容现有客户端。

- [ ] **Step 6: 运行 Python 回归**

Run:

```bash
.venv/bin/python -m pytest plugins/ai_store_brain/tests -q
.venv/bin/ruff check plugins/ai_store_brain
```

Expected: 全部 PASS。

### Task 4: 更新共享契约与优化方案页面

**Files:**
- Modify: `apps/shared/src/ai-store-brain/types.ts`
- Modify: `apps/shared/src/ai-store-brain/client.ts`
- Modify: `apps/desktop/src/app/ai-store-brain/client.ts`
- Modify: `apps/desktop/src/app/ai-store-brain/optimizer-tab.tsx`
- Test: `apps/shared/src/ai-store-brain/contracts.test.ts`
- Test: `apps/desktop/src/app/ai-store-brain/client.test.ts`
- Test: `apps/desktop/src/app/ai-store-brain/m3-optimizer-tab.test.tsx`

- [ ] **Step 1: 写 UI/契约失败测试**

断言：

- 页面显示 `Yunwu · gemini-3.1-flash-lite-image`；
- 有审核素材时提示“图生图”，无素材时提示“文生图兜底”；
- 最多可选 4 张参考图；
- 用户必须确认外部 API 调用；
- 任务成功后通过通用 generated output 路由预览；
- Renderer 请求和响应中没有 `apiKey`、本地路径或 Provider 原始响应。

- [ ] **Step 2: 运行目标测试确认失败**

Run:

```bash
npm --workspace apps/desktop run test:ui -- src/app/ai-store-brain/m3-optimizer-tab.test.tsx src/app/ai-store-brain/client.test.ts
./node_modules/.bin/vitest run apps/shared/src/ai-store-brain/contracts.test.ts
```

Expected: FAIL，页面仍显示“即梦 5.0”。

- [ ] **Step 3: 更新类型和客户端**

任务类型加入受限 `provider` 字段；创建请求使用固定模型；输出 URL 改通用路径。客户端仍不允许传 base URL 或 Key。

- [ ] **Step 4: 更新页面**

把 Dreamina 专属文案替换为 Provider/模型文案；选择参考图时强制最多 4 张；确认文案明确“将向 Yunwu 发送提示词和所选本店图片”；任务成功后显示尺寸、MIME、Provider 和下载按钮。

- [ ] **Step 5: 运行前端测试与类型检查**

Run:

```bash
npm --workspace apps/desktop run test:ui -- src/app/ai-store-brain
npm --workspace apps/desktop run typecheck
npm --workspace apps/shared run typecheck
```

Expected: PASS。

### Task 5: 配置隔离凭证并执行真实 API 协议测试

**Files:**
- Modify outside Git: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/ai-store-brain/.env`
- Modify outside Git: `/Users/ruoyu/Library/Application Support/Hermes Dev/hermes-home/profiles/ai-store-brain/config.yaml`
- Create temporary evidence under: `artifacts/ai-store-brain/yunwu-2026-07-25/`

- [ ] **Step 1: 写入隔离 profile 凭证**

只在 profile `.env` 设置 `YUNWU_API_KEY`，权限设为 `0600`；不修改根 profile 或默认 `~/.hermes`。

- [ ] **Step 2: 探测模型与固定协议**

先调用 `/v1/models` 确认模型存在，再用一张 1:1 文生图最小请求确认固定端点和响应格式。任何失败只报告状态码与脱敏错误。

- [ ] **Step 3: 文生图真实测试**

生成 1 张无文字茶空间商品底图，验证文件签名、MIME、尺寸和任务记录。

- [ ] **Step 4: 图生图真实测试**

使用一张经人工归属审核的本店素材生成 1 张候选，验证参考图数量、任务 provider/model、输出落盘和页面 data URL。

- [ ] **Step 5: 泄漏扫描**

扫描 Git diff、profile 日志、SQLite 文本列和 Renderer 响应，确认不包含 Key；不得把 Key 写入 artifact。

### Task 6: 全面回归、逻辑地图和交付

**Files:**
- Modify: `docs/capabilities/ai-store-brain-logic-map.md`
- Modify: `docs/product/2026-07-20-ai-store-brain-product-design-audit.md`（仅在真实 UI 复核需要时追加）

- [ ] **Step 1: 更新逻辑地图**

补充 Yunwu Provider、图生图优先、凭证隔离、自然日回归和真实 API 测试证据；Dreamina 保持兼容说明。

- [ ] **Step 2: 运行完整目标矩阵**

```bash
.venv/bin/python -m pytest plugins/ai_store_brain/tests -q
.venv/bin/ruff check plugins/ai_store_brain
node --test apps/desktop/electron/ai-store-brain-session.test.cjs
npm --workspace apps/desktop run test:ui -- src/app/ai-store-brain src/app/chat/sidebar/ai-store-brain-nav.test.ts
./node_modules/.bin/vitest run apps/shared/src/ai-store-brain/contracts.test.ts
npm --workspace apps/shared run typecheck
npm --workspace apps/desktop run typecheck
cd apps/desktop && ../../node_modules/.bin/eslint src/app/ai-store-brain electron/ai-store-brain-session.cjs
node scripts/check-ai-store-brain-logic-map.mjs
npm --workspace apps/desktop run build
```

Expected: 全部 PASS；仅允许已知非阻断 bundle/CSS 警告。

- [ ] **Step 3: 真实 Desktop 验收**

在隔离 Electron userData 中确认：经营总览显示 725.20 元等已同步数据；优化页显示 Yunwu 模型；有参考图时走图生图；生成候选可预览下载；没有平台写入。

- [ ] **Step 4: 自审和提交**

只暂存 AI 店脑相关文件，保留工作区中其他模块的用户改动。提交消息：

```bash
git commit -m "feat(ai-store-brain): add Yunwu image generation"
```
