import { Activity, ArrowDownToLine, ArrowRight, ChartNoAxesCombined, ChevronRight, CirclePlay,
  Download, ExternalLink, FileUp, Play, Radar, RefreshCw, SlidersHorizontal, Waypoints } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { api, mutate, useApi, type AiUsage, type Competitor, type Opportunity, type Origin,
  type Overview, type Page, type Problem, type QueueState, type Report, type Source } from './api'
import { Badge, Metric, OpportunityTable, Pagination, Panel, State, Toolbar, localDate,
  priorities, scoreColor } from './components'

type Common = { revision: number; refresh: () => void; select: (id: number) => void }
type Run = { id: number; source_id: string; label: string; status: string; started_at: string; finished_at: string | null;
  fetched: number; inserted: number; channel: string; message: string }
type Trend = { opportunity_id: number; title: string; current_count: number; previous_count: number; origin: Origin; measured_at: string }
type Log = { id: number; happened_at: string; level: string; event: string; detail: Record<string, unknown> }
type Profile = { skills: string[]; technologies: string[]; interests: string[]; budget: number; hours: number; experience: string; difficulty: string }
type Settings = { interval_minutes: number; min_score: number; daily_hour: number; weekly_day: number;
  telegram_enabled: boolean; worker_status: string; last_run: string | null }

export function OverviewPage({ revision, refresh, select }: Common) {
  const state = useApi<Overview>('overview', revision)
  const recent = useApi<Page<Opportunity>>('opportunities?size=5', revision)
  const sources = useApi<Source[]>('sources', revision)
  const data = state.data
  const signalCount = data?.buckets.reduce((total, b) => total + b.total, 0) || 0
  const mock = data?.origins.MOCK?.documents || 0
  const imported = data?.origins.IMPORT?.documents || 0
  const live = data?.origins.LIVE?.documents || 0
  const problems = Object.values(data?.origins || {}).reduce((sum, value) => sum + value.problems, 0)
  const amounts = priorities.map(priority => data?.buckets.filter(b => b.priority === priority).reduce((sum,b) => sum+b.total, 0) || 0)
  const chartCap = Math.max(4, ...amounts)
  const monitored = (sources.data || []).filter(s => s.checked_at || s.config.url || s.config.query || s.id === 'hackernews').slice(0, 4)
  return <>
    <State {...state} onRetry={refresh}/>
    {data && <>
      <div className="metrics">
        <Metric label="Oportunidades" value={signalCount} detail={data.buckets.some(b => b.origin === 'MOCK') ? 'Inclui demonstração' : 'No radar atual'} kind="signal"/>
        <Metric label="Problemas detectados" value={problems} detail={`${data.pending} documento(s) na fila`} kind="problem"/>
        <Metric label="Documentos" value={live + imported + mock} detail={`${live} diretos · ${imported} importados · ${mock} simulados`} kind="data"/>
        <Metric label="Coletores ao vivo" value={data.connectors.LIVE || 0} detail={`${(data.connectors.DEGRADED || 0) + (data.connectors.BLOCKED || 0)} com falha ou bloqueio`} kind="source"/>
      </div>
      <div className="overview-grid">
        <Panel title="Distribuição de oportunidades" subtitle="Quantidade por faixa do Opportunity Score"
          action={<ChartNoAxesCombined size={19} className="panel-icon"/>}>
          <div className="chart" role="img" aria-label={priorities.map((p,i) => p + ' ' + amounts[i]).join(', ')}>
            <div className="chart-grid">
              {priorities.map((priority, i) => <div className="chart-row" key={priority}>
                <span>{priority}</span><div className="chart-lane"><i className={'bar bar-' + i} style={{ width: (amounts[i] / chartCap * 100) + '%' }} /></div><b>{amounts[i]}</b>
              </div>)}
            </div>
            <div className="chart-foot"><span><i className="legend-dot"/> Oportunidades em todas as origens</span><small>0 a {chartCap}</small></div>
          </div>
        </Panel>
        <Panel title="Saúde dos coletores" subtitle="Último estado registrado" action={<Activity size={19} className="panel-icon"/>}>
          <div className="source-mini">
            <State {...sources} onRetry={refresh}/>
            {monitored.map(s => <div className="source-mini-row" key={s.id}>
              <div className="source-symbol"><Waypoints size={17}/></div><div><b>{s.label}</b>
                <small>{s.message || (s.checked_at ? localDate(s.checked_at) : 'Aguardando primeira coleta')}</small></div>
              <Badge value={s.status}/>
            </div>)}
            <div className="collector-meta">{data.connectors.NOT_CONFIGURED || 0} fonte(s) sem configuração</div>
            <a href="#coletores" className="text-link">Abrir monitoramento <ChevronRight size={15}/></a>
          </div>
        </Panel>
      </div>
    </>}
    <Panel title="Oportunidades em destaque" subtitle="Classificadas pelo Opportunity Score"
      action={<a className="button secondary compact" href="#ranking">Ver ranking <ArrowRight size={15}/></a>}>
      <State {...recent} empty={recent.data?.total === 0} message="Execute uma coleta ou importe dados em Fontes de dados." onRetry={refresh}/>
      {!!recent.data?.items.length && <OpportunityTable rows={recent.data.items} select={select}/>}
    </Panel>
  </>
}

