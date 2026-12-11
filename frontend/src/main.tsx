import * as Dialog from '@radix-ui/react-dialog'
import { Activity, ArrowUpRight, AudioLines, Bookmark, ChartNoAxesCombined, ChevronDown,
  ChevronRight, Crosshair, Database, FileText, FolderOpen, History, LayoutDashboard,
  ListFilter, Menu, Radio, Radar, ScanSearch, Search, Settings, Terminal, UserRound, X, type LucideIcon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { useApi, type Opportunity, type Problem } from './api'
import { Badge, OpportunitySheet, State } from './components'
import { FormsPage, IntelligencePage, OpportunitiesPage, OverviewPage, RecordsPage, ReportsPage, SourcesPage } from './pages'
import './style.css'

type NavItem = { id: string; label: string; title?: string; description: string; icon: LucideIcon }
const groups: { label: string; items: NavItem[] }[] = [
  { label: 'INTELIGÊNCIA', items: [
    { id: 'visao-geral', label: 'Visão geral', description: 'Acompanhe sinais de demanda, oportunidades e a saúde das fontes.', icon: LayoutDashboard },
    { id: 'radar', label: 'Radar de oportunidades', description: 'Explore hipóteses de produto fundamentadas nos relatos coletados.', icon: Radar },
    { id: 'ranking', label: 'Ranking', title: 'Ranking de oportunidades', description: 'Compare pontuação, confiança e frequência de cada oportunidade.', icon: ListFilter },
    { id: 'tendencias', label: 'Tendências', description: 'Compare documentos publicados em duas janelas consecutivas de 30 dias.', icon: ChartNoAxesCombined },
    { id: 'problemas', label: 'Problemas detectados', description: 'Revise os relatos que deram origem às oportunidades.', icon: ScanSearch },
    { id: 'competitiva', label: 'Inteligência competitiva', description: 'Consulte alternativas e observações vinculadas a evidências.', icon: Crosshair },
  ] },
  { label: 'OPERAÇÃO', items: [
    { id: 'fontes', label: 'Fontes de dados', description: 'Configure fontes autorizadas e importe documentos verificáveis.', icon: Database },
    { id: 'coletores', label: 'Monitoramento', title: 'Monitoramento de coletores', description: 'Execute coletas e acompanhe o estado de cada integração.', icon: Radio },
    { id: 'historico', label: 'Histórico de coleta', description: 'Consulte lotes, horários, falhas e contagens de ingestão.', icon: History },
    { id: 'relatorios', label: 'Relatórios', description: 'Gere, consulte e exporte resumos diários e semanais.', icon: FileText },
    { id: 'ia', label: 'Inteligência e IA', description: 'Monitore o gateway, o consumo de tokens e a fila de tarefas.', icon: Activity },
    { id: 'logs', label: 'Logs e diagnóstico', description: 'Inspecione os eventos registrados pelo sistema.', icon: Terminal },
  ] },
  { label: 'ESPAÇO PESSOAL', items: [
    { id: 'perfil', label: 'Perfil de competências', description: 'Personalize o radar com suas habilidades e disponibilidade.', icon: UserRound },
    { id: 'favoritos', label: 'Favoritos', title: 'Oportunidades favoritas', description: 'Revisite oportunidades que você salvou para investigar.', icon: Bookmark },
    { id: 'projetos', label: 'Projetos selecionados', description: 'Acesse as oportunidades escolhidas e exporte seus planos de MVP.', icon: FolderOpen },
    { id: 'configuracoes', label: 'Configurações', description: 'Ajuste a frequência de coleta e as notificações do Telegram.', icon: Settings },
  ] },
]
const items = groups.flatMap(group => group.items)

function current(): NavItem {
  return items.find(item => item.id === window.location.hash.slice(1).split('/')[0]) || items[0]
}

function linkedOpportunity() {
  const match = /^#radar\/(\d+)$/.exec(window.location.hash)
  const id = Number(match?.[1])
  return Number.isSafeInteger(id) && id > 0 ? id : undefined
}

function SearchModal({ close, select }: { close: () => void; select: (id: number) => void }) {
  const [query, setQuery] = useState('')
  const [revision, revise] = useState(0)
  const state = useApi<{ opportunities: Opportunity[]; problems: Problem[] }>('search?' + new URLSearchParams({ q: query }), revision)
  const ready = query.trim().length >= 2
  const open = (id: number) => { close(); select(id) }
  return <Dialog.Root open onOpenChange={on => !on && close()}><Dialog.Portal>
    <Dialog.Overlay className="overlay"/>
    <Dialog.Content className="search-modal">
      <div className="sheet-top"><Dialog.Title>Busca global</Dialog.Title>
        <Dialog.Close className="icon-button" aria-label="Fechar busca"><X size={19}/></Dialog.Close></div>
      <Dialog.Description>Pesquise oportunidades e problemas detectados.</Dialog.Description>
      <label className="search-field"><Search size={18}/><input autoFocus aria-label="Consulta global"
        value={query} onChange={event => setQuery(event.target.value)} placeholder="Ex.: conciliação, backup, automação" maxLength={180}/></label>
      {ready && <State {...state} empty={state.data?.opportunities.length === 0 && state.data?.problems.length === 0} onRetry={() => revise(v => v+1)}/>}
      {ready && !!state.data?.opportunities.length && <div className="search-results"><h3>Oportunidades</h3>
        {state.data.opportunities.map(o => <button key={o.id} onClick={() => open(o.id)}><span>{o.title}</span><Badge value={o.origin}/><ArrowUpRight size={15}/></button>)}</div>}
      {ready && !!state.data?.problems.length && <div className="search-results"><h3>Problemas</h3>
        {state.data.problems.map(p => <button key={p.document_id} onClick={() => open(p.cluster_id)}><span>{p.title || p.excerpt}</span><Badge value={p.origin}/><ArrowUpRight size={15}/></button>)}</div>}
    </Dialog.Content>
  </Dialog.Portal></Dialog.Root>
}

function App() {
  const [nav, setNav] = useState(current)
  const [revision, revise] = useState(0)
  const [opportunity, select] = useState<number | undefined>(linkedOpportunity)
  const [search, setSearch] = useState(false)
  const [menu, setMenu] = useState(false)
  const health = useApi<{ status: string }>('health', revision)
  const state = useApi<{ origins: { MOCK?: { documents: number }; IMPORT?: { documents: number } } }>('overview', revision)
  const refresh = () => revise(v => v + 1)
  useEffect(() => {
    function navigate() { setNav(current()); select(linkedOpportunity()); setMenu(false); window.scrollTo(0, 0) }
    function shortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setSearch(true) }
      if (event.key === 'Escape') setMenu(false)
    }
    window.addEventListener('hashchange', navigate)
    window.addEventListener('keydown', shortcut)
    return () => { window.removeEventListener('hashchange', navigate); window.removeEventListener('keydown', shortcut) }
  }, [])
  const args = { revision, refresh, select, mode: nav.id }
  const page = nav.id === 'visao-geral' ? <OverviewPage {...args}/> : ['radar','ranking','favoritos','projetos'].includes(nav.id)
    ? <OpportunitiesPage {...args}/> : ['fontes','coletores'].includes(nav.id) ? <SourcesPage {...args}/>
    : ['perfil','configuracoes'].includes(nav.id) ? <FormsPage {...args}/> : nav.id === 'relatorios' ? <ReportsPage {...args}/>
    : nav.id === 'ia' ? <IntelligencePage {...args}/>
    : <RecordsPage {...args}/>
  return <div className="app">
    {menu && <button className="mobile-overlay" aria-label="Fechar menu" onClick={() => setMenu(false)}/>}
    <aside className={'sidebar' + (menu ? ' sidebar-open' : '')}>
      <a className="brand" href="#visao-geral" aria-label="WDTE, Visão geral" onClick={() => setMenu(false)}>
        <span className="brand-icon"><AudioLines size={21}/></span>
        <span><strong>WDTE</strong><small>Why Doesn’t This Exist?</small></span>
      </a>
      <nav aria-label="Navegação principal">{groups.map(group => <div className="nav-group" key={group.label}><p>{group.label}</p>
        {group.items.map(({id, label, icon: Icon}) => <a href={'#' + id} className={nav.id === id ? 'active' : ''}
          aria-current={nav.id === id ? 'page' : undefined} key={id} onClick={() => setMenu(false)}><Icon size={16}/><span>{label}</span></a>)}
      </div>)}</nav>
      <a className="sidebar-footer" href="#configuracoes" onClick={() => setMenu(false)}>
        <span className="avatar"><UserRound size={17}/></span><span><b>Workspace local</b><small>Configurações</small></span><ChevronDown size={15}/>
      </a>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <button className="icon-button menu-toggle" aria-label="Abrir menu" aria-expanded={menu} onClick={() => setMenu(!menu)}><Menu size={20}/></button>
        <div className="breadcrumb"><span>Workspace</span><ChevronRight size={13}/><b>{nav.label}</b></div>
        <div className="top-actions"><button className="global-search" onClick={() => setSearch(true)}><Search size={16}/><span>Busca global</span><kbd>Ctrl K</kbd></button>
          <span className={'health ' + (health.error ? 'unhealthy' : '')}><i/>{health.loading ? 'Conectando' : health.error ? 'API indisponível' : 'API conectada'}</span>
        </div>
      </header>
      <main id="conteudo">
        <div className="page-head"><div><h1>{nav.title || nav.label}</h1><p>{nav.description}</p></div>
          {nav.id === 'visao-geral' && <a className="button primary" href="#radar"><Radar size={17}/> Explorar radar</a>}
        </div>
        {nav.id === 'visao-geral' && !!state.data?.origins.MOCK?.documents &&
          <div className="demo-note"><Activity size={15}/> Esta visão contém dados simulados. A origem aparece em cada oportunidade.</div>}
        <div className="page-content" key={nav.id}>{page}</div>
      </main>
    </div>
    {search && <SearchModal close={() => setSearch(false)} select={select}/>}
    {opportunity !== undefined && <OpportunitySheet key={opportunity} id={opportunity} close={() => {
      if (linkedOpportunity() !== undefined) window.history.replaceState(null, '', '#radar')
      select(undefined)
    }} update={refresh}/>}
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
