import type * as React from 'react'

import { Codicon } from '@/components/ui/codicon'
import { cn } from '@/lib/utils'

import { useRouteEnumParam } from '../hooks/use-route-enum-param'
import type { SetStatusbarItemGroup } from '../shell/statusbar-controls'

import { type BenchmarkAccountsClient, BenchmarkAccountsPage } from './benchmark-accounts'
import { douyinLeadClient } from './client'
import { CommentInsights } from './comment-insights'
import { type DemandRadarClient, DemandRadarPage } from './demand-radar'
import { LeadGenFlow } from './lead-gen-flow'
import { DOUYIN_LEAD_PROFILE_ID } from './profile'
import { type ReplyReviewClient, ReplyReviewPage } from './reply-review-page'
import { ReportExportPage } from './report-export'
import { TaskCenter, type TaskCenterClient } from './task-center'
import { DOUYIN_WORKSPACE_VIEWS, type DouyinWorkspaceView, WorkspaceNav } from './workspace-nav'

export type DouyinLeadWorkspaceClient = TaskCenterClient &
  BenchmarkAccountsClient &
  DemandRadarClient &
  ReplyReviewClient &
  React.ComponentProps<typeof CommentInsights>['client'] &
  React.ComponentProps<typeof ReportExportPage>['client'] &
  React.ComponentProps<typeof LeadGenFlow>['client']

export interface LaunchDouyinLeadAgentRequest {
  cwd: string
  keepSessionActive?: boolean
  presentation?: 'current' | 'window'
  preserveWorkspace?: boolean
  profileId: string
  prompt: string
}

interface DouyinLeadAgentViewProps extends React.ComponentProps<'section'> {
  client?: DouyinLeadWorkspaceClient
  cwd: string
  ensureProfile?: () => Promise<{ created: boolean; profileId: string }>
  onLaunchAgent: (request: LaunchDouyinLeadAgentRequest) => Promise<boolean>
  setStatusbarItemGroup?: SetStatusbarItemGroup
}

export function DouyinLeadAgentView({
  className,
  client = douyinLeadClient,
  cwd,
  ensureProfile,
  onLaunchAgent,
  setStatusbarItemGroup: _setStatusbarItemGroup,
  ...props
}: DouyinLeadAgentViewProps) {
  const [activeView, setActiveView] = useRouteEnumParam<DouyinWorkspaceView>('view', DOUYIN_WORKSPACE_VIEWS, 'tasks')

  return (
    <section
      className={cn(
        'flex h-full min-h-0 flex-col overflow-hidden bg-(--ui-chat-surface-background) text-(--ui-text-primary)',
        className
      )}
      {...props}
    >
      <header className="shrink-0 border-b border-(--ui-stroke-tertiary)">
        <div className="flex flex-wrap items-start justify-between gap-3 px-5 py-4 sm:px-6 sm:py-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-lg font-semibold">
              <Codicon className="text-(--ui-text-tertiary)" name="comment-discussion" />
              <h1>抖音需求研究工作台</h1>
            </div>
            <p className="mt-1 max-w-3xl text-sm leading-5 text-(--ui-text-secondary)">
              以公开证据和真实运行状态为基础，逐步完成采集、分析、人工复核与安全回复。
            </p>
          </div>
        </div>
        <WorkspaceNav activeView={activeView} onViewChange={setActiveView} />
      </header>

      {activeView === 'tasks' ? (
        <TaskCenter client={client} cwd={cwd} ensureProfile={ensureProfile} onLaunchAgent={onLaunchAgent} />
      ) : activeView === 'comments' ? (
        <CommentInsights client={client} />
      ) : activeView === 'benchmarks' ? (
        <BenchmarkAccountsPage client={client} />
      ) : activeView === 'radar' ? (
        <DemandRadarPage client={client} />
      ) : activeView === 'replies' ? (
        <ReplyReviewPage client={client} />
      ) : activeView === 'reports' ? (
        <ReportExportPage client={client} />
      ) : activeView === 'lead-gen' ? (
        <LeadGenFlow
          client={client}
          cwd={cwd}
          onLaunchAgent={onLaunchAgent}
          onOpenCommentHandoff={() => setActiveView('replies')}
        />
      ) : null}
    </section>
  )
}

export { DOUYIN_LEAD_PROFILE_ID }
export { resolveHealthRefetchInterval } from './task-center'
