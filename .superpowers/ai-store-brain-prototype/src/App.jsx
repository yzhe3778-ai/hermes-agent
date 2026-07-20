import { useEffect, useMemo, useState } from 'react';
import '@vscode/codicons/dist/codicon.css';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { actionItems, navItems, peers, products, sessions } from './data.js';

const tabs = [
  ['overview', '经营总览'],
  ['diagnosis', '商品诊断'],
  ['benchmark', '同行对标'],
  ['optimize', '优化方案'],
  ['patrol', '巡店与审批'],
];

const trend = [
  { day: '7.14', value: 9860 },
  { day: '7.15', value: 10340 },
  { day: '7.16', value: 10120 },
  { day: '7.17', value: 11680 },
  { day: '7.18', value: 10780 },
  { day: '7.19', value: 11960 },
  { day: '7.20', value: 12680 },
];

function Icon({ name, className = '' }) {
  return <i aria-hidden="true" className={`codicon codicon-${name} ${className}`} />;
}

function Button({ children, icon, kind = 'secondary', className = '', ...props }) {
  return (
    <button className={`button button-${kind} ${className}`} {...props}>
      {icon ? <Icon name={icon} /> : null}
      <span>{children}</span>
    </button>
  );
}

function Badge({ children, tone = 'neutral' }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

function Metric({ label, value, change, negative = false, suffix }) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      <div className={`metric-change ${negative ? 'negative' : ''}`}>
        较昨日 {change} {suffix}
      </div>
    </div>
  );
}

