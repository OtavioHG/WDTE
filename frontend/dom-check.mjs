import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const { JSDOM, VirtualConsole } = require(process.env.WDTE_JSDOM_PATH || 'jsdom')
const cwd = fileURLToPath(new URL('..', import.meta.url))
const directory = await mkdtemp(join(tmpdir(), 'wdte-dom-'))
const env = { ...process.env, WDTE_DB: join(directory, 'test.sqlite'), WDTE_AI_URL: '', WDTE_AI_MODEL: '' }
const python = process.env.WDTE_TEST_PYTHON || 'python3'
let dom, bridge
try {
  for (const argv of [['demo'], ['import', 'examples/hackernews-public.json', '--source', 'hackernews'], ['analyze', '--all']]) {
    const result = spawnSync(python, ['-m', 'wdte', ...argv], { cwd, env, encoding: 'utf8' })
    assert.equal(result.status, 0, result.stderr || result.error?.message)
  }
  bridge = spawn(python, ['-m', 'tests.api_bridge'], { cwd, env, stdio: ['pipe','pipe','inherit'] })
  const queue = []
  createInterface({ input: bridge.stdout }).on('line', line => queue.shift()?.(JSON.parse(line)))
  const raw = await readFile(join(cwd, 'wdte/static/index.html'), 'utf8')
  const entry = raw.match(/src="([^"]+\.js)"/)?.[1]
  assert.ok(entry, 'Este teste requer npm run build.')
  const errors = []
  const consoleOutput = new VirtualConsole()
  consoleOutput.on('jsdomError', error => errors.push(error.message))
  dom = new JSDOM(raw, { url: 'http://127.0.0.1:8899/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole: consoleOutput })
  const { window } = dom
  window.scrollTo = () => {}
  window.fetch = (url, options = {}) => new Promise(resolve => {
    queue.push(({ status, data }) => resolve({ ok: status === 200, json: async () => data }))
    bridge.stdin.write(JSON.stringify({ method: options.method || 'GET', path: String(url), body: options.body || '' }) + '\n')
  })
  window.eval(await readFile(join(cwd, 'wdte/static', entry), 'utf8'))
  const document = window.document
  function find(selector, text) {
    return [...document.querySelectorAll(selector)].find(el => el.textContent.includes(text))
  }
  async function waitFor(test, label) {
    for (let i = 0; i < 100; i++) {
      const value = test()
      if (value) return value
      await new Promise(resolve => setTimeout(resolve, 25))
    }
    throw new Error(`Não encontrado: ${label}; erros: ${errors.join('; ')}`)
  }
  const click = async (selector, text) => (await waitFor(() => find(selector, text), text)).click()
  await waitFor(() => find('span', 'API conectada'), 'conexão da API')
  window.location.hash = '#fontes'
  await click('button', 'Coletar fontes configuradas')
  await waitFor(() => find('[role=status]', 'na fila'), 'comprovante de coleta enfileirada')
  await click('button', 'Analisar pendentes')
  await waitFor(() => find('[role=status]', 'Tarefa #2'), 'comprovante de análise enfileirada')
  await waitFor(() => document.querySelector('[aria-label="Configurar Stack Overflow"]'), 'configuração de fonte')
  document.querySelector('[aria-label="Configurar Stack Overflow"]').click()
  const input = await waitFor(() => document.querySelector('input[name=query]'), 'consulta da fonte')
  input.value = 'attachment workflow'
  await click('button', 'Salvar fonte')
  await waitFor(() => find('[role=status]', 'Fonte atualizada.'), 'persistência da configuração')
  await click('button', 'Busca global')
  const search = await waitFor(() => document.querySelector('input[aria-label="Consulta global"]'), 'busca global')
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(search, 'Hacker News alternative')
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  await click('.search-results button', 'Hacker News alternative')
  await click('button', 'Favoritar')
  await waitFor(() => find('button', 'Remover dos favoritos'), 'favorito persistido')
  await click('button', 'Selecionar projeto')
  await waitFor(() => find('button', 'Remover do projeto'), 'projeto persistido')
  assert.match(find('.evidence a', 'Hacker News alternative').href, /50826155/)
  document.querySelector('button[aria-label="Fechar ficha"]').click()
  window.location.hash = '#favoritos'
  await waitFor(() => find('tbody button', 'Hacker News alternative'), 'página de favoritos')
  window.location.hash = '#ranking'
  await waitFor(() => find('h1', 'Ranking'), 'rota de ranking')
  const filter = await waitFor(() => document.querySelector('select[aria-label="Origem"]'), 'filtro de ranking')
  filter.value = 'MOCK'
  filter.dispatchEvent(new window.Event('change', { bubbles: true }))
  await waitFor(() => find('tbody .badge', 'Simulado'), 'ranking filtrado para demonstração')
  window.location.hash = '#historico'
  await waitFor(() => find('tbody .badge', 'Importado'), 'histórico de importação')
  window.location.hash = '#configuracoes'
  await waitFor(() => find('.status-row', 'Requer credenciais'), 'estado Telegram')
  const paused = await waitFor(() => document.querySelector('input[name=worker_paused]'), 'pausa do worker')
  paused.click()
  await click('button', 'Salvar alterações')
  await waitFor(() => find('[role=status]', 'Alterações salvas.'), 'configuração do worker salva')
  window.location.hash = '#ia'
  await waitFor(() => find('.status-row', 'SQLite ok'), 'diagnóstico do banco')
  await waitFor(() => find('h2', 'Gateway de IA'), 'diagnóstico do gateway')
  const queued = await waitFor(() => [...document.querySelectorAll('tbody tr')].find(row =>
    row.cells[0]?.textContent === '#1' && row.querySelector('button')), 'coleta pendente')
  queued.querySelector('button').click()
  await waitFor(() => find('[role=status]', 'cancelada'), 'cancelamento da coleta')
  await click('button', 'Processar fila')
  await waitFor(() => find('tbody .badge', 'DONE'), 'fila persistida')
  window.location.hash = '#relatorios'
  await click('button', 'Gerar relatório')
  await waitFor(() => find('button', 'Exportar Markdown'), 'relatório salvo')
  assert.match(document.querySelector('pre.report').textContent, /IMPORT/)
  assert.deepEqual(errors, [])
  console.log('PASS: bundle React + roteador real + SQLite via stdio; fontes, fila, busca, ficha, favoritos, projetos, ranking, histórico, worker, Telegram, NEXUS, diagnóstico e relatório.')
} finally {
  dom?.window.close()
  if (bridge?.pid && bridge.exitCode === null && bridge.signalCode === null) { bridge.stdin.end(); await once(bridge, 'exit') }
  await rm(directory, { recursive: true, force: true })
}