export function OpportunitiesPage({ mode, revision, refresh, select }: Common & { mode: string }) {
  const [q, setQ] = useState('')
  const [origin, setOrigin] = useState('')
  const [minimum, setMinimum] = useState('0')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ q, origin, min_score: minimum, size: mode === 'radar' ? '12' : '15', page: String(page),
    favorite: mode === 'favoritos' ? '1' : '0', selected: mode === 'projetos' ? '1' : '0' })
  const state = useApi<Page<Opportunity>>('opportunities?' + params, revision)
  return <>
    <Toolbar q={q} setQ={v => { setQ(v); setPage(1) }} origin={origin} setOrigin={v => { setOrigin(v); setPage(1) }}
      minimum={minimum} setMinimum={v => { setMinimum(v); setPage(1) }} />
    <State {...state} empty={state.data?.total === 0} onRetry={refresh} />
    {state.data && state.data.total > 0 && (mode === 'radar' ?
      <div className="radar-grid">{state.data.items.map(o => <article className="radar-card" key={o.id}>
        <div className="radar-top"><Badge value={o.origin}/><span className={'score ' + scoreColor(o.score)}>{o.score}</span></div>
        <h2>{o.title}</h2><p>{o.detail.problem}</p><small>{o.frequency} relato(s) · {o.confidence}% confiança</small>
        <div className="radar-bottom"><span>{o.detail.fit.executavel ? 'Executável' : o.priority}</span>
          <button className="text-link" onClick={() => select(o.id)}>Abrir ficha <ArrowRight size={15}/></button></div>
      </article>)}</div> : <section className="panel"><OpportunityTable rows={state.data.items} select={select}/></section>)}
    <Pagination data={state.data} change={setPage}/>
  </>
}