function Modal({ title, children, onClose, width = '640px', footer }) {
  useEffect(() => {
    const closeOnEscape = event => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [onClose]);

  return (
    <div className="overlay" role="presentation" onMouseDown={event => event.target === event.currentTarget && onClose()}>
      <section className="modal" style={{ width }} role="dialog" aria-modal="true" aria-label={title}>
        <header className="modal-header">
          <div>
            <h2>{title}</h2>
          </div>
          <button className="icon-button" aria-label="关闭" onClick={onClose}>
            <Icon name="close" />
          </button>
        </header>
        <div className="modal-body">{children}</div>
        {footer ? <footer className="modal-footer">{footer}</footer> : null}
      </section>
    </div>
  );
}

function Drawer({ title, children, onClose, footer }) {
  useEffect(() => {
    const closeOnEscape = event => event.key === 'Escape' && onClose();
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [onClose]);

  return (
    <div className="overlay drawer-overlay" role="presentation" onMouseDown={event => event.target === event.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={title}>
        <header className="modal-header">
          <h2>{title}</h2>
          <button className="icon-button" aria-label="关闭" onClick={onClose}>
            <Icon name="close" />
          </button>
        </header>
        <div className="drawer-body">{children}</div>
        {footer ? <footer className="drawer-footer">{footer}</footer> : null}
      </aside>
    </div>
  );
}

function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="window-controls" aria-hidden="true">
        <span />
        <span />
        <span />
        <Icon name="layout-sidebar-left" />
      </div>
      <nav className="main-nav" aria-label="Hermes 导航">
        {navItems.map(([id, icon, label]) => (
          <button key={id} className={`main-nav-item ${id === 'store-brain' ? 'active' : ''}`}>
            <Icon name={icon} />
            <span>{label}</span>
          </button>
        ))}
      </nav>
      <div className="sidebar-divider" />
      <div className="session-search">
        <Icon name="search" />
        <span>Search sessions...</span>
      </div>
      <div className="sidebar-label">PINNED</div>
      <div className="sidebar-hint"><Icon name="pin" /> Shift-click a chat to pin</div>
      <div className="sidebar-label sessions-label">SESSIONS <span>9</span></div>
      <div className="session-list">
        {sessions.map((session, index) => (
          <button key={session} className="session-row" title={session}>
            <span className="session-dot" />
            <span>{session}</span>
            {index === 0 ? <Icon name="circle-filled" className="session-live" /> : null}
          </button>
        ))}
      </div>
      <div className="profile-strip">
        <Icon name="home" />
        {['B', 'C', 'D', 'P', 'R', 'E', 'F'].map((letter, index) => (
          <span key={letter} className={`profile-chip profile-${index}`}>{letter}</span>
        ))}
        <Icon name="ellipsis" />
      </div>
    </aside>
  );
}

function Header({ connected, syncing, onConnect, onSync, onOpenAgent }) {
  return (
    <>
      <header className="app-header">
        <div>
          <div className="title-line">
            <Icon name="lightbulb" />
            <h1>AI 店脑</h1>
            <Badge tone="neutral">内测</Badge>
          </div>
          <p>读懂经营数据，发现增长机会，生成可审核的商品优化方案。</p>
        </div>
        <div className="header-actions">
          <Button icon="refresh" onClick={onSync} disabled={syncing}>{syncing ? '同步中…' : '刷新'}</Button>
          <Button icon="account" kind={connected ? 'secondary' : 'warning'} onClick={onConnect}>
            {connected ? '抖音来客已连接' : '连接抖音来客'}
          </Button>
          <Button icon="hubot" kind="primary" onClick={onOpenAgent}>打开 Agent</Button>
        </div>
      </header>
    </>
  );
}

function TabBar({ active, onChange, approvalCount }) {
  return (
    <nav className="tabs" aria-label="AI 店脑功能">
      {tabs.map(([id, label]) => (
        <button key={id} className={active === id ? 'active' : ''} onClick={() => onChange(id)}>
          {label}
          {id === 'patrol' && approvalCount > 0 ? <span className="tab-count">{approvalCount}</span> : null}
        </button>
      ))}
    </nav>
  );
}

function StoreUtilityBar({ connected, onConnect, onSync, syncing }) {
  return (
    <div className="utility-bar">
      <button className="store-selector">
        <span>门店/账号：</span>
        <strong>示例火锅（抖音来客）</strong>
        <Icon name="chevron-down" />
      </button>
      <span className={`connection-pill ${connected ? 'connected' : 'disconnected'}`}>
        <span className="status-dot" />
        {connected ? '登录有效 · 数据可同步' : '未连接 · 数据已锁定'}
      </span>
      <span className="last-sync">最后同步：{connected ? '2026-07-20 08:52' : '—'}</span>
      <div className="utility-spacer" />
      {connected ? (
        <Button icon="sync" onClick={onSync} disabled={syncing}>{syncing ? '正在同步' : '立即同步'}</Button>
      ) : (
        <Button icon="sign-in" kind="primary" onClick={onConnect}>连接抖音来客</Button>
      )}
    </div>
  );
}

function ConnectionGate({ onConnect }) {
  return (
    <div className="connection-gate">
      <div className="gate-icon"><Icon name="lock" /></div>
      <h2>连接抖音来客后查看经营数据</h2>
      <p>AI 店脑使用 Hermes 专用浏览器会话读取你的商品和经营数据。登录信息只保存在本机。</p>
      <div className="gate-points">
        <span><Icon name="shield" /> 专用持久化会话</span>
        <span><Icon name="eye" /> 默认只读同步</span>
        <span><Icon name="verified" /> 外部修改必须审批</span>
      </div>
      <Button icon="sign-in" kind="primary" onClick={onConnect}>连接抖音来客</Button>
    </div>
  );
}

function Overview({ onTab, onEvidence, onReport, approvalCount }) {
  return (
    <div className="page-stack">
      <section className="overview-row">
        <div className="metrics-panel">
          <div className="section-kicker">今日（2026-07-20）经营概览 <Icon name="info" /></div>
          <div className="metrics-grid">
            <Metric label="营业额" value="¥12,680" change="+18.6%" />
            <Metric label="毛利额" value="¥4,612" change="+15.2%" />
            <Metric label="转化率" value="2.6%" change="-1.2pp" negative />
            <Metric label="客单价" value="¥110.16" change="+5.6%" />
            <div className="trend-cell">
              <div className="metric-label">近 7 天营业额趋势</div>
              <ResponsiveContainer width="100%" height={72}>
                <AreaChart data={trend} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
                  <defs>
                    <linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#d86a12" stopOpacity={0.18} />
                      <stop offset="100%" stopColor="#d86a12" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <XAxis dataKey="day" hide />
                  <YAxis hide domain={['dataMin - 500', 'dataMax + 500']} />
                  <Tooltip formatter={value => [`¥${value.toLocaleString()}`, '营业额']} labelFormatter={label => `2026-${label}`} />
                  <Area isAnimationActive={false} type="monotone" dataKey="value" stroke="#d86a12" strokeWidth={2} fill="url(#trendFill)" dot={{ r: 2.5, fill: '#fff', stroke: '#d86a12' }} />
                </AreaChart>
              </ResponsiveContainer>
              <div className="trend-summary">周环比 <strong>+12.8%</strong></div>
            </div>
          </div>
        </div>
        <button className="approval-summary" onClick={() => onTab('patrol')}>
          <div><Icon name="bell" /> <strong>{approvalCount} 个方案待审批</strong></div>
          <span>来自今日巡店计划</span>
          <em>前往审批 <Icon name="chevron-right" /></em>
        </button>
      </section>

      <section className="recommendation-panel">
        <div className="recommendation-heading"><Icon name="star-full" /> 今日最值得做 <span>AI 推荐</span></div>
        <div className="recommendation-content">
          <img src="/assets/double-beef-hotpot.png" alt="招牌牛肉双人套餐" />
          <div className="recommendation-product">
            <div className="product-title-line">
              <h2>招牌牛肉双人套餐</h2>
              <Badge tone="success">在售中</Badge>
              <Badge tone="warning">高潜力</Badge>
            </div>
            <div className="product-meta">类目：火锅套餐　价格区间：¥198　近 7 天曝光：8,246</div>
            <div className="impact-stats">
              <div><span>预计月增收</span><strong>¥1,280+</strong></div>
              <div><span>置信度</span><strong className="success-text">高（78%）</strong></div>
              <div><span>主要依据</span><strong>3 条</strong></div>
            </div>
            <p className="evidence-line">同类套餐平均转化率 4.8%，该商品仅 2.6%；详情页停留时长高，但加入购物车率偏低。</p>
          </div>
          <div className="recommendation-action">
            <h3>推荐动作</h3>
            <p>优化主图与卖点表达，突出「锅底 + 牛肉」双重卖点，并强化原价值 ¥268 与到手价 ¥198 的价格锚点。</p>
            <div className="expected-impact">
              <span>预计转化提升 <strong>+35%—55%</strong></span>
              <span>预计客单价提升 <strong>+18%—30%</strong></span>
            </div>
          </div>
          <div className="recommendation-cta">
            <Button kind="primary" onClick={() => onTab('optimize')}>开始优化</Button>
            <button className="text-button" onClick={onEvidence}>查看分析依据 <Icon name="chevron-right" /></button>
          </div>
        </div>
      </section>

      <PatrolStrip onReport={onReport} />

      <section className="two-column-grid">
        <div className="list-panel">
          <header className="panel-header"><div><h3>优先行动</h3><p>按预期经营影响排序</p></div></header>
          <div className="action-list">
            {actionItems.map(item => (
              <button key={item.id} className="action-row" onClick={() => onTab(item.tab)}>
                <span className="action-rank">{item.id}</span>
                <span className="action-copy"><strong>{item.title}</strong><small>{item.lift}</small></span>
                <Badge tone={item.id === 1 ? 'warning' : 'neutral'}>{item.impact}</Badge>
                <Icon name="chevron-right" />
              </button>
            ))}
          </div>
          <button className="panel-footer-link" onClick={() => onTab('patrol')}>查看全部行动方案 <Icon name="chevron-right" /></button>
        </div>
        <div className="table-panel">
          <header className="panel-header"><div><h3>商品表现</h3><p>今日核心指标</p></div></header>
          <table className="data-table">
            <thead><tr><th>商品</th><th>曝光</th><th>转化率</th><th>订单量</th><th>营业额</th><th /></tr></thead>
            <tbody>
              {products.map(product => (
                <tr key={product.id}>
                  <td><span className="table-product"><img src={product.image} alt="" />{product.name}</span></td>
                  <td>{product.exposure.toLocaleString()}</td>
                  <td className={product.conversion < 3 ? 'negative-text' : 'success-text'}>{product.conversion}%</td>
                  <td>{product.orders}</td>
                  <td>¥{product.revenue.toLocaleString()}</td>
                  <td><button className="table-link" onClick={() => onTab('diagnosis')}>详情</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          <button className="panel-footer-link" onClick={() => onTab('diagnosis')}>查看全部商品 <Icon name="chevron-right" /></button>
        </div>
      </section>
    </div>
  );
}

function PatrolStrip({ onReport }) {
  const steps = [
    ['pass-filled', '同步数据', '08:55', 'done'],
    ['pass-filled', '发现异常', '08:57', 'done'],
    ['pass-filled', '对标同行', '08:59', 'done'],
    ['pass-filled', '生成方案', '09:02', 'done'],
    ['clock', '等待审批', '当前步骤', 'active'],
    ['circle-large-outline', '效果复盘', '待执行', 'todo'],
  ];
  return (
    <section className="patrol-strip">
      <div className="patrol-strip-header">
        <div><strong>AI 巡店状态</strong><span>今日巡店计划　每日 09:00 自动运行</span></div>
        <button onClick={onReport}>查看巡店报告</button>
      </div>
      <div className="patrol-steps">
        {steps.map(([icon, label, time, state], index) => (
          <div key={label} className={`patrol-step ${state}`}>
            <Icon name={icon} />
            <span><strong>{label}</strong><small>{time}</small></span>
            {index < steps.length - 1 ? <Icon name="arrow-right" className="step-arrow" /> : null}
          </div>
        ))}
      </div>
    </section>
  );
}

function ProductRail({ selectedId, onSelect, search, onSearch }) {
  const filtered = products.filter(product => product.name.includes(search));
  return (
    <aside className="product-rail">
      <div className="rail-search"><Icon name="search" /><input value={search} onChange={event => onSearch(event.target.value)} placeholder="搜索商品名称" /></div>
      <select aria-label="商品状态"><option>全部状态</option><option>需优化</option><option>健康</option></select>
      <div className="product-rail-list">
        {filtered.length ? filtered.map(product => (
          <button key={product.id} className={selectedId === product.id ? 'active' : ''} onClick={() => onSelect(product.id)}>
            <img src={product.image} alt="" />
            <span><strong>{product.name}</strong><small>¥{product.price}　浏览 {product.exposure.toLocaleString()}</small><em>成交 {product.orders}</em></span>
          </button>
        )) : <div className="empty-rail"><Icon name="search-stop" /><p>没有匹配商品</p><button onClick={() => onSearch('')}>清除搜索</button></div>}
      </div>
      <div className="rail-pagination">共 {filtered.length} 个商品 <span><button>1</button><button>2</button><button><Icon name="chevron-right" /></button></span></div>
    </aside>
  );
}

function Diagnosis({ selectedProduct, selectedId, onSelect, onTab, onEvidence, onHistory }) {
  const [search, setSearch] = useState('');
  return (
    <div className="workspace-layout">
      <ProductRail selectedId={selectedId} onSelect={onSelect} search={search} onSearch={setSearch} />
      <section className="workspace-main diagnosis-main">
        <header className="product-hero">
          <img src={selectedProduct.image} alt={selectedProduct.name} />
          <div className="product-hero-copy">
            <div className="product-title-line"><h2>{selectedProduct.name}</h2><Badge tone="success">在售中</Badge><Badge tone={selectedProduct.status === '需优化' ? 'warning' : 'neutral'}>{selectedProduct.status}</Badge></div>
            <div className="product-meta">商品 ID：7464665973897973043　　类目：{selectedProduct.category}</div>
            <div className="hero-metrics">
              <div><span>售价</span><strong>¥{selectedProduct.price}</strong></div>
              <div><span>支付金额</span><strong>¥{selectedProduct.revenue.toLocaleString()}</strong></div>
              <div><span>成交订单</span><strong>{selectedProduct.orders}</strong></div>
              <div><span>浏览量</span><strong>{selectedProduct.exposure.toLocaleString()}</strong></div>
              <div><span>转化率</span><strong className={selectedProduct.conversion < 3 ? 'negative-text' : ''}>{selectedProduct.conversion}%</strong></div>
              <div><span>毛利率</span><strong>{selectedProduct.margin}%</strong></div>
            </div>
          </div>
          <div className="hero-actions"><Button icon="link-external">查看商品页</Button><button className="text-button" onClick={onHistory}>历史版本</button></div>
        </header>

        <section className="diagnosis-section">
          <header className="section-title"><div><h3>AI 诊断结论</h3><p>基于近 7 天经营数据与 12 个同类商品对比</p></div><Badge tone="success">置信度 78%</Badge></header>
          <div className="diagnosis-grid">
            <div className="issue-list">
              <h4>核心问题（3 项）</h4>
              <div><span>1</span><p><strong>封面吸引力不足</strong><small>画面信息松散，核心牛肉卖点不聚焦。</small></p></div>
              <div><span>2</span><p><strong>标题卖点不突出</strong><small>缺少“锅底任选”“双人聚餐”等决策信息。</small></p></div>
              <div><span>3</span><p><strong>价格锚点不清晰</strong><small>没有体现套餐原价值与到手优惠。</small></p></div>
            </div>
            <div className="evidence-list">
              <h4>关键证据</h4>
              <button onClick={onEvidence}><Icon name="graph" /><span><strong>点击率 1.62%，低于同类均值 2.48%</strong><small>近 7 天点击率低于本店同类 1.02pp</small></span><Icon name="chevron-right" /></button>
              <button onClick={onEvidence}><Icon name="pulse" /><span><strong>转化率 2.6%，低于同类均值 4.8%</strong><small>详情页停留时间高，但购买意图没有完成转化</small></span><Icon name="chevron-right" /></button>
              <button onClick={() => onTab('benchmark')}><Icon name="organization" /><span><strong>同价位头部商品都突出份量与场景</strong><small>12 个样本中有 9 个首屏说明适用人数</small></span><Icon name="chevron-right" /></button>
            </div>
            <div className="expected-card">
              <h4>预期效果（优化后）</h4>
              <div><span>点击率提升</span><strong>+35%—55%</strong></div>
              <div><span>转化率提升</span><strong>+20%—35%</strong></div>
              <div><span>预计月增收</span><strong>¥1,280+</strong></div>
              <p>预计效果基于历史 32 次同类优化结果，不构成经营承诺。</p>
            </div>
          </div>
        </section>

        <section className="optimization-preview">
          <header className="section-title"><div><h3>优化建议</h3><p>AI 草稿，尚未修改线上商品</p></div><Badge tone="warning">待确认</Badge></header>
          <div className="comparison-table">
            <div className="comparison-head"><span>字段</span><span>当前</span><span>优化后建议</span></div>
            <div><strong>封面</strong><span><img src={selectedProduct.image} alt="当前封面" /></span><span className="new-cover"><img src="/assets/modern-split-hotpot.png" alt="建议封面" /><Badge tone="warning">AI 候选</Badge></span></div>
            <div><strong>标题</strong><span>{selectedProduct.name}</span><span>招牌鲜切牛肉双人餐｜锅底任选·肉量足</span></div>
            <div><strong>商品摘要</strong><span>精选牛肉，双人份火锅套餐。</span><span>招牌鲜切牛肉 + 锅底任选，双人聚餐一次配齐。</span></div>
            <div><strong>标签</strong><span>火锅、牛肉</span><span className="tag-line"><Badge tone="warning">招牌推荐</Badge><Badge tone="warning">鲜切牛肉</Badge><Badge tone="warning">双人优选</Badge></span></div>
            <div><strong>建议价</strong><span>¥198</span><span><b className="accent-text">¥188</b>　<small>需确认毛利与库存</small></span></div>
          </div>
          <div className="section-actions"><Button icon="organization" onClick={() => onTab('benchmark')}>一键对标同行</Button><Button icon="sparkle" kind="primary" onClick={() => onTab('optimize')}>生成优化草稿</Button></div>
        </section>
      </section>
    </div>
  );
}

function Benchmark({ selectedProduct, selectedPeers, onTogglePeer, onGenerate, onPeerDetail }) {
  return (
    <div className="page-stack benchmark-page">
      <section className="benchmark-toolbar">
        <div className="selected-product-compact"><img src={selectedProduct.image} alt="" /><span><small>当前对标商品</small><strong>{selectedProduct.name}</strong></span><Icon name="chevron-down" /></div>
        <label>城市<select><option>上海</option><option>杭州</option><option>苏州</option></select></label>
        <label>品类<select><option>火锅套餐</option><option>单人餐</option><option>双人餐</option></select></label>
        <label>价格带<select><option>¥150—¥220</option><option>¥80—¥150</option><option>¥220—¥350</option></select></label>
        <label>距离<select><option>5km 内</option><option>3km 内</option><option>同城</option></select></label>
        <Button icon="search" kind="primary" onClick={onGenerate}>重新匹配同行</Button>
      </section>

      <section className="benchmark-summary">
        <div><span>已匹配同行</span><strong>12</strong><small>同城 · 同品类 · 同价格带</small></div>
        <div><span>本品转化率</span><strong className="negative-text">2.6%</strong><small>同行中位数 4.8%</small></div>
        <div><span>本品客单价</span><strong>¥198</strong><small>同行中位数 ¥176</small></div>
        <div><span>主要差距</span><strong>封面、场景、锚点</strong><small>AI 已归纳 3 项高影响差距</small></div>
        <Button icon="sparkle" onClick={onGenerate}>生成对标结论</Button>
      </section>

      <section className="peer-grid-section">
        <header className="section-title"><div><h3>推荐同行样本</h3><p>选择 2—5 个样本，生成结构化对标方案</p></div><span className="selection-count">已选择 {selectedPeers.length} 个</span></header>
        <div className="peer-grid">
          {peers.map(peer => {
            const selected = selectedPeers.includes(peer.id);
            return (
              <article key={peer.id} className={`peer-card ${selected ? 'selected' : ''}`}>
                <button className="peer-check" aria-label={selected ? '取消选择' : '选择同行'} onClick={() => onTogglePeer(peer.id)}><Icon name={selected ? 'pass-filled' : 'circle-large-outline'} /></button>
                <img src={peer.image} alt={peer.name} />
                <div className="peer-body">
                  <div className="peer-name"><strong>{peer.name}</strong><span>¥{peer.price}</span></div>
                  <p>{peer.shop} · {peer.distance}</p>
                  <div className="peer-meta"><span><Icon name="star-full" /> {peer.rating}</span><span>{peer.sales}</span></div>
                  <div className="peer-tags">{peer.tags.map(tag => <Badge key={tag}>{tag}</Badge>)}</div>
                  <div className="peer-scores"><span>封面 <b>{peer.coverScore}</b></span><span>标题 <b>{peer.titleScore}</b></span><span>套餐 <b>{peer.offerScore}</b></span></div>
                  <button className="panel-footer-link" onClick={() => onPeerDetail(peer)}>查看同行详情 <Icon name="chevron-right" /></button>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <section className="benchmark-matrix">
        <header className="section-title"><div><h3>结构化差距</h3><p>不是复制同行，而是找到可验证的经营差距</p></div><Button icon="export">导出对标报告</Button></header>
        <table className="matrix-table">
          <thead><tr><th>维度</th><th>本店商品</th><th>同行共同做法</th><th>建议动作</th><th>优先级</th></tr></thead>
          <tbody>
            <tr><td>封面第一视觉</td><td>锅底和牛肉分散</td><td>主食材占画面 55% 以上</td><td>放大牛肉主体，弱化配菜</td><td><Badge tone="warning">高</Badge></td></tr>
            <tr><td>标题结构</td><td>只有商品名称</td><td>品类 + 份量 + 场景 + 权益</td><td>补充双人聚餐与锅底任选</td><td><Badge tone="warning">高</Badge></td></tr>
            <tr><td>套餐锚点</td><td>只显示到手价</td><td>原价值、立省金额、到手价</td><td>补充原价值 ¥268，立省 ¥80</td><td><Badge>中</Badge></td></tr>
            <tr><td>使用限制</td><td>详情页底部说明</td><td>首屏展示可用时段</td><td>将节假日规则前置</td><td><Badge>中</Badge></td></tr>
          </tbody>
        </table>
        <div className="matrix-actions"><Button kind="primary" icon="sparkle" onClick={onGenerate}>生成优化方案</Button></div>
      </section>
    </div>
  );
}

function Optimize({ selectedProduct, draft, setDraft, cover, setCover, onDreamina, onSubmit, onHistory }) {
  const covers = [
    ['/assets/double-beef-hotpot.png', '当前封面'],
    ['/assets/modern-split-hotpot.png', 'AI 候选 A'],
    ['/assets/beef-noodle.png', 'AI 候选 B'],
    ['/assets/dim-sum-tea.png', 'AI 候选 C'],
  ];
  const [section, setSection] = useState('cover');
  const sections = [['cover', '图片封面'], ['copy', '标题与简介'], ['tags', '标签'], ['price', '定价与套餐']];
  return (
    <div className="optimize-layout">
      <aside className="optimize-summary">
        <div className="selected-product-card"><img src={selectedProduct.image} alt="" /><div><Badge tone="warning">优化中</Badge><h3>{selectedProduct.name}</h3><p>¥{selectedProduct.price} · 近 7 天转化 {selectedProduct.conversion}%</p></div></div>
        <div className="draft-status"><Icon name="edit" /><span><strong>草稿 #A-20260720-01</strong><small>已自动保存 · 尚未提交审批</small></span></div>
        <nav className="editor-nav">
          {sections.map(([id, label], index) => <button key={id} className={section === id ? 'active' : ''} onClick={() => setSection(id)}><span>{index + 1}</span>{label}<Icon name="chevron-right" /></button>)}
        </nav>
        <div className="draft-safety"><Icon name="shield" /><p><strong>不会直接修改线上商品</strong><br />提交后进入人工审批，批准后才会执行。</p></div>
        <button className="panel-footer-link" onClick={onHistory}>查看历史版本 <Icon name="history" /></button>
      </aside>

      <section className="editor-workspace">
        <header className="editor-header"><div><h2>{sections.find(item => item[0] === section)?.[1]}</h2><p>按 AI 建议修改，也可以保留现有内容。</p></div><Badge tone="success">实时保存</Badge></header>

        {section === 'cover' ? (
          <>
            <div className="cover-toolbar">
              <div><h3>封面候选</h3><p>AI 负责画面与构图，准确文字由系统模板叠加。</p></div>
              <Button icon="sparkle" kind="primary" onClick={onDreamina}>调用即梦生成</Button>
            </div>
            <div className="cover-grid">
              {covers.map(([src, label], index) => (
                <button key={src} className={`cover-option ${cover === index ? 'selected' : ''}`} onClick={() => setCover(index)}>
                  <img src={src} alt={label} />
                  <span>{label}{cover === index ? <Icon name="pass-filled" /> : null}</span>
                  {index > 0 ? <Badge tone="warning">AI 生成</Badge> : null}
                </button>
              ))}
            </div>
            <div className="cover-guidance">
              <Icon name="lightbulb" />
              <div><strong>AI 设计建议</strong><p>让牛肉主体占据画面 55% 以上；保留蒸汽和锅底食欲感；避免将价格、店名直接生成在图片内。</p></div>
            </div>
          </>
        ) : null}

        {section === 'copy' ? (
          <div className="form-stack">
            <label><span>商品标题 <em>{draft.title.length}/30</em></span><input value={draft.title} maxLength={30} onChange={event => setDraft({ ...draft, title: event.target.value })} /></label>
            <div className="ai-suggestion"><Icon name="sparkle" /><span><strong>标题建议</strong> 在前 18 个字内表达“招牌、鲜切、双人、锅底任选”四个购买理由。</span><Button onClick={() => setDraft({ ...draft, title: '招牌鲜切牛肉双人餐｜锅底任选·肉量足' })}>采用建议</Button></div>
            <label><span>商品简介 <em>{draft.summary.length}/120</em></span><textarea value={draft.summary} maxLength={120} rows={5} onChange={event => setDraft({ ...draft, summary: event.target.value })} /></label>
            <label><span>购买理由</span><textarea value={draft.reason} rows={4} onChange={event => setDraft({ ...draft, reason: event.target.value })} /></label>
          </div>
        ) : null}

        {section === 'tags' ? (
          <div className="tag-editor">
            <div><h3>推荐标签</h3><p>标签来自商品内容、搜索词和同行高频卖点。</p></div>
            <div className="tag-picker">
              {['招牌推荐', '鲜切牛肉', '双人优选', '锅底任选', '肉量足', '聚餐', '工作日通用', '午市特惠'].map(tag => {
                const active = draft.tags.includes(tag);
                return <button key={tag} className={active ? 'active' : ''} onClick={() => setDraft({ ...draft, tags: active ? draft.tags.filter(item => item !== tag) : [...draft.tags, tag] })}>{active ? <Icon name="pass" /> : <Icon name="add" />}{tag}</button>;
              })}
            </div>
            <div className="search-intent-list">
              <h4>近 30 天相关搜索意图</h4>
              <div><span>双人火锅套餐</span><b>高热度</b><small>与你的商品高度相关</small></div>
              <div><span>鲜切牛肉火锅</span><b>中高热度</b><small>建议加入标题或标签</small></div>
              <div><span>约会聚餐</span><b>中热度</b><small>适合作为场景卖点</small></div>
            </div>
          </div>
        ) : null}

        {section === 'price' ? (
          <div className="pricing-editor">
            <div className="pricing-fields">
              <label><span>当前售价</span><div className="money-input"><span>¥</span><input type="number" value={draft.price} onChange={event => setDraft({ ...draft, price: Number(event.target.value) })} /></div></label>
              <label><span>原价值锚点</span><div className="money-input"><span>¥</span><input type="number" value={draft.anchorPrice} onChange={event => setDraft({ ...draft, anchorPrice: Number(event.target.value) })} /></div></label>
              <label><span>预计毛利率</span><div className="calculated-field">34.8%</div></label>
            </div>
            <div className="pricing-note warning"><Icon name="warning" /><span><strong>降价不是默认策略</strong><p>建议先测试封面和标题，若 7 天后转化仍低于 3.2%，再评估 ¥188 价格实验。</p></span></div>
            <div className="experiment-card"><div><h3>建议实验</h3><p>封面 + 标题优化，不改变售价</p></div><div><span>实验周期</span><strong>7 天</strong></div><div><span>主指标</span><strong>支付转化率</strong></div><div><span>停止条件</span><strong>毛利率低于 32%</strong></div></div>
          </div>
        ) : null}

        <footer className="editor-footer">
          <span><Icon name="save" /> 所有内容已保存到本地草稿</span>
          <div><Button onClick={() => setSection(sections[Math.max(0, sections.findIndex(item => item[0] === section) - 1)][0])}>上一步</Button><Button kind="primary" icon="send" onClick={onSubmit}>提交审批</Button></div>
        </footer>
      </section>

      <aside className="live-preview">
        <header><h3>商品页预览</h3><span>抖音来客样式预览</span></header>
        <div className="phone-preview">
          <img src={covers[cover][0]} alt="选定封面" />
          <div className="preview-copy"><h3>{draft.title}</h3><div className="preview-tags">{draft.tags.slice(0, 3).map(tag => <span key={tag}>{tag}</span>)}</div><p>{draft.summary}</p><div className="preview-price"><strong>¥{draft.price}</strong><del>¥{draft.anchorPrice}</del></div></div>
        </div>
        <div className="preview-diff"><Icon name="diff" /><span><strong>预计影响</strong><small>转化率 +20%—35% · 月增收 ¥1,280+</small></span></div>
      </aside>
    </div>
  );
}

function Patrol({ approvalStatus, onApproval, onSchedule, onRun, onReport }) {
  const [view, setView] = useState('approval');
  return (
    <div className="page-stack patrol-page">
      <section className="agent-status-panel">
        <div className="agent-identity"><div className="agent-avatar"><Icon name="hubot" /></div><span><Badge tone="success">运行中</Badge><h2>AI 店脑 Agent</h2><p>每天按计划巡店，生成方案后等待店长审批。</p></span></div>
        <div className="agent-meta"><div><span>今日巡店计划</span><strong>每日 09:00</strong></div><div><span>最近运行</span><strong>2026-07-20 09:05</strong></div><div><span>覆盖门店</span><strong>3 家门店</strong></div><div><span>负责人</span><strong>张店长</strong></div></div>
        <div className="agent-actions"><Button icon="settings-gear" onClick={onSchedule}>调整巡店计划</Button><Button icon="play" kind="primary" onClick={onRun}>立即巡店</Button></div>
      </section>
      <PatrolStrip onReport={onReport} />
      <div className="subtabs">
        <button className={view === 'approval' ? 'active' : ''} onClick={() => setView('approval')}>待审批 <span>{approvalStatus === 'pending' ? 1 : 0}</span></button>
        <button className={view === 'runs' ? 'active' : ''} onClick={() => setView('runs')}>运行记录</button>
        <button className={view === 'experiments' ? 'active' : ''} onClick={() => setView('experiments')}>实验复盘</button>
        <button className={view === 'audit' ? 'active' : ''} onClick={() => setView('audit')}>操作审计</button>
      </div>

      {view === 'approval' ? (
        <section className="approval-workspace">
          {approvalStatus === 'pending' ? (
            <article className="approval-card">
              <img src="/assets/modern-split-hotpot.png" alt="候选封面" />
              <div className="approval-copy"><div><Badge tone="warning">待审批</Badge><small>方案 #A-20260720-01</small></div><h3>招牌牛肉双人套餐 · 封面与文案优化</h3><p>修改 1 张封面、标题、简介和 3 个标签；本次不调整价格。</p><div className="approval-impact"><span>预计转化 <strong>+20%—35%</strong></span><span>预计月增收 <strong>¥1,280+</strong></span><span>实验周期 <strong>7 天</strong></span></div><small>由 AI 店脑 Agent 于 2026-07-20 09:02 生成</small></div>
              <div className="approval-actions"><Button>查看方案详情</Button><Button kind="primary" onClick={onApproval}>审核优化方案</Button></div>
            </article>
          ) : (
            <div className="empty-state"><Icon name="verified" /><h3>审批队列已清空</h3><p>已批准的方案将在执行窗口内应用，并自动进入效果复盘。</p><Button icon="history" onClick={() => setView('runs')}>查看执行记录</Button></div>
          )}
          <div className="approval-policy"><Icon name="lock" /><span><strong>高风险操作必须人工审批</strong><p>价格、封面、标题、简介、标签和上下架变更不会自动生效；批准后仍保留执行记录和回滚点。</p></span></div>
        </section>
      ) : null}

      {view === 'runs' ? (
        <section className="run-history">
          <header className="section-title"><div><h3>最近运行记录</h3><p>定时巡店与人工触发都会记录</p></div><Button icon="filter">筛选</Button></header>
          {[['今日巡店', '等待审批', '发现 2 个机会、1 个风险', '2026-07-20 09:05'], ['每日巡店', '已完成', '发现 2 个机会、1 个风险', '2026-07-19 09:01'], ['每日巡店', '已完成', '发现 1 个机会、0 个风险', '2026-07-18 09:00'], ['登录验证', '已恢复', '抖音来客会话重新验证成功', '2026-07-17 16:42']].map(([name, status, detail, time], index) => <div className="run-row" key={time}><Icon name={index === 0 ? 'clock' : 'pass-filled'} /><span><strong>{name}</strong><small>{detail}</small></span><Badge tone={index === 0 ? 'warning' : 'success'}>{status}</Badge><time>{time}</time><button>查看</button></div>)}
        </section>
      ) : null}

      {view === 'experiments' ? (
        <section className="experiment-results">
          <header className="section-title"><div><h3>优化实验复盘</h3><p>只保留有真实数据支撑的经验</p></div><Button icon="add">新建实验</Button></header>
          <div className="experiment-result-card success"><div><Badge tone="success">效果显著</Badge><h3>牛肉面主图聚焦实验</h3><p>2026-07-07—2026-07-14 · 7 天</p></div><div><span>点击率</span><strong>1.9% → 2.8%</strong><em>+47%</em></div><div><span>转化率</span><strong>3.8% → 4.9%</strong><em>+29%</em></div><div><span>毛利额</span><strong>¥1,620 → ¥2,214</strong><em>+37%</em></div><Button>查看完整报告</Button></div>
          <div className="experiment-result-card neutral"><div><Badge>无显著变化</Badge><h3>下午茶标签扩展实验</h3><p>2026-06-28—2026-07-05 · 7 天</p></div><div><span>曝光量</span><strong>3,612 → 3,845</strong><em>+6%</em></div><div><span>转化率</span><strong>4.2% → 4.3%</strong><em>+2%</em></div><div><span>结论</span><strong>保留原标题</strong><em>已回滚</em></div><Button>查看完整报告</Button></div>
        </section>
      ) : null}

      {view === 'audit' ? (
        <section className="audit-log">
          <header className="section-title"><div><h3>操作审计</h3><p>每次读取、生成、审批和执行都有记录</p></div><Button icon="export">导出日志</Button></header>
          <table className="data-table"><thead><tr><th>时间</th><th>操作者</th><th>动作</th><th>对象</th><th>结果</th><th /></tr></thead><tbody>
            <tr><td>2026-07-20 09:02</td><td>AI 店脑 Agent</td><td>生成优化草稿</td><td>招牌牛肉双人套餐</td><td><Badge tone="warning">待审批</Badge></td><td><button className="table-link">详情</button></td></tr>
            <tr><td>2026-07-20 08:55</td><td>系统</td><td>同步经营数据</td><td>示例火锅</td><td><Badge tone="success">成功</Badge></td><td><button className="table-link">详情</button></td></tr>
            <tr><td>2026-07-19 14:32</td><td>张店长</td><td>批准封面变更</td><td>招牌牛肉面套餐</td><td><Badge tone="success">已执行</Badge></td><td><button className="table-link">详情</button></td></tr>
          </tbody></table>
        </section>
      ) : null}
    </div>
  );
}

function ConnectionDrawer({ connected, loginStep, setLoginStep, onClose, onConnected, onDisconnect }) {
  const [validating, setValidating] = useState(false);

  function openLogin() {
    window.open('https://life.douyin.com/p/login', '_blank', 'noopener,noreferrer');
    setLoginStep('waiting');
  }

  function verifyLogin() {
    setLoginStep('verifying');
    window.setTimeout(onConnected, 1300);
  }

  function revalidateSession() {
    setValidating(true);
    window.setTimeout(() => setValidating(false), 1100);
  }

  return (
    <Drawer title="抖音来客连接" onClose={onClose} footer={connected ? <Button kind="danger" icon="debug-disconnect" onClick={onDisconnect}>断开连接</Button> : null}>
      {connected ? (
        <div className="connection-detail">
          <div className="connection-success"><Icon name="verified-filled" /><div><h3>连接正常</h3><p>AI 店脑可以读取当前账号的经营数据。</p></div></div>
          <dl><div><dt>登录账号</dt><dd>示例火锅 · 抖音来客</dd></div><div><dt>会话范围</dt><dd>persist:hermes-browser-ai-store-brain</dd></div><div><dt>最近验证</dt><dd>2026-07-20 08:52</dd></div><div><dt>数据权限</dt><dd>商品、交易汇总、经营分析</dd></div><div><dt>写入权限</dt><dd><Badge tone="warning">审批后执行</Badge></dd></div></dl>
          <div className="privacy-note"><Icon name="shield" /><span><strong>登录凭据只保存在本机</strong><p>Agent 只接收会话状态和授权范围，不会在对话中展示 Cookie。</p></span></div>
          <Button icon="refresh" disabled={validating} onClick={revalidateSession}>{validating ? '正在验证…' : '重新验证会话'}</Button>
        </div>
      ) : (
        <div className="login-flow">
          <div className="login-intro"><div className="large-service-icon"><Icon name="browser" /></div><h3>连接你的抖音来客后台</h3><p>将在 Hermes 专用浏览器会话中打开登录页。登录成功前，经营数据和同步功能保持锁定。</p></div>
          <div className="login-steps">
            <div className={loginStep === 'idle' ? 'active' : 'done'}><span>1</span><p><strong>打开专用登录窗口</strong><small>与日常浏览器隔离，长期保存登录状态</small></p></div>
            <div className={loginStep === 'waiting' ? 'active' : loginStep === 'verifying' ? 'done' : ''}><span>2</span><p><strong>完成扫码或账号登录</strong><small>如遇验证码，请在登录窗口中人工完成</small></p></div>
            <div className={loginStep === 'verifying' ? 'active' : ''}><span>3</span><p><strong>验证会话并首次同步</strong><small>确认账号、门店和可读取的数据范围</small></p></div>
          </div>
          {loginStep === 'idle' ? <Button icon="link-external" kind="primary" onClick={openLogin}>打开 Hermes 登录窗口</Button> : null}
          {loginStep === 'waiting' ? <div className="login-waiting"><p><span className="status-dot warning-dot" /> 等待你在登录窗口完成操作</p><Button kind="primary" onClick={verifyLogin}>我已完成登录</Button></div> : null}
          {loginStep === 'verifying' ? <div className="verifying"><span className="spinner" /><p><strong>正在验证登录状态…</strong><small>检查账号、门店和数据权限</small></p></div> : null}
          <button className="cookie-import" onClick={() => alert('正式版将打开本地 Cookie 文件选择器，并只导入 douyin.com 范围。')}><Icon name="file-code" /><span><strong>使用 Cookie 文件登录</strong><small>高级方式 · 仅导入 douyin.com 范围</small></span><Icon name="chevron-right" /></button>
          <div className="privacy-note"><Icon name="lock" /><span><strong>安全说明</strong><p>Cookie、登录凭据和浏览器会话不会上传到模型；所有外部修改仍需人工审批。</p></span></div>
        </div>
      )}
    </Drawer>
  );
}

function EvidenceDrawer({ onClose, onBenchmark }) {
  return (
    <Drawer title="分析依据" onClose={onClose}>
      <div className="evidence-drawer">
        <div className="confidence-summary"><span>AI 建议置信度</span><strong>78%</strong><div className="progress"><i style={{ width: '78%' }} /></div><p>高于执行建议阈值 70%，仍需要店长审核。</p></div>
        <section><h3>经营数据</h3><div className="evidence-row"><Icon name="pulse" /><span><strong>支付转化率偏低</strong><small>本品 2.6%，本店同类均值 3.9%，同行中位数 4.8%</small></span></div><div className="evidence-row"><Icon name="eye" /><span><strong>详情页停留时间较高</strong><small>平均 18 秒，高于同类商品 14 秒</small></span></div><div className="evidence-row"><Icon name="basket" /><span><strong>加购率没有随停留增长</strong><small>说明用户看懂了商品，但购买理由不足</small></span></div></section>
        <section><h3>同行证据</h3><div className="evidence-row"><Icon name="organization" /><span><strong>9/12 个同行突出适用人数</strong><small>首屏就写明“双人”“肉量”“锅底”</small></span></div><div className="evidence-row"><Icon name="symbol-numeric" /><span><strong>同价位商品普遍有价格锚点</strong><small>原价值 + 立省金额 + 到手价</small></span></div><Button onClick={onBenchmark}>查看完整同行对标</Button></section>
        <section><h3>推断边界</h3><p className="boundary-copy">预计效果来自历史同类实验，不是结果保证。若登录数据不完整、同行样本不足或门店经营发生异常，系统会降低置信度并阻止自动进入审批。</p></section>
      </div>
    </Drawer>
  );
}

function DreaminaModal({ onClose, onGenerate }) {
  const [model, setModel] = useState('5.0');
  const [resolution, setResolution] = useState('2K');
  const [count, setCount] = useState('3');
  return (
    <Modal title="调用即梦生成封面" onClose={onClose} width="720px" footer={<><Button onClick={onClose}>取消</Button><Button icon="sparkle" kind="primary" onClick={() => onGenerate({ model, resolution, count })}>生成 {count} 张候选图</Button></>}>
      <div className="dreamina-layout">
        <div className="dreamina-preview"><img src="/assets/double-beef-hotpot.png" alt="参考商品图" /><span>参考商品图</span></div>
        <div className="dreamina-form">
          <label><span>模型</span><select value={model} onChange={event => setModel(event.target.value)}><option value="5.0">即梦 5.0</option><option value="5.0Pro">即梦 5.0Pro（VIP）</option></select></label>
          <label><span>分辨率</span><select value={resolution} onChange={event => setResolution(event.target.value)}><option>2K</option><option>4K</option></select></label>
          <label><span>生成数量</span><select value={count} onChange={event => setCount(event.target.value)}><option>1</option><option>3</option><option>4</option></select></label>
          <label><span>视觉方向</span><textarea rows={4} defaultValue="真实餐饮摄影，突出鲜切牛肉和锅底，双人聚餐场景，暖色灯光，不生成文字和价格。" /></label>
          <div className="credit-note"><Icon name="credit-card" /><span><strong>本次会消耗即梦积分</strong><small>提交前会记录模型、参数、任务编号和最终结果。</small></span></div>
        </div>
      </div>
    </Modal>
  );
}

function ApprovalModal({ onClose, onApprove, onReject }) {
  const [checked, setChecked] = useState(false);
  return (
    <Modal title="审核优化方案" onClose={onClose} width="760px" footer={<><Button kind="danger" onClick={onReject}>驳回并填写原因</Button><Button kind="primary" disabled={!checked} onClick={onApprove}>批准并安排执行</Button></>}>
      <div className="approval-modal">
        <div className="approval-compare"><div><span>当前封面</span><img src="/assets/double-beef-hotpot.png" alt="当前封面" /></div><Icon name="arrow-right" /><div><span>新封面</span><img src="/assets/modern-split-hotpot.png" alt="新封面" /></div></div>
        <dl><div><dt>商品</dt><dd>招牌牛肉双人套餐</dd></div><div><dt>变更内容</dt><dd>封面、标题、简介、3 个标签</dd></div><div><dt>价格变更</dt><dd>无</dd></div><div><dt>预计影响</dt><dd>转化率 +20%—35%，月增收 ¥1,280+</dd></div><div><dt>实验周期</dt><dd>7 天，毛利率低于 32% 自动提醒</dd></div></dl>
        <label className="approval-check"><input type="checkbox" checked={checked} onChange={event => setChecked(event.target.checked)} /><span><strong>我已检查封面、标题和商品信息</strong><small>批准后系统会在执行窗口内更新抖音来客商品，并保留回滚点。</small></span></label>
      </div>
    </Modal>
  );
}

function ScheduleModal({ onClose, onSave }) {
  const [frequency, setFrequency] = useState('daily');
  const [time, setTime] = useState('09:00');
  const [autoSync, setAutoSync] = useState(true);
  return (
    <Modal title="调整巡店计划" onClose={onClose} width="620px" footer={<><Button onClick={onClose}>取消</Button><Button kind="primary" onClick={() => onSave({ frequency, time, autoSync })}>保存计划</Button></>}>
      <div className="schedule-form">
        <label><span>运行频率</span><select value={frequency} onChange={event => setFrequency(event.target.value)}><option value="daily">每天</option><option value="workday">工作日</option><option value="weekly">每周一</option></select></label>
        <label><span>运行时间</span><input type="time" value={time} onChange={event => setTime(event.target.value)} /></label>
        <label className="switch-row"><span><strong>运行前同步最新数据</strong><small>登录失效时暂停任务并提醒店长</small></span><input type="checkbox" checked={autoSync} onChange={event => setAutoSync(event.target.checked)} /></label>
        <label className="switch-row"><span><strong>经营异常立即提醒</strong><small>营业额、转化率或退款率超过阈值时触发</small></span><input type="checkbox" defaultChecked /></label>
        <div className="quiet-hours"><Icon name="bell-slash" /><span><strong>免打扰时段</strong><p>22:00—08:00 只记录高优先级异常，不弹出通知。</p></span><button>修改</button></div>
      </div>
    </Modal>
  );
}

function SimpleReportModal({ onClose }) {
  return (
    <Modal title="今日巡店报告" onClose={onClose} width="720px" footer={<Button kind="primary" onClick={onClose}>完成</Button>}>
      <div className="report-modal"><div className="report-score"><strong>78</strong><span>今日经营健康度</span><Badge tone="warning">需要关注</Badge></div><div className="report-grid"><div><span>增长机会</span><strong>2</strong><small>预计月增收 ¥1,900+</small></div><div><span>经营风险</span><strong>1</strong><small>招牌炸酱面曝光连续下滑</small></div><div><span>待审批</span><strong>1</strong><small>封面与文案方案</small></div></div><section><h3>Agent 总结</h3><p>整体营业额较昨日增长 18.6%，主要来自牛肉面套餐。招牌牛肉双人套餐曝光充足但转化偏低，是今天最值得处理的增长机会。建议先测试封面与标题，不立即降价。</p></section></div>
    </Modal>
  );
}

function HistoryDrawer({ onClose }) {
  return (
    <Drawer title="商品版本历史" onClose={onClose}>
      <div className="history-list">
        <div className="history-item current"><span className="history-dot" /><div><Badge tone="warning">当前草稿</Badge><h3>封面与文案优化 #A-20260720-01</h3><p>修改封面、标题、简介和标签</p><small>张店长 · 2026-07-20 10:18</small></div><Button>查看差异</Button></div>
        <div className="history-item"><span className="history-dot" /><div><Badge tone="success">线上版本</Badge><h3>版本 v12</h3><p>当前抖音来客线上内容</p><small>系统同步 · 2026-07-20 08:52</small></div><Button>查看</Button></div>
        <div className="history-item"><span className="history-dot" /><div><Badge>已归档</Badge><h3>版本 v11</h3><p>调整套餐说明和使用限制</p><small>张店长 · 2026-07-08 15:22</small></div><Button>恢复为草稿</Button></div>
      </div>
    </Drawer>
  );
}

function PeerDetailModal({ peer, onClose }) {
  return (
    <Modal title="同行商品详情" onClose={onClose} width="820px" footer={<><Button onClick={onClose}>关闭</Button><Button kind="primary">加入对标样本</Button></>}>
      <div className="peer-detail"><img src={peer.image} alt={peer.name} /><div><Badge tone="success">公开可见数据</Badge><h2>{peer.name}</h2><p>{peer.shop} · {peer.distance}</p><div className="peer-detail-metrics"><span>价格<strong>¥{peer.price}</strong></span><span>评分<strong>{peer.rating}</strong></span><span>销量<strong>{peer.sales}</strong></span></div><h3>值得学习的做法</h3><ul><li>封面将主食材放大，消费者第一眼能看懂套餐核心。</li><li>标题同时说明份量、场景和权益，减少决策成本。</li><li>用原价值和到手价建立价格锚点，但不过度承诺。</li></ul></div></div>
    </Modal>
  );
}

export function App() {
  const [activeTab, setActiveTab] = useState('overview');
  const [connected, setConnected] = useState(true);
  const [connectionOpen, setConnectionOpen] = useState(false);
  const [loginStep, setLoginStep] = useState('idle');
  const [syncing, setSyncing] = useState(false);
  const [selectedProductId, setSelectedProductId] = useState(products[0].id);
  const [selectedPeers, setSelectedPeers] = useState([peers[0].id, peers[1].id]);
  const [cover, setCover] = useState(1);
  const [approvalStatus, setApprovalStatus] = useState('pending');
  const [drawer, setDrawer] = useState(null);
  const [modal, setModal] = useState(null);
  const [peerDetail, setPeerDetail] = useState(null);
  const [toast, setToast] = useState(null);
  const [draft, setDraft] = useState({
    title: '招牌鲜切牛肉双人餐｜锅底任选·肉量足',
    summary: '招牌鲜切牛肉 + 锅底任选，双人聚餐一次配齐。肉量充足，工作日与周末均可使用。',
    reason: '适合情侣约会、朋友小聚；无需额外点主菜，双人到店即可开吃。',
    tags: ['招牌推荐', '鲜切牛肉', '双人优选'],
    price: 198,
    anchorPrice: 268,
  });

  const selectedProduct = useMemo(() => products.find(item => item.id === selectedProductId) || products[0], [selectedProductId]);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  function showToast(message, tone = 'success') {
    setToast({ message, tone });
  }

  function handleSync() {
    if (!connected) {
      setConnectionOpen(true);
      return;
    }
    setSyncing(true);
    window.setTimeout(() => {
      setSyncing(false);
      showToast('同步完成：4 个商品、1,248 笔订单已更新');
    }, 1200);
  }

  function handleTab(tab) {
    setActiveTab(tab);
  }

  function handleConnected() {
    setConnected(true);
    setConnectionOpen(false);
    setLoginStep('idle');
    setSyncing(true);
    showToast('抖音来客连接成功，正在进行首次同步');
    window.setTimeout(() => {
      setSyncing(false);
      showToast('首次同步完成：4 个商品、1,248 笔订单已更新');
    }, 1200);
  }

  function handleDisconnect() {
    setConnected(false);
    setConnectionOpen(false);
    setLoginStep('idle');
    showToast('已断开抖音来客，经营数据已锁定', 'warning');
  }

  function submitDraft() {
    setApprovalStatus('pending');
    setActiveTab('patrol');
    showToast('优化草稿已提交审批');
  }

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="app-main">
        <Header connected={connected} syncing={syncing} onConnect={() => setConnectionOpen(true)} onSync={handleSync} onOpenAgent={() => showToast('已打开 AI 店脑 Agent 对话')} />
        <TabBar active={activeTab} onChange={handleTab} approvalCount={approvalStatus === 'pending' ? 1 : 0} />
        <div className="content-scroll">
          <StoreUtilityBar connected={connected} syncing={syncing} onConnect={() => setConnectionOpen(true)} onSync={handleSync} />
          {!connected ? <ConnectionGate onConnect={() => setConnectionOpen(true)} /> : (
            <>
              {activeTab === 'overview' ? <Overview onTab={handleTab} onEvidence={() => setDrawer('evidence')} onReport={() => setModal('report')} approvalCount={approvalStatus === 'pending' ? 1 : 0} /> : null}
              {activeTab === 'diagnosis' ? <Diagnosis selectedProduct={selectedProduct} selectedId={selectedProductId} onSelect={setSelectedProductId} onTab={handleTab} onEvidence={() => setDrawer('evidence')} onHistory={() => setDrawer('history')} /> : null}
              {activeTab === 'benchmark' ? <Benchmark selectedProduct={selectedProduct} selectedPeers={selectedPeers} onTogglePeer={id => setSelectedPeers(current => current.includes(id) ? current.filter(item => item !== id) : [...current, id])} onGenerate={() => { showToast('已根据所选同行生成对标结论'); setActiveTab('optimize'); }} onPeerDetail={setPeerDetail} /> : null}
              {activeTab === 'optimize' ? <Optimize selectedProduct={selectedProduct} draft={draft} setDraft={setDraft} cover={cover} setCover={setCover} onDreamina={() => setModal('dreamina')} onSubmit={submitDraft} onHistory={() => setDrawer('history')} /> : null}
              {activeTab === 'patrol' ? <Patrol approvalStatus={approvalStatus} onApproval={() => setModal('approval')} onSchedule={() => setModal('schedule')} onRun={() => showToast('今日巡店任务已开始，预计 3—5 分钟完成')} onReport={() => setModal('report')} /> : null}
            </>
          )}
        </div>
        <footer className="status-bar"><span><Icon name="git-branch" /> Gateway ready</span><span><Icon name="hubot" /> Agents</span><span><Icon name="clock" /> Cron</span><span className="status-spacer" /><span>Session 16:06</span><span><Icon name="zap" /></span><span># v0.18.0</span></footer>
      </main>

      {connectionOpen ? <ConnectionDrawer connected={connected} loginStep={loginStep} setLoginStep={setLoginStep} onClose={() => setConnectionOpen(false)} onConnected={handleConnected} onDisconnect={handleDisconnect} /> : null}
      {drawer === 'evidence' ? <EvidenceDrawer onClose={() => setDrawer(null)} onBenchmark={() => { setDrawer(null); setActiveTab('benchmark'); }} /> : null}
      {drawer === 'history' ? <HistoryDrawer onClose={() => setDrawer(null)} /> : null}
      {modal === 'dreamina' ? <DreaminaModal onClose={() => setModal(null)} onGenerate={({ model, resolution, count }) => { setModal(null); showToast(`即梦 ${model} 已提交 ${count} 张 ${resolution} 封面，任务进入生成队列`); }} /> : null}
      {modal === 'approval' ? <ApprovalModal onClose={() => setModal(null)} onReject={() => { setModal(null); showToast('方案已驳回，Agent 将根据原因重新生成', 'warning'); }} onApprove={() => { setModal(null); setApprovalStatus('approved'); showToast('方案已批准，将在 10:30 执行并创建回滚点'); }} /> : null}
      {modal === 'schedule' ? <ScheduleModal onClose={() => setModal(null)} onSave={({ time }) => { setModal(null); showToast(`巡店计划已更新：每天 ${time}`); }} /> : null}
      {modal === 'report' ? <SimpleReportModal onClose={() => setModal(null)} /> : null}
      {peerDetail ? <PeerDetailModal peer={peerDetail} onClose={() => setPeerDetail(null)} /> : null}
      {toast ? <div className={`toast toast-${toast.tone}`}><Icon name={toast.tone === 'warning' ? 'warning' : 'pass-filled'} /><span>{toast.message}</span><button onClick={() => setToast(null)}><Icon name="close" /></button></div> : null}
    </div>
  );
}
