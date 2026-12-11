import * as Dialog from '@radix-ui/react-dialog'
import { Activity, AlertCircle, ArrowDownToLine, ArrowLeft, ArrowRight, Bookmark, CircleHelp,
  Crosshair, Database, ExternalLink, FolderPlus, LoaderCircle, X } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { mutate, useApi, type Opportunity, type OpportunityDetail, type Page } from './api'

export const priorities = ['Excepcional', 'Alta prioridade', 'Promissora', 'Investigar', 'Baixa prioridade']
export const scoreLabels: Record<string, string> = {
  intensidade: 'Intensidade do problema', frequencia: 'Frequência da demanda',
  pagamento: 'Disposição a pagar', competicao: 'Lacuna competitiva',
  viabilidade: 'Viabilidade técnica', perfil: 'Compatibilidade com habilidades',
  mercado: 'Potencial de mercado', evidencias: 'Qualidade das evidências',
  recorrencia: 'Recorrência comercial',
}
const statusLabels: Record<string, string> = {
  LIVE: 'Ao vivo', IMPORT: 'Importado', MOCK: 'Simulado', DEGRADED: 'Degradado',
  NOT_CONFIGURED: 'Sem configuração', BLOCKED: 'Bloqueado', RUNNING: 'Em execução', OK: 'Operacional',
  PENDING: 'Pendente', OPERATIONAL: 'Operacional', AUTH_REQUIRED: 'Requer credenciais',
  RATE_LIMITED: 'Limite de requisições', UNAVAILABLE: 'Indisponível',
  MODEL_LIST_VERIFIED: 'Lista de modelos verificada', NOT_VERIFIED: 'Aguardando confirmação',
}

export function Badge({ value }: { value: string }) {
  return <span className={'badge badge-' + value.toLowerCase()} title={value}><i />{statusLabels[value] || value}</span>
}

export function localDate(value?: string | null) {
  if (!value) return '—'
  return new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value))
}

export function State({ loading, error, empty, message, onRetry }: {
  loading?: boolean; error?: string; empty?: boolean; message?: string; onRetry?: () => void;
}) {
  if (loading) return <div className="state" role="status"><LoaderCircle className="spin" /> Carregando…</div>
  if (error) return <div className="state error" role="alert"><AlertCircle />{error}
    {onRetry && <button className="button secondary" onClick={onRetry}>Tentar novamente</button>}</div>
  if (empty) return <div className="state"><Database />{message || 'Nenhum resultado para esta seleção.'}</div>
  return null
}