function Records<T>({ endpoint, revision, refresh, originFilter, render, headings }: {
  endpoint: string; revision: number; refresh: () => void; originFilter?: boolean;
  headings: string[]; render: (value: T) => ReactNode;
}) {
  const [q, setQ] = useState('')
  const [origin, setOrigin] = useState('')
  const [page, setPage] = useState(1)
  const state = useApi<Page<T>>(endpoint + '?' + new URLSearchParams({ q, origin, page: String(page), size: '15' }), revision)
  return <>
    <Toolbar q={q} setQ={v => { setQ(v); setPage(1) }} origin={origin}
      setOrigin={originFilter ? v => { setOrigin(v); setPage(1) } : undefined}/>
    <section className="panel">
      <State {...state} empty={state.data?.total === 0} onRetry={refresh}/>
      {!!state.data?.items.length && <div className="table-scroll"><table><thead><tr>{headings.map(h => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{state.data.items.map(render)}</tbody>
      </table></div>}
    </section>
    <Pagination data={state.data} change={setPage}/>
  </>
}

export function RecordsPage({ mode, ...props }: Common & { mode: string }) {
  const { select } = props
  if (mode === 'problemas') return <Records<Problem> {...props} originFilter endpoint="problems" headings={['Problema', 'Sinal', 'Idioma', 'Origem']}
    render={p => <tr key={p.document_id}><td className="primary-cell"><button className="title-link" onClick={() => select(p.cluster_id)}>{p.title || p.excerpt}</button><small>{p.excerpt}</small></td>
      <td>{p.kind}</td><td>{p.language}</td><td><Badge value={p.origin}/></td></tr>}/>
  if (mode === 'tendencias') return <Records<Trend> {...props} originFilter endpoint="trends" headings={['Oportunidade', 'Últimos 30 dias', '30 dias anteriores', 'Variação', 'Origem']}
    render={t => <tr key={t.opportunity_id}><td className="primary-cell"><button className="title-link" onClick={() => select(t.opportunity_id)}>{t.title}</button></td>
      <td>{t.current_count}<span className="spark" style={{width: `${Math.min(60,t.current_count*8)}px`}}/></td><td>{t.previous_count}</td>
      <td className={t.current_count > t.previous_count ? 'mint' : ''}>{t.current_count > t.previous_count ? '+' : ''}{t.current_count - t.previous_count}</td>
      <td><Badge value={t.origin}/></td></tr>}/>
  if (mode === 'historico') return <Records<Run> {...props} endpoint="runs" headings={['Fonte / canal', 'Estado', 'Início', 'Lidos', 'Novos', 'Detalhes']}
    render={r => <tr key={r.id}><td className="primary-cell">{r.label}<small>{r.channel}</small></td><td><Badge value={r.status}/></td>
      <td>{localDate(r.started_at)}</td><td>{r.fetched}</td><td>{r.inserted}</td><td>{r.message || '—'}</td></tr>}/>
  if (mode === 'competitiva') return <>
    <div className="notice"><span>Registre preços, lacunas e alternativas com uma URL na ficha da oportunidade.</span><a href="#radar" className="text-link">Abrir radar <ArrowRight size={15}/></a></div>
    <Records<Competitor> {...props} originFilter endpoint="competitors" headings={['Alternativa', 'Oportunidade', 'Preço publicado', 'Observação']}
      render={c => <tr key={c.id}><td className="primary-cell"><a href={c.url} target="_blank" rel="noreferrer">{c.name} <ExternalLink size={13}/></a></td>
        <td><button className="title-link" onClick={() => select(c.opportunity_id)}>{c.title}</button></td>
        <td>{c.price || 'Desconhecido'}</td><td>{c.notes}</td></tr>}/>
  </>
  return <Records<Log> {...props} endpoint="logs" headings={['Evento', 'Nível', 'Data', 'Detalhes']}
    render={l => <tr key={l.id}><td className="primary-cell">{l.event}</td><td>{l.level}</td><td>{localDate(l.happened_at)}</td>
      <td><code>{JSON.stringify(l.detail)}</code></td></tr>}/>
}

export function SourcesPage({ mode, revision, refresh }: Common & { mode: string }) {
  const state = useApi<Source[]>('sources', revision)
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')
  const [failure, setFailure] = useState('')
  const [editing, setEditing] = useState<Source>()
  async function action(key: string, operation: () => Promise<unknown>, describe: (result: unknown) => string) {
    setBusy(key); setMessage(''); setFailure('')
    try { setMessage(describe(await operation())); refresh() }
    catch (error) { setFailure((error as Error).message) }
    finally { setBusy('') }
  }
  function onImport(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    const data = new FormData(form)
    const file = data.get('file')
    if (!(file instanceof File) || !file.name) return
    const format = file.name.split('.').at(-1)?.toLowerCase()
    if (format !== 'csv' && format !== 'json') { setFailure('Escolha um arquivo CSV ou JSON.'); return }
    if (file.size > 2_000_000) { setFailure('Importação excede 2 MB.'); return }
    void action('import', () => api(`import?format=${format}&source=${encodeURIComponent(String(data.get('source')))}`,
      { method: 'POST', body: file, headers: { 'Content-Type': format === 'json' ? 'application/json' : 'text/csv' } }),
      result => { const r = result as { inserted: number; rejected: number }; form.reset(); return `Importação: ${r.inserted} novos, ${r.rejected} rejeitados.` })
  }
  function runSource(id?: string) {
    void action(id || 'collect', () => mutate('collect', id ? { source: id } : {}), result => {
      const rows = result as { source: string; status: string; inserted?: number; message?: string }[]
      return rows.map(r => `${r.source} · ${r.status}${r.inserted !== undefined ? ' · ' + r.inserted + ' novos' : ''}${r.message ? ' · ' + r.message : ''}`).join('\n')
    })
  }
  return <>
    <div className="action-bar">
      <button className="button primary" onClick={() => runSource()} disabled={!!busy}><Play size={16}/> Coletar fontes configuradas</button>
      <button className="button secondary" disabled={!!busy} onClick={() => action('analyze', () => mutate('analyze'),
        result => { const a = result as { scanned: number; problems: number }; return `Análise: ${a.scanned} lidos · ${a.problems} problemas.` })}><Radar size={16}/> Analisar pendentes</button>
      <button className="button secondary" onClick={refresh} disabled={!!busy}><RefreshCw size={15}/> Atualizar</button>
    </div>
    {busy && <State loading/>}
    {message && <div className="notice" role="status">{message}</div>}
    {failure && <div className="notice error" role="alert">{failure}</div>}
    {mode === 'fontes' && <Panel title="Importação de documentos" subtitle="CSV ou JSON com título, texto e URL da evidência · até 2 MB">
      <form className="inline-form" onSubmit={onImport}><label>Arquivo<input type="file" required name="file" accept=".json,.csv"/></label>
        <label>Fonte<select name="source">{(state.data || []).filter(s => s.id !== 'demo').map(s => <option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
        <button className="button secondary" disabled={!!busy}><FileUp size={16}/> Importar</button>
      </form>
    </Panel>}
    {editing && <Panel title={`Configurar ${editing.label}`} subtitle={editing.kind === 'stackoverflow' ? 'Termos para pesquisa na API.' : 'URL de um feed RSS ou Atom público e autorizado.'}>
      <form className="inline-form" onSubmit={e => {
        e.preventDefault()
        const data = Object.fromEntries(new FormData(e.currentTarget))
        void action(editing.id, () => mutate('sources/' + editing.id, data, 'PUT'),
          () => { setEditing(undefined); return 'Fonte atualizada.' })
      }}>
        {editing.kind === 'stackoverflow' ? <label>Consulta<input name="query" defaultValue={editing.config.query} maxLength={160}/></label>
          : <label>URL HTTPS<input name="url" type="url" defaultValue={editing.config.url} maxLength={1200}/></label>}
        <button className="button primary" disabled={!!busy}>Salvar fonte</button>
        <button className="button secondary" type="button" onClick={() => setEditing(undefined)}>Cancelar</button>
      </form>
    </Panel>}
    <Panel title={mode === 'fontes' ? 'Catálogo de fontes' : 'Estado dos coletores'}>
      <State {...state} onRetry={refresh}/>
      {!!state.data && <div className="table-scroll"><table><thead><tr><th>Fonte</th><th>Estado</th><th>Última tentativa</th><th>Mensagem</th><th>Ações</th></tr></thead>
        <tbody>{state.data.map(s => <tr key={s.id}><td className="primary-cell">{s.label}<small>{s.id}</small></td>
          <td><Badge value={s.status}/></td><td>{localDate(s.checked_at)}</td><td>{s.message || '—'}</td>
          <td><div className="table-actions">
            {s.kind !== 'mock' && s.kind !== 'manual' && <button className="icon-button" disabled={!!busy} aria-label={`Coletar ${s.label}`}
              onClick={() => runSource(s.id)}><CirclePlay size={16}/></button>}
            {mode === 'fontes' && ['feed','manual','stackoverflow'].includes(s.kind) && s.id !== 'import'
              && <button className="icon-button" disabled={!!busy} aria-label={`Configurar ${s.label}`}
                onClick={() => setEditing(s)}><SlidersHorizontal size={16}/></button>}
          </div></td></tr>)}</tbody></table></div>}
    </Panel>
  </>
}

const split = (name: unknown) => String(name || '').split(',').map(v => v.trim()).filter(Boolean)

export function FormsPage({ mode, revision, refresh }: Common & { mode: string }) {
  const profile = mode === 'perfil'
  const endpoint = profile ? 'profile' : 'settings'
  const state = useApi<Profile | Settings>(endpoint, revision)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const fields = Object.fromEntries(new FormData(e.currentTarget))
    const payload = profile ? { ...fields, skills: split(fields.skills), technologies: split(fields.technologies),
      interests: split(fields.interests), budget: Number(fields.budget), hours: Number(fields.hours) }
      : { interval_minutes: Number(fields.interval_minutes), min_score: Number(fields.min_score),
        daily_hour: Number(fields.daily_hour), weekly_day: Number(fields.weekly_day), telegram_enabled: fields.telegram_enabled === 'on' }
    setBusy(true); setError(''); setMessage('')
    try { await mutate(endpoint, payload, 'PUT'); setMessage('Alterações salvas.'); refresh() }
    catch (issue) { setError((issue as Error).message) } finally { setBusy(false) }
  }
  const p = profile ? state.data as Profile | undefined : undefined
  const s = !profile ? state.data as Settings | undefined : undefined
  return <Panel title={profile ? 'Competências e disponibilidade' : 'Agendamento e notificações'}
    subtitle={profile ? 'Estas informações ajustam a aderência e a estimativa de execução.' : 'Ative o worker para aplicar o agendamento; configure as credenciais no ambiente.'}>
    <State {...state} onRetry={refresh}/>
    {error && <div className="notice error">{error}</div>}
    {message && <div className="notice" role="status">{message}</div>}
    {(p || s) && <form className="form-grid settings-form" onSubmit={save}>
      {p && <>
        <label>Competências<input name="skills" defaultValue={p.skills.join(', ')} placeholder="Automação, engenharia de dados"/></label>
        <label>Tecnologias<input name="technologies" defaultValue={p.technologies.join(', ')} placeholder="Python, SQLite"/></label>
        <label className="full">Interesses<input name="interests" defaultValue={p.interests.join(', ')} placeholder="SaaS, desenvolvimento web, freelancing"/></label>
        <label>Horas por semana<input name="hours" type="number" min="0" max="168" required defaultValue={p.hours}/></label>
        <label>Orçamento disponível<input name="budget" type="number" min="0" max="10000000" step=".01" required defaultValue={p.budget}/></label>
        <label>Experiência<select name="experience" defaultValue={p.experience}>{['iniciante', 'intermediário', 'avançado'].map(v => <option key={v}>{v}</option>)}</select></label>
        <label>Dificuldade desejada<select name="difficulty" defaultValue={p.difficulty}>{['baixa', 'média', 'alta'].map(v => <option key={v}>{v}</option>)}</select></label>
      </>}
      {s && <>
        <div className="status-row full"><Badge value={s.worker_status}/> Último ciclo · {localDate(s.last_run)}</div>
        <label>Intervalo de coleta (minutos)<input name="interval_minutes" type="number" min="5" max="10080" required defaultValue={s.interval_minutes}/></label>
        <label>Score mínimo para alertas<input name="min_score" type="number" min="0" max="100" required defaultValue={s.min_score}/></label>
        <label>Hora local do resumo (0–23)<input name="daily_hour" type="number" min="0" max="23" required defaultValue={s.daily_hour}/></label>
        <label>Dia do relatório semanal<select name="weekly_day" defaultValue={s.weekly_day}>
          {['Segunda','Terça','Quarta','Quinta','Sexta','Sábado','Domingo'].map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>
        <label className="check full"><input type="checkbox" name="telegram_enabled" defaultChecked={s.telegram_enabled}/> Ativar integração Telegram</label>
      </>}
      <button className="button primary" disabled={busy}>{busy ? 'Salvando…' : 'Salvar alterações'}</button>
    </form>}
  </Panel>
}

export function ReportsPage({ revision, refresh }: Common) {
  const [report, setReport] = useState<Report>()
  const [period, setPeriod] = useState('weekly')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function open(id?: number) {
    setBusy(true); setError('')
    try {
      setReport(id ? await api<Report>('reports/' + id) : await mutate<Report>('reports', { period }))
      if (!id) refresh()
    } catch (issue) { setError((issue as Error).message) } finally { setBusy(false) }
  }
  function exportReport() {
    if (!report) return
    const url = URL.createObjectURL(new Blob([report.body], { type: 'text/markdown;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url; a.download = `wdte-relatorio-${report.id}.md`; a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  return <>
    <div className="action-bar"><select aria-label="Período do relatório" value={period} onChange={e => setPeriod(e.target.value)}>
      <option value="weekly">Semanal</option><option value="daily">Diário</option></select>
      <button className="button primary" disabled={busy} onClick={() => open()}><Download size={16}/> Gerar relatório</button></div>
    <State loading={busy} error={error || undefined}/>
    {report && <Panel title={`Relatório #${report.id}`} action={<button className="button secondary" onClick={exportReport}>
      <ArrowDownToLine size={16}/> Exportar Markdown</button>}><pre className="report">{report.body}</pre></Panel>}
    <Records<Report> revision={revision} refresh={refresh} endpoint="reports" headings={['Relatório', 'Período', 'Gerado em']}
      render={r => <tr key={r.id}><td className="primary-cell"><button className="title-link" disabled={busy} onClick={() => open(r.id)}>Relatório #{r.id}</button></td>
        <td>{r.period === 'weekly' ? 'Semanal' : 'Diário'}</td><td>{localDate(r.created_at)}</td></tr>}/>
  </>
}


type AiHealth = { base?: string; model?: string; local?: boolean; authorized?: boolean;
  reachable?: boolean; models?: string[]; model_available?: boolean; error?: string;
  configured?: boolean; breaker_open?: boolean }

export function IntelligencePage({ revision, refresh }: Common) {
  const usage = useApi<AiUsage>('ai/usage?days=1', revision)
  const health = useApi<AiHealth>('ai/health', revision)
  const queue = useApi<QueueState>('jobs?limit=10', revision)
  const [notice, setNotice] = useState('')
  async function drain() {
    try { await mutate('queue/drain', { limit: 4 }); setNotice('Fila processada.'); refresh() }
    catch (error) { setNotice((error as Error).message) }
  }
  return <>
    <div className="action-bar">
      <button className="button primary" onClick={drain}><Play size={16}/> Processar fila</button>
      <button className="button secondary" onClick={refresh}><RefreshCw size={15}/> Atualizar</button>
    </div>
    {notice && <div className="notice" role="status">{notice}</div>}
    <div className="overview-grid">
      <Panel title="Gateway de IA" subtitle="Endpoint compatível com OpenAI (NEXUS)">
        <State {...health} onRetry={refresh}/>
        {health.data && <div className="source-mini">
          <div className="source-mini-row"><div><b>{health.data.reachable ? 'Acessível' : 'Indisponível'}</b>
            <small>{health.data.base || 'Não configurado'}</small></div>
            <Badge value={health.data.reachable ? 'OK' : 'DEGRADED'}/></div>
          <div className="collector-meta">Modelo: {health.data.model || '—'}</div>
          {health.data.model_available === false && <div className="notice error">O modelo configurado não consta em /v1/models.</div>}
          {health.data.error && <div className="collector-meta">{health.data.error}</div>}
          <div className="collector-meta">{health.data.breaker_open ? 'Circuit breaker aberto.' : 'Circuit breaker fechado.'}</div>
        </div>}
      </Panel>
      <Panel title="Consumo de tokens" subtitle="Janela de 24 horas">
        <State {...usage} onRetry={refresh}/>
        {usage.data && <div className="metrics metrics-compact">
          <Metric label="Chamadas" value={usage.data.calls} detail={`${usage.data.cache_hits} do cache`} kind="data"/>
          <Metric label="Tokens" value={usage.data.total_tokens} detail={`${usage.data.prompt_tokens} entrada · ${usage.data.completion_tokens} saída`} kind="signal"/>
          <Metric label="Latência média" value={Math.round(usage.data.avg_latency_ms)} detail="milissegundos" kind="source"/>
        </div>}
      </Panel>
    </div>
    <Panel title="Fila de tarefas" subtitle="Coleta e análise executam fora do ciclo HTTP">
      <State {...queue} onRetry={refresh}/>
      {!!queue.data?.items.length && <div className="table-scroll"><table>
        <thead><tr><th>Tarefa</th><th>Tipo</th><th>Estado</th><th>Criada</th><th>Tentativas</th><th>Erro</th></tr></thead>
        <tbody>{queue.data.items.map(t => <tr key={t.id}>
          <td className="primary-cell">#{t.id}</td><td>{t.kind}</td><td><Badge value={t.status}/></td>
          <td>{localDate(t.created_at)}</td><td>{t.attempts}</td><td>{t.error || '—'}</td>
        </tr>)}</tbody></table></div>}
      {queue.data && queue.data.items.length === 0 && <p>Nenhuma tarefa registrada.</p>}
    </Panel>
  </>
}
