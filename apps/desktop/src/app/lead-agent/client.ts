const LEAD_AGENT_API = '/api/capabilities/lead-agent'

export type LeadResearchStrategy = 'api' | 'browser' | 'hybrid'

export interface LeadBrief {
  city: string
  company_size: string
  export_markets: string[]
  industry: string
  needs_review: boolean
  offer_name: string
  offer_price_cny: number
  original_prompt: string
  sendable_target_count?: number
  target_count: number
}

export interface LeadArtifact {
  output_path: string
  queue_ready: number
  rows: number
}

export interface LeadJob {
  approved: boolean
  approved_company_names: string[]
  approval_scope?: {
    approved_count: number
    mode: 'complete' | 'partial'
    quality_passed: boolean
    remaining_gap: number
    sendable_target_count: number
  }
  artifact: LeadArtifact | null
  created_at: string
  data_quality?: {
    blocking_issues: string[]
    duplicate_company_count: number
    missing_source_count: number
    passed: boolean
    public_business_email_count: number
    queue_ready_count: number
    required_queue_ready_count?: number
    rows: number
    strict_ready_count?: number
    target_count: number
  }
  dataset_path: string
  feishu: {
    failed: number
    last_sync_at?: string
    synced: number
  }
  id: string
  outreach_summary?: {
    approved_count: number
    bounced_count: number
    last_event_at?: string
    opted_out_count: number
    replied_count: number
    sent_count: number
  }
  parsed: LeadBrief
  prompt: string
  queue_companies?: string[]
  research_strategy?: LeadResearchStrategy
  research?: {
    last_event?: string
    last_message?: string
    retrospective?: {
      candidate_actual: number
      candidate_target: number
      failure_codes: string[]
      passed: boolean
      sendable_actual: number
      sendable_target: number
      strict_ready_actual: number
    }
  }
  reply_cron?: {
    cron_job_id: string
    enabled: boolean
    name: string
    recorded_at: string
    schedule: string
  }
  status: string
  updated_at: string
}

export interface LeadAgentConfig {
  cron: { note: string; provider: string; ready: boolean }
  feishu: {
    missing: string[]
    mode: 'hermes_lark_cli' | 'open_api' | 'unconfigured'
    note: string
    ready: boolean
    target?: null | { base_title: string; required_field_count: number; table_name: string }
  }
  gmail: { mode: string; note: string; ready: boolean }
  knowledge: { count: number; ready: boolean }
  project_root: string
  search: { api_ready?: boolean; note: string; provider: string; ready: boolean }
  service_url: string
}

export interface KnowledgeFile {
  absolute_path: string
  bytes: number
  exists: boolean
  path: string
}

export interface LeadReviewQueueItem {
  approved: boolean
  body: string
  company_name: string
  contact_route: string
  email: string
  email_kind: string
  email_warning: string
  evidence_url: string
  evidence_urls: string[]
  export_evidence: string
  mx_status: string
  public_listing: string
  scale_evidence: string
  sent: boolean
  subject: string
}

export class LeadAgentApiError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message)
  }
}

interface ApiRequestInit {
  body?: string
  method?: string
}

async function api<T>(path: string, init?: ApiRequestInit): Promise<T> {
  const bridge = typeof window === 'undefined' ? null : window.hermesDesktop

  if (!bridge?.api) {
    throw new LeadAgentApiError('Hermes Desktop API bridge 不可用，请在 Hermes Desktop 中打开本页。', 0)
  }

  const payload = (await bridge.api<T & { error?: string }>({
    path: `${LEAD_AGENT_API}${path}`,
    ...(init?.method ? { method: init.method } : {}),
    ...(init?.body !== undefined ? { body: init.body } : {})
  })) as T & { error?: string }

  return payload
}

export const leadAgentClient = {
  approveJob: (jobId: string, companyNames: string[]) =>
    api<LeadJob>(`/jobs/${encodeURIComponent(jobId)}/approve`, {
      method: 'POST',
      body: JSON.stringify({ approved_by: '当前 Hermes 用户', company_names: companyNames, confirmed: true })
    }),
  attachDataset: (jobId: string, datasetPath: string) =>
    api<LeadJob>(`/jobs/${encodeURIComponent(jobId)}/attach-dataset`, {
      method: 'POST',
      body: JSON.stringify({ dataset_path: datasetPath })
    }),
  createJob: (prompt: string, researchStrategy: LeadResearchStrategy) =>
    api<LeadJob>('/jobs', { method: 'POST', body: JSON.stringify({ prompt, research_strategy: researchStrategy }) }),
  getAgentPrompt: (jobId: string) =>
    api<{ destination_csv: string; job_id: string; prompt: string }>(`/jobs/${encodeURIComponent(jobId)}/agent-prompt`),
  getConfig: () => api<LeadAgentConfig>('/config'),
  getFeishuAgentPrompt: (jobId: string) =>
    api<{ job_id: string; prompt: string }>(`/jobs/${encodeURIComponent(jobId)}/feishu-agent-prompt`),
  getKnowledge: () => api<{ files: KnowledgeFile[] }>('/knowledge'),
  getReviewQueue: (jobId: string) =>
    api<{ approved_count: number; count: number; items: LeadReviewQueueItem[]; sent_count: number }>(
      `/jobs/${encodeURIComponent(jobId)}/review-queue`
    ),
  listJobs: () => api<{ jobs: LeadJob[] }>('/jobs'),
  queueResearch: (jobId: string) =>
    api<LeadJob>(`/jobs/${encodeURIComponent(jobId)}/start-research`, { method: 'POST', body: '{}' }),
  recordResearchEvent: (jobId: string, eventType: 'failed', detail: string) =>
    api<LeadJob>(`/jobs/${encodeURIComponent(jobId)}/research-events`, {
      method: 'POST',
      body: JSON.stringify({ detail, event_type: eventType })
    }),
  recordReplyCron: (jobId: string, cron: { cron_job_id: string; enabled: boolean; name: string; schedule: string }) =>
    api<LeadJob>(`/jobs/${encodeURIComponent(jobId)}/reply-cron`, {
      method: 'POST',
      body: JSON.stringify(cron)
    }),
  syncFeishu: (jobId: string) =>
    api<{ failed: number; failures?: { company: string; error: string }[]; synced: number }>(
      `/jobs/${encodeURIComponent(jobId)}/feishu-sync`,
      { method: 'POST', body: '{}' }
    )
}
