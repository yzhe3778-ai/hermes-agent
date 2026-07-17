---
name: scys-daily-digest
description: Collect and summarize 生财有术风向标 opportunity updates into an Obsidian daily note. Use when Codex needs to browse scys.com/opportunity with the user's Chrome session, identify useful/latest 风向标 and 中标 items from the last 12 hours, copy post image links through the visible Chrome UI, and write a Markdown digest under the 生财日报 Obsidian folder.
---

# 生财日报

## Goal

Create a concise, actionable 生财有术风向标日报 from the logged-in Chrome page, using human-like browsing instead of direct crawlers, resource scraping, or site APIs.

## Fixed Inputs

- All opportunities: `https://scys.com/opportunity?filter=all`
- Bid opportunities: `https://scys.com/opportunity?filter=bid`
- Output folder: `/Users/ruoyu/Documents/Obsidian Vault/06-采集库/日报/生财日报`
- Time window: last 12 hours from the run time.
- Sort/filter UI: keep `最新发布` where available.

## Collection Workflow

### Step 1: Chrome Setup

Use the Chrome plugin (`browser-client.mjs`) with the user's real logged-in Chrome session. Do NOT use the in-app Browser plugin, `curl`, direct API calls, or crawler-style endpoints.

```js
// Bootstrap (once per session)
const { setupBrowserRuntime } = await import("<plugin root>/scripts/browser-client.mjs");
await setupBrowserRuntime({ globals: globalThis });
globalThis.browser = await agent.browsers.get("extension");
await browser.nameSession("📊 生财日报");
globalThis.tab = await browser.tabs.new();
```

### Step 2: Collect All Page (filter=all)

1. Navigate to `https://scys.com/opportunity?filter=all`
2. Wait 2-3 seconds for page load
3. Scroll down 2-3 times (2000-4000px each) with 1.5-2s pauses to load all posts
4. Extract all posts within 12 hours using DOM parsing:

```js
// Reliable DOM extraction pattern:
const timePattern = /(\d+\s*(分钟前|小时前))/;
const timeEls = Array.from(document.querySelectorAll('span, time, div'))
  .filter(el => timePattern.test(el.textContent?.trim() || '') && el.textContent.trim().length < 25);

for (const timeEl of timeEls) {
  let container = timeEl;
  for (let i = 0; i < 8; i++) {
    container = container.parentElement;
    if (!container) break;
    const text = container.innerText || '';
    if (text.length > 80 && (text.includes('评论') || text.includes('收藏'))) {
      // This is a post container — extract author, time, title, tags, images
      break;
    }
  }
}
```

5. For each post with images, extract `img.src` **individually from its own DOM element**:

```js
const imgs = Array.from(container.querySelectorAll('img'))
  .filter(img => (img.naturalWidth || img.width || 0) > 100)
  .map(img => img.src);  // Each src has its OWN unique OSS signature — DO NOT copy-paste!
```

### Step 3: Collect Bid Page (filter=bid)

1. Navigate to `https://scys.com/opportunity?filter=bid`
2. Wait 2-3 seconds
3. Scroll 3-4 times (4000px each) to load ALL posts (bid page has many items)
4. Extract posts that contain `感谢分享，已中标` AND have `中标确认时间` within 12 hours
5. Extract the `中标确认时间` from the text (format: `2026-05-29 11:57`), and also record the original post time
6. Extract images the same way as Step 2

### Step 4: Write the Digest

**File name:** `YYYY-MM-DD-生财风向标日报.md`

**Output structure** (proven format):

```md
# YYYY-MM-DD 生财风向标日报

采集时间：YYYY-MM-DD HH:mm CST
时间窗口：过去 12 小时（截止约 YYYY-MM-DD HH:mm CST）
口径：全部页按原帖发布时间过滤；中标页按中标确认时间过滤，同时保留原帖时间

## 全部页：近 12 小时

1. **标题**
   - 原帖时间：...
   - 作者：...
   - 标签：...
   - 价值：...（一句话总结价值判断，保持简洁）
   - 适合/风险/备注：...
   - 图片：（Markdown 图片语法，有则嵌入，无则跳过）

## 中标页：按中标确认时间过滤

（按中标确认时间排序，标注集中审批情况）

1. **标题**
   - 原帖时间：...
   - 中标确认：YYYY-MM-DD HH:MM
   - 作者：...
   - 方向：...
   - 价值：...

## 风险 / 不建议优先跟进

- ...

## 采集备注

- 页面状态、是否遇到反爬、是否有条目需二次核验。
```

**Style rules:**
- 全部页 and 中标页 are separate top-level sections, not merged
- Each item uses concise bullet style (参考测试版), not verbose多段罗列
- Favor 8-15 high-signal items total over exhaustive copying
- For 中标页 items where original post time is >12h but 中标确认 is within 12h: include them and note the original post time

## ⚠️ Image Extraction: Critical Rules

**This is the #1 source of bugs. Follow these rules exactly.**

1. **Each image URL has its own unique OSS signature.** The signature is tied to the specific object path + expiration. Two different images CANNOT share the same signature.

2. **Always extract `img.src` directly from the DOM** for each individual post. Use the container-level query pattern from Step 2.

3. **NEVER copy-paste a signature from one image URL to another.** This will cause 403 errors.

4. **After writing the file, verify signature uniqueness:**
   ```bash
   rg -o 'Signature=[^&)]+' <output_file> | sort | uniq -c | sort -rn
   ```
   Every signature must appear exactly **once**. If any count > 1, the file is broken — re-extract and rewrite.

5. **Prefer embedding the OSS signed URL directly** from `img.src`. These URLs have an expiration but typically last long enough for the digest to be useful. If a URL fails later, the note still has the text content.

## Common Pitfalls

| 错误 | 后果 | 正确做法 |
|------|------|----------|
| 复制签名到不同图片 | 图片 403 不显示 | 每个图片从 DOM 独立提取 `img.src` |
| 只采集一个页面 | 中标页内容缺失 | 全部页 + 中标页两个 URL 都要访问 |
| 不滚动直接提取 | 只抓到首屏帖子 | 每页滚动 2-4 次加载全部内容后再提取 |
| 全部页和中标页混排 | 结构混乱，时间口径不清 | 严格分两个 section，标注不同过滤口径 |
| 图片链接不验证 | 看似有图实则全部挂掉 | 写完文件后跑 `rg` 签名唯一性校验 |
| 用 in-app Browser 而非 Chrome | 无登录态，页面打不开 | 始终用 Chrome 插件 (`agent.browsers.get("extension")`) |

## Final Checklist

Before finishing:

- [ ] 全部页 and 中标页 both visited and scrolled
- [ ] 12h time window correctly applied per page's respective filter rule
- [ ] Images extracted from DOM with unique signatures — verified via `rg` check
- [ ] File written to Obsidian folder, absolute path confirmed
- [ ] No signature reuse across images
- [ ] Risk items flagged, external claims marked `需二次核验`
- [ ] If no qualifying items found, still write a short note with collection time + page status