export function Panel({ title, subtitle, action, children, className = '' }: {
  title: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={'panel ' + className}>
    <header className="panel-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</header>
    {children}
  </section>
}

export function Toolbar({ q, setQ, origin, setOrigin, minimum, setMinimum }: {
  q: string; setQ: (value: string) => void; origin?: string; setOrigin?: (value: string) => void;
  minimum?: string; setMinimum?: (value: string) => void;
}) {
  return <div className="filters">
    <input aria-label="Filtrar resultados" placeholder="Filtrar resultados…" value={q} onChange={e => setQ(e.target.value)} />
    {setOrigin && <select aria-label="Origem" value={origin} onChange={e => setOrigin(e.target.value)}>
      <option value="REAL">Coletados e importados</option><option value="LIVE">Coleta direta</option>
      <option value="IMPORT">Importado</option><option value="MOCK">Simulado</option>
    </select>}
    {setMinimum && <select aria-label="Score mínimo" value={minimum} onChange={e => setMinimum(e.target.value)}>
      <option value="0">Qualquer score</option><option value="40">40 ou mais</option>
      <option value="60">60 ou mais</option><option value="75">75 ou mais</option><option value="90">90 ou mais</option>
    </select>}
  </div>
}

export function Pagination<T>({ data, change }: { data?: Page<T>; change: (page: number) => void }) {
  if (!data || data.total <= data.size) return null
  const max = Math.ceil(data.total / data.size)
  return <footer className="pagination"><span>Página {data.page} de {max} · {data.total} resultados</span>
    <div><button className="icon-button" aria-label="Página anterior" disabled={data.page <= 1} onClick={() => change(data.page - 1)}><ArrowLeft size={16}/></button>
    <button className="icon-button" aria-label="Próxima página" disabled={data.page >= max} onClick={() => change(data.page + 1)}><ArrowRight size={16}/></button></div>
  </footer>
}

export function scoreColor(score: number) {
  if (score >= 60) return 'mint'
  if (score >= 40) return 'amber'
  return 'muted'
}

export function OpportunityTable({ rows, select }: { rows: Opportunity[]; select: (id: number) => void }) {
  return <div className="table-scroll"><table>
    <thead><tr><th>Oportunidade</th><th>Score</th><th>Confiança</th><th>Relatos</th><th>Origem</th><th aria-label="Abrir" /></tr></thead>
    <tbody>{rows.map(row => <tr key={row.id}>
      <td className="primary-cell"><button className="title-link" onClick={() => select(row.id)}>{row.title}</button>
        <small>{row.priority} · {row.detail.category}</small></td>
      <td><span className={'score ' + scoreColor(row.score)}>{row.score}</span>
        {row.provisional ? <small className="prov" title="Faltam critérios revisados com fonte">prov · pot. {row.potential}</small>
          : <small>validado</small>}</td>
      <td>{row.confidence}%</td><td>{row.frequency}</td><td><Badge value={row.origin} /></td>
      <td><button className="icon-button unobtrusive" aria-label={'Abrir ' + row.title} onClick={() => select(row.id)}><ArrowRight size={16} /></button></td>
    </tr>)}</tbody>
  </table></div>
}

export function OpportunitySheet({ id, close, update }: { id: number; close: () => void; update: () => void }) {
  const [revision, revise] = useState(0)
  const [evidencePage, setEvidencePage] = useState(1)
  const state = useApi<OpportunityDetail>(`opportunities/${id}?evidence_page=${evidencePage}`, revision)
  const [criterion, setCriterion] = useState("competicao")
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const o = state.data
  const detail = o?.detail
  async function action(path: string, data: unknown, method = 'POST') {
    setBusy(true); setNotice('')
    try {
      await mutate(`opportunities/${id}/${path}`, data, method)
      revise(v => v + 1); update()
    } catch (error) { setNotice((error as Error).message) } finally { setBusy(false) }
  }
  function saveCompetitor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void action('competitors', Object.fromEntries(new FormData(event.currentTarget)))
  }
  function saveAssessment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = Object.fromEntries(new FormData(event.currentTarget))
    void action('assessments', { ...fields, points: Number(fields.points) })
  }
  return <Dialog.Root open onOpenChange={open => !open && close()}>
    <Dialog.Portal><Dialog.Overlay className="overlay" /><Dialog.Content className="sheet">
      <div className="sheet-top"><span><Crosshair size={16} /> Oportunidade #{id}</span>
        <Dialog.Close className="icon-button" aria-label="Fechar ficha"><X size={19}/></Dialog.Close>
      </div>
      <Dialog.Title>{o?.title || 'Ficha de oportunidade'}</Dialog.Title>
      <Dialog.Description className="sr-only">Análise, evidências, alternativas e plano de MVP.</Dialog.Description>
      <State {...state} onRetry={() => revise(v => v + 1)} />
      {notice && <div role="alert" className="notice error">{notice}</div>}
      {o && detail && <>
        <div className="sheet-meta"><Badge value={o.origin}/><span className={scoreColor(o.score)}>{o.score}/100 · {o.priority}</span>
          <span>{o.confidence}% confiança</span><span>{o.frequency} relato(s)</span></div>
        <div className={'score-state ' + (o.provisional ? 'is-provisional' : 'is-validated')}>
          {o.provisional
            ? <>Score provisório. Potencial de {o.potential}/100 se a lacuna competitiva e o mercado forem comprovados com fonte.</>
            : <>Score validado com evidências revisadas.</>}
        </div>
        <div className="sheet-actions">
          <button className="button secondary" disabled={busy} onClick={() => action('favorite', { value: !o.favorite }, 'PUT')}>
            <Bookmark size={15} />{o.favorite ? 'Remover dos favoritos' : 'Favoritar'}
          </button>
          <button className="button secondary" disabled={busy} onClick={() => action('selected', { value: !o.selected }, 'PUT')}>
            <FolderPlus size={15} />{o.selected ? 'Remover do projeto' : 'Selecionar projeto'}
          </button>
          <a className="button secondary" href={`/api/opportunities/${id}/plan`} download><ArrowDownToLine size={15} /> Exportar plano</a>
        </div>
        <section className="sheet-section"><h3>Problema observado</h3><blockquote>{detail.problem}</blockquote><p>Público-alvo · {detail.audience}</p>
          {detail.evidence_kinds?.includes('technical_issue') && <p>Inclui relato técnico de produto.</p>}
        </section>
        <section className="sheet-section"><h3>Composição do score</h3><div className="score-list">
          {Object.entries(detail.score_breakdown).map(([key, score]) => <div key={key}>
            <span>{scoreLabels[key] || key}</span><b>{score.points}/{score.max}</b><small>{score.reason} {score.url && <a href={score.url} target="_blank" rel="noreferrer">Fonte <ExternalLink size={10}/></a>}</small>
          </div>)}</div>
          {detail.scores && <dl className="score-list">
            {Object.entries({ skill_match: 'Aderência', market_demand: 'Mercado', competition: 'Lacuna competitiva',
              feasibility: 'Viabilidade estimada' }).map(([key, label]) => <div key={key}>
                <dt>{label}</dt><dd>{detail.scores?.[key] == null ? 'Desconhecido' : `${detail.scores[key]}/100`}</dd>
              </div>)}
          </dl>}
          <details className="score-review"><summary>Revisar critério com evidência</summary>
            <form className="form-grid" onSubmit={saveAssessment}>
              <label>Critério<select name="criterion" value={criterion} onChange={e => setCriterion(e.target.value)}>
                {['competicao','mercado','viabilidade','recorrencia'].map(key => <option key={key} value={key}>{scoreLabels[key]}</option>)}
              </select></label>
              <label>Pontos (0–{detail.score_breakdown[criterion].base_max ?? detail.score_breakdown[criterion].max})<input name="points" type="number" min={0}
                max={detail.score_breakdown[criterion].base_max ?? detail.score_breakdown[criterion].max} required/></label>
              <label className="full">Link da evidência<input name="url" type="url" required maxLength={1800}/></label>
              <label className="full">Justificativa<textarea name="reason" rows={2} required maxLength={500}/></label>
              <button className="button secondary" disabled={busy}>Salvar revisão</button>
            </form>
          </details>
        </section>
        <section className="sheet-section"><h3>Evidências originais</h3><ul className="evidence">
          {o.evidence.map(e => <li key={e.id}>
            {e.origin === 'MOCK' ? <strong>{e.title}</strong> : <a href={e.url} target="_blank" rel="noreferrer">{e.title} <ExternalLink size={13} /></a>}
            <p>{e.excerpt}</p><small>{e.source_id} · {e.language} · {localDate(e.published_at)}
              {e.detector && ` · ${e.detector_model || e.detector}`}</small>
          </li>)}</ul>
          {o.frequency > 50 && <Pagination data={{items: o.evidence, total: o.frequency, size: 50, page: evidencePage}} change={setEvidencePage}/>}
        </section>
        <section className="sheet-section"><h3>Hipótese de solução</h3>
          <p>{detail.solution}</p><p>{detail.differentials}</p><p>{detail.business_model}</p>
          <div className="chip-row">{detail.technologies.map(t => <span className="chip" key={t}>{t}</span>)}</div>
          <p>{detail.difficulty} · {detail.effort_hours} h estimadas · {detail.fit.semanas_estimadas ?? '—'} semanas no seu ritmo</p>
          <p>{detail.fit.interesse ? 'Compatível com seus interesses.' : 'Interesse ainda não confirmado.'} {detail.fit.executavel ? 'Executável no perfil atual.' : 'Execução requer revisão do perfil ou escopo.'}</p>
          <p>{detail.fit.custo}</p>
          {!!detail.fit.competencias_faltantes?.length && <p>Competências a desenvolver · {detail.fit.competencias_faltantes.join(', ')}</p>}
        </section>
        {([['Plano de MVP', detail.mvp], ['Estratégia de validação', detail.validation], ['Riscos', detail.risks]] as const).map(([label, values]) =>
          <section className="sheet-section" key={label}><h3>{label}</h3><ol>{values.map(value => <li key={value}>{value}</li>)}</ol></section>)}
        <section className="sheet-section"><h3>Alternativas e concorrentes</h3>
          {o.competitors.length === 0 && <p><CircleHelp size={15}/> Espaço competitivo incerto. Registre evidências de pesquisa.</p>}
          <ul className="evidence">{o.competitors.map(c => <li key={c.id}><a href={c.url} target="_blank" rel="noreferrer">{c.name} <ExternalLink size={13}/></a>
            <p>{c.price || 'Preço desconhecido'} · {c.notes}</p></li>)}</ul>
          <form className="form-grid" onSubmit={saveCompetitor}>
            <label>Nome<input name="name" required maxLength={120}/></label>
            <label>Link da evidência<input name="url" type="url" required maxLength={1800}/></label>
            <label>Preço publicado<input name="price" maxLength={180}/></label>
            <label>Funcionalidades observadas<input name="features" maxLength={1200}/></label>
            <label className="full">Observação documentada<textarea name="notes" required maxLength={2000} rows={3} placeholder="Funcionalidades ausentes, reclamações, alternativa gratuita ou barreira de entrada"/></label>
            <button className="button secondary" disabled={busy}>Registrar alternativa</button>
          </form>
        </section>
      </>}
    </Dialog.Content></Dialog.Portal>
  </Dialog.Root>
}

export function Metric({ label, value, detail, kind }: { label: string; value: number; detail: string; kind: 'signal'|'data'|'problem'|'source' }) {
  const Icon = { signal: Crosshair, data: Database, problem: Activity, source: CircleHelp }[kind]
  return <div className="metric"><div className="metric-heading"><span>{label}</span><div className={`metric-icon metric-${kind}`}><Icon size={17}/></div></div>
    <strong>{value.toLocaleString('pt-BR')}</strong><small>{detail}</small></div>
}
