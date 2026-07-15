import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Codicon } from '@/components/ui/codicon'

type ContextTab = 'files' | 'outputs' | 'web'

interface TaskContextRailProps {
  cwd: string | null
  onOpenArtifacts: () => void
  onOpenSkills: () => void
  title: string
}

const TABS: { id: ContextTab; label: string }[] = [
  { id: 'files', label: '文件' },
  { id: 'web', label: '网页' },
  { id: 'outputs', label: '产出' }
]

export function TaskContextRail({ cwd, onOpenArtifacts, onOpenSkills, title }: TaskContextRailProps) {
  const [tab, setTab] = useState<ContextTab>('files')

  return (
    <aside className="task-context-rail" aria-label="任务上下文">
      <div className="task-context-rail__heading">
        <div>
          <span>任务上下文</span>
          <small>{title}</small>
        </div>
        <Codicon name="more" size="1rem" />
      </div>

      <div className="task-context-rail__tabs" role="tablist">
        {TABS.map(item => (
          <button
            aria-selected={tab === item.id}
            key={item.id}
            onClick={() => setTab(item.id)}
            role="tab"
            type="button"
          >
            {item.label}
          </button>
        ))}
      </div>

      {tab === 'files' && (
        <section className="task-context-rail__card">
          <span className="task-context-rail__card-icon">
            <Codicon name="folder-opened" size="1rem" />
          </span>
          <div>
            <strong>当前项目</strong>
            <p>{cwd || '本次对话暂未绑定本地项目'}</p>
          </div>
        </section>
      )}

      {tab === 'web' && (
        <section className="task-context-rail__card">
          <span className="task-context-rail__card-icon">
            <Codicon name="globe" size="1rem" />
          </span>
          <div>
            <strong>浏览器上下文</strong>
            <p>任务中打开的网页会在这里保留，方便引用和继续浏览。</p>
          </div>
        </section>
      )}

      {tab === 'outputs' && (
        <section className="task-context-rail__card">
          <span className="task-context-rail__card-icon">
            <Codicon name="files" size="1rem" />
          </span>
          <div>
            <strong>任务产出</strong>
            <p>查看此任务已生成的文档、图片、视频和其他文件。</p>
          </div>
          <Button onClick={onOpenArtifacts} size="xs" variant="outline">
            查看
          </Button>
        </section>
      )}

      <section className="task-context-rail__agents">
        <div className="task-context-rail__section-title">协作角色</div>
        <div className="task-context-rail__agent-row">
          <span className="task-context-rail__agent-avatar">
            <Codicon name="hubot" size="1rem" />
          </span>
          <span className="min-w-0 flex-1">
            <strong>Hermes</strong>
            <small>统筹任务与调用能力</small>
          </span>
          <span className="task-context-rail__status">就绪</span>
        </div>
      </section>

      <button className="task-context-rail__skills" onClick={onOpenSkills} type="button">
        查看本任务已用能力
        <Codicon name="chevron-right" size="0.875rem" />
      </button>
    </aside>
  )
}
