const SAFE_BUSINESS_ID = /^[A-Za-z0-9_-]{1,200}$/
const SENSITIVE_TEXT = /authorization|bearer|cookie|document\.cookie|localstorage|sessionstorage|token/gi
const STORE_BRAIN_ANALYSIS_SKILL = 'ai-store-brain:ai-store-brain-analysis'

function businessId(value: string, label: string): string {
  if (!SAFE_BUSINESS_ID.test(value)) {
    throw new Error(`${label} 格式不安全，未启动 Agent。`)
  }

  return value
}

function businessText(value: string): string {
  return Array.from(value, character => {
    const code = character.charCodeAt(0)

    return code <= 31 || code === 127 ? ' ' : character
  })
    .join('')
    .replace(SENSITIVE_TEXT, '[敏感样式已移除]')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 160)
}

export function buildStoreBrainAgentPrompt(input: { tabLabel: string }): string {
  const tabLabel = businessText(input.tabLabel)

  return `请先加载 ${STORE_BRAIN_ANALYSIS_SKILL} skill，再读取 AI 店脑已同步的脱敏业务数据。当前工作区是“${tabLabel}”。先说明数据区间、数据新鲜度、缺失权限和证据 ID，再给出最多 3 个优先动作。不要读取或索要 Cookie、Token、LocalStorage 或原始 DOM；不要执行任何抖音来客写入。`
}

export function buildPeerDiscoveryPrompt(input: {
  priceFen: number
  productId: string
  storeId: string
  title: string
}): string {
  const productId = businessId(input.productId, '商品 ID')
  const storeId = businessId(input.storeId, '门店 ID')
  const priceFen = Number.isSafeInteger(input.priceFen) && input.priceFen >= 0 ? input.priceFen : 0
  const title = businessText(input.title)

  return `请先加载 ${STORE_BRAIN_ANALYSIS_SKILL} skill，并执行其中“公开同行发现”流程。目标商品 ID：${productId}；标题：${JSON.stringify(title)}；当前价格：${priceFen} 分；门店 ID：${storeId}。只用 web_search 查找公开 HTTPS 页面，选择 2—5 个可比样本，通过 hermes ai-store-brain peer-import 导入本地样本库。不要进入抖音来客商家后台，不要使用 Cookie/Token/原始 DOM，不要下载同行图片或复制大段原文，不要执行任何平台写入。完成后报告来源 URL 和导入数量。`
}
