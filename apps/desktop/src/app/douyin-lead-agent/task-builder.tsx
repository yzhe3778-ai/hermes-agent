import type { CreateCollectionJobInput, DouyinLeadConfig, ResearchMode, ResearchProject } from '@hermes/shared'
import { useEffect, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

interface TaskBuilderProps {
  config: DouyinLeadConfig
  onCreate: (input: CreateCollectionJobInput) => Promise<unknown> | unknown
  pending: boolean
  researchProject?: ResearchProject | null
}

type CollectionMode = 'keyword_search' | 'video_comments'

function normalizedList(value: string): string[] {
  return value
    .split(/[\n,，]/)
    .map(item => item.trim().replace(/\s+/g, ' '))
    .filter(Boolean)
}

function uniqueList(items: string[]): string[] {
  const seen = new Set<string>()

  return items.filter(item => {
    const key = item.toLocaleLowerCase('zh-CN')

    if (seen.has(key)) {
      return false
    }

    seen.add(key)

    return true
  })
}

function boundedNumber(value: string, max: number): number {
  const parsed = Number.parseInt(value, 10)

  if (!Number.isFinite(parsed)) {
    return 1
  }

  return Math.min(max, Math.max(1, parsed))
}

function boundedInput(value: string, max: number): string {
  if (value === '') {
    return value
  }

  return String(boundedNumber(value, max))
}

function isDouyinVideoUrl(value: string): boolean {
  try {
    const url = new URL(value.trim())
    const host = url.hostname.toLocaleLowerCase('en-US')

    if (url.protocol !== 'https:' || url.username || url.password) {
      return false
    }

    if (host === 'v.douyin.com') {
      return Boolean(url.pathname.replaceAll('/', ''))
    }

    return (
      ['douyin.com', 'www.douyin.com', 'iesdouyin.com', 'www.iesdouyin.com'].includes(host) &&
      /^\/(?:share\/)?video\/\d+\/?$/.test(url.pathname)
    )
  } catch {
    return false
  }
}

export function TaskBuilder({ config, onCreate, pending, researchProject = null }: TaskBuilderProps) {
  const poc = !config.commercialUseAuthorized
  const maxWorks = poc ? config.pocLimits.works : 100
  const maxComments = poc ? config.pocLimits.commentsPerWork : 1_000
  const [mode, setMode] = useState<CollectionMode>('keyword_search')
  const [researchMode, setResearchMode] = useState<ResearchMode>('collect_and_analyze')
  const [keywordsText, setKeywordsText] = useState('')
  const [excludedText, setExcludedText] = useState('')
  const [videoUrl, setVideoUrl] = useState('')
  const [worksLimit, setWorksLimit] = useState(String(Math.min(3, maxWorks)))
  const [commentsPerWork, setCommentsPerWork] = useState(String(Math.min(20, maxComments)))
  const [targetAudience, setTargetAudience] = useState('')
  const [language, setLanguage] = useState('zh-CN')
  const [replyTone, setReplyTone] = useState('helpful')
  const [validationError, setValidationError] = useState('')

  useEffect(() => {
    setWorksLimit(current => String(boundedNumber(current, maxWorks)))
    setCommentsPerWork(current => String(boundedNumber(current, maxComments)))
  }, [maxComments, maxWorks])

  useEffect(() => {
    if (!researchProject) return
    setMode('keyword_search')
    setKeywordsText(researchProject.keywords.join('\n'))
    setExcludedText(researchProject.excludedKeywords.join('\n'))
    setWorksLimit(String(researchProject.worksLimit))
    setCommentsPerWork(String(researchProject.commentsPerWork))
    setTargetAudience(researchProject.targetAudience)
  }, [researchProject])

  const limitNote = (() => {
    if (mode === 'video_comments') {
      return poc
        ? `指定 1 个公开视频，内部 POC 最多采集 ${maxComments} 条评论。`
        : `指定 1 个公开视频，本次最多采集 ${maxComments} 条评论。`
    }

    return poc
      ? `内部 POC 上限：${maxWorks} 个作品，每个作品 ${maxComments} 条评论。`
      : `商业授权已记录，本次最多 ${maxWorks} 个作品，每个作品 ${maxComments} 条评论。`
  })()

  const submit = async () => {
    if (mode === 'video_comments') {
      const normalizedVideoUrl = videoUrl.trim()

      if (!isDouyinVideoUrl(normalizedVideoUrl)) {
        setValidationError('请输入有效的抖音视频链接。')

        return
      }

      setValidationError('')

      try {
        await onCreate({
          kind: 'video_comments',
          query: {
            commentsPerWork: boundedNumber(commentsPerWork, maxComments),
            language,
            poc,
            replyTone,
            researchMode,
            researchProjectId: researchProject?.id,
            targetAudience: targetAudience.trim().replace(/\s+/g, ' '),
            videoUrl: normalizedVideoUrl,
            worksLimit: 1
          }
        })
      } catch {
        // The workspace mutation owns transport errors and renders the safe API message.
      }

      return
    }

    const keywords = normalizedList(keywordsText)

    if (keywords.length === 0) {
      setValidationError('至少输入一个搜索关键词。')

      return
    }

    if (uniqueList(keywords).length !== keywords.length) {
      setValidationError('关键词去重后仍有重复，请删除重复项。')

      return
    }

    if (keywords.length > 10) {
      setValidationError('搜索关键词最多 10 个。')

      return
    }

    setValidationError('')

    try {
      await onCreate({
        kind: 'keyword_search',
        query: {
          commentsPerWork: boundedNumber(commentsPerWork, maxComments),
          excludedKeywords: uniqueList(normalizedList(excludedText)),
          keywords,
          language,
          poc,
          replyTone,
          researchMode,
          researchProjectId: researchProject?.id,
          targetAudience: targetAudience.trim().replace(/\s+/g, ' '),
          worksLimit: boundedNumber(worksLimit, maxWorks)
        }
      })
    } catch {
      // The workspace mutation owns transport errors and renders the safe API message.
    }
  }

  return (
    <section className="rounded-xl border border-(--ui-stroke-tertiary) bg-(--ui-card-background) p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-(--ui-text-primary)">
            <Codicon className="text-(--ui-text-tertiary)" name="filter" />
            新建采集任务
          </h2>
          <p className="mt-1 text-xs leading-5 text-(--ui-text-secondary)">{limitNote}</p>
        </div>
        <span className="rounded-[3px] bg-amber-500/10 px-1.5 py-0.5 text-[0.65rem] font-medium text-amber-600 dark:text-amber-300">
          {poc ? 'POC 模式' : '商业授权'}
        </span>
      </div>

      <div className="mt-4 grid gap-2">
        {researchProject ? <p className="text-xs text-primary">当前研究项目：{researchProject.name}。关键词与采样口径已锁定。</p> : null}
        <p className="text-xs font-medium text-(--ui-text-secondary)">研究模式</p>
        <div
          aria-label="研究模式"
          className="flex w-fit gap-1 rounded-md bg-(--ui-surface-secondary) p-1"
          role="group"
        >
          <Button
            aria-pressed={researchMode === 'collect_and_analyze'}
            onClick={() => setResearchMode('collect_and_analyze')}
            size="xs"
            variant={researchMode === 'collect_and_analyze' ? 'secondary' : 'text'}
          >
            采集并分析
          </Button>
          <Button
            aria-pressed={researchMode === 'collect_only'}
            onClick={() => setResearchMode('collect_only')}
            size="xs"
            variant={researchMode === 'collect_only' ? 'secondary' : 'text'}
          >
            只采集
          </Button>
        </div>
        <p className="text-xs leading-5 text-(--ui-text-tertiary)">
          {researchMode === 'collect_and_analyze'
            ? '创建并开始后，采集成功会自动进入本地分析批次；不会自动发送回复。'
            : '只采集公开证据。任务停在“已采集”，需要你手动开始分析。'}
        </p>
      </div>

      <div
        aria-label="采集方式"
        className="mt-4 flex w-fit gap-1 rounded-md bg-(--ui-surface-secondary) p-1"
        role="group"
      >
        <Button
          aria-pressed={mode === 'keyword_search'}
          onClick={() => {
            setMode('keyword_search')
            setValidationError('')
          }}
          size="xs"
          variant={mode === 'keyword_search' ? 'secondary' : 'text'}
        >
          关键词搜索
        </Button>
        <Button
          aria-pressed={mode === 'video_comments'}
          onClick={() => {
            setMode('video_comments')
            setValidationError('')
          }}
          size="xs"
          variant={mode === 'video_comments' ? 'secondary' : 'text'}
        >
          指定视频
        </Button>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-12">
        {mode === 'keyword_search' ? (
          <>
            <div className="grid gap-1.5 lg:col-span-7">
              <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-keywords">
                搜索关键词
              </label>
              <Textarea
                aria-invalid={Boolean(validationError)}
                id="douyin-lead-keywords"
                onChange={event => setKeywordsText(event.target.value)}
                placeholder="每行一个，例如：木门 装修"
                rows={3}
                value={keywordsText}
              />
              <p className="text-[0.68rem] leading-4 text-(--ui-text-tertiary)">支持换行、中文逗号或英文逗号分隔。</p>
            </div>

            <div className="grid gap-1.5 lg:col-span-5">
              <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-excluded">
                排除词
              </label>
              <Textarea
                id="douyin-lead-excluded"
                onChange={event => setExcludedText(event.target.value)}
                placeholder="例如：招聘、加盟、课程"
                rows={3}
                value={excludedText}
              />
              <p className="text-[0.68rem] leading-4 text-(--ui-text-tertiary)">用于过滤明显不相关的作品和评论。</p>
            </div>

            <div className="grid gap-1.5 lg:col-span-3">
              <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-works-limit">
                作品上限
              </label>
              <Input
                id="douyin-lead-works-limit"
                inputMode="numeric"
                max={maxWorks}
                min={1}
                onChange={event => setWorksLimit(boundedInput(event.target.value, maxWorks))}
                type="number"
                value={worksLimit}
              />
            </div>
          </>
        ) : (
          <div className="grid gap-1.5 lg:col-span-9">
            <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-video-url">
              抖音视频链接
            </label>
            <Input
              aria-invalid={Boolean(validationError)}
              id="douyin-lead-video-url"
              onChange={event => setVideoUrl(event.target.value)}
              placeholder="https://www.douyin.com/video/xxxxxxxxxxxxxxxxxxx"
              value={videoUrl}
            />
            <p className="text-[0.68rem] leading-4 text-(--ui-text-tertiary)">
              支持抖音视频页链接和 v.douyin.com 短链接。
            </p>
          </div>
        )}

        <div className="grid gap-1.5 lg:col-span-3">
          <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-comments-limit">
            {mode === 'video_comments' ? '评论上限' : '每个作品评论上限'}
          </label>
          <Input
            id="douyin-lead-comments-limit"
            inputMode="numeric"
            max={maxComments}
            min={1}
            onChange={event => setCommentsPerWork(boundedInput(event.target.value, maxComments))}
            type="number"
            value={commentsPerWork}
          />
        </div>

        <div className="grid gap-1.5 lg:col-span-3">
          <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-language">
            回复语言
          </label>
          <Select onValueChange={setLanguage} value={language}>
            <SelectTrigger id="douyin-lead-language">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="zh-CN">简体中文</SelectItem>
              <SelectItem value="zh-Hant">繁体中文</SelectItem>
              <SelectItem value="en">English</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="grid gap-1.5 lg:col-span-3">
          <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-tone">
            回复语气
          </label>
          <Select onValueChange={setReplyTone} value={replyTone}>
            <SelectTrigger id="douyin-lead-tone">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="helpful">自然、有帮助</SelectItem>
              <SelectItem value="professional">专业、克制</SelectItem>
              <SelectItem value="warm">温和、真诚</SelectItem>
            </SelectContent>
          </Select>
        </div>

        <div className="grid gap-1.5 lg:col-span-12">
          <label className="text-xs font-medium text-(--ui-text-secondary)" htmlFor="douyin-lead-audience">
            目标用户画像
          </label>
          <Input
            id="douyin-lead-audience"
            onChange={event => setTargetAudience(event.target.value)}
            placeholder="例如：正在装修并主动询问产品方案的公开评论用户"
            value={targetAudience}
          />
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-(--ui-stroke-tertiary) pt-4">
        <div
          aria-live="polite"
          className="min-h-4 text-xs text-destructive"
          role={validationError ? 'alert' : undefined}
        >
          {validationError}
        </div>
        <Button disabled={pending} onClick={() => void submit()} size="sm">
          <Codicon name={pending ? 'loading' : 'add'} spinning={pending} />
          {pending ? '正在创建…' : '创建采集任务'}
        </Button>
      </div>
    </section>
  )
}
