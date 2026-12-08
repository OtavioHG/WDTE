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
  dom = new JSDOM(raw, { url: 'http://127.0.0.1:8765/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole: consoleOutput })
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
  await waitFor(() => find('tbody button', 'Digital Life Concierge'), 'oportunidade com evidência importada')
  await click('button', 'Busca global')
  const search = await waitFor(() => document.querySelector('input[aria-label="Consulta global"]'), 'busca global')
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(search, 'Concierge')
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  await click('.search-results button', 'Digital Life Concierge')
  await click('button', 'Favoritar')
  await waitFor(() => find('button', 'Remover dos favoritos'), 'favorito persistido')
  await click('button', 'Selecionar projeto')
  await waitFor(() => find('button', 'Remover do projeto'), 'projeto persistido')
  assert.match(find('.evidence a', 'Concierge').href, /43772295/)
  document.querySelector('button[aria-label="Fechar ficha"]').click()
  window.location.hash = '#favoritos'
  await waitFor(() => find('tbody button', 'Digital Life Concierge'), 'página de favoritos')
  window.location.hash = '#relatorios'
  await click('button', 'Gerar relatório')
  await waitFor(() => find('button', 'Exportar Markdown'), 'relatório salvo')
  assert.match(document.querySelector('pre.report').textContent, /IMPORT/)
  assert.deepEqual(errors, [])
  console.log('PASS: bundle React + roteador real + SQLite em memória de transporte; busca, ficha, favorito, projeto e relatório.')
} finally {
  dom?.window.close()
  if (bridge?.pid && bridge.exitCode === null && bridge.signalCode === null) { bridge.stdin.end(); await once(bridge, 'exit') }
  await rm(directory, { recursive: true, force: true })
}
