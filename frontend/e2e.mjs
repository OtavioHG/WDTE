import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { resolve, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const cwd = fileURLToPath(new URL('..', import.meta.url))
const temporary = await mkdtemp(join(tmpdir(), 'wdte-e2e-'))
const images = resolve(cwd, process.env.WDTE_SCREENSHOTS || 'test-results/screenshots')
const env = { ...process.env, WDTE_DB: join(temporary, 'e2e.sqlite'), WDTE_AI_URL: '', WDTE_AI_MODEL: '' }
const python = process.env.WDTE_TEST_PYTHON || 'python3'
let backend, browser
try {
  for (const argv of [['demo'], ['import', 'examples/hackernews-public.json', '--source', 'hackernews'], ['analyze', '--all']]) {
    const result = spawnSync(python, ['-m', 'wdte', ...argv], { cwd, env, encoding: 'utf8' })
    assert.equal(result.status, 0, result.stderr || result.error?.message)
  }
  backend = spawn(python, ['-m', 'wdte', 'dashboard', '--port', '0'], { cwd, env })
  const base = await new Promise((yes, no) => {
    let output = ''
    const timer = setTimeout(() => no(new Error('Dashboard não iniciou em 10 s.')), 10000)
    backend.stdout.on('data', chunk => {
      const match = chunk.toString().match(/http:\/\/127\.0\.0\.1:\d+/)
      if (match) { clearTimeout(timer); yes(match[0]) }
    })
    backend.stderr.on('data', chunk => { output += chunk })
    backend.on('exit', code => { clearTimeout(timer); no(new Error(`Dashboard encerrou (${code}): ${output}`)) })
    backend.on('error', error => { clearTimeout(timer); no(error) })
  })
  browser = await chromium.launch({ headless: true, executablePath: process.env.WDTE_CHROMIUM_EXECUTABLE || undefined })
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, acceptDownloads: true })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(base)
  await page.getByText('API conectada', { exact: true }).waitFor()
  await page.getByRole('heading', { name: 'Visão geral', exact: true }).waitFor()
  await page.getByRole('heading', { name: 'Oportunidades em destaque', exact: true }).waitFor()
  await page.getByText('Importado', { exact: true }).first().waitFor()
  await mkdir(images, { recursive: true })
  await page.screenshot({ path: join(images, 'visao-geral.png'), fullPage: true })
  await page.getByRole('button', { name: /Busca global/ }).click()
  await page.getByRole('textbox', { name: 'Consulta global' }).fill('Hacker News alternative')
  await page.getByRole('button', { name: /Hacker News alternative/ }).first().click()
  await page.getByRole('heading', { name: /Hacker News alternative/ }).waitFor()
  await page.getByRole('button', { name: 'Favoritar', exact: true }).click()
  await page.getByRole('button', { name: 'Remover dos favoritos' }).waitFor()
  await page.getByRole('button', { name: 'Selecionar projeto' }).click()
  await page.getByRole('button', { name: 'Remover do projeto' }).waitFor()
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Exportar plano' }).click()
  assert.equal((await download).suggestedFilename(), 'wdte-plano.md')
  await page.screenshot({ path: join(images, 'ficha-oportunidade.png'), fullPage: true })
  await page.getByRole('button', { name: 'Fechar ficha' }).click()
  await page.getByRole('link', { name: 'Favoritos', exact: true }).click()
  await page.getByRole('button', { name: /Hacker News alternative/ }).first().waitFor()
  await page.getByRole('link', { name: 'Relatórios', exact: true }).click()
  await page.getByRole('button', { name: 'Gerar relatório' }).click()
  await page.getByRole('button', { name: 'Exportar Markdown' }).waitFor()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('button', { name: 'Abrir menu' }).click()
  await page.getByRole('link', { name: 'Radar de oportunidades', exact: true }).click()
  await page.getByRole('heading', { name: 'Radar de oportunidades', exact: true }).waitFor()
  await page.getByRole('button', { name: 'Abrir ficha' }).first().waitFor()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390)
  await page.screenshot({ path: join(images, 'radar-mobile.png'), fullPage: true })
  assert.deepEqual(errors, [])
  console.log('PASS: navegação, busca, ficha, favoritos, projetos, relatórios, download e layout móvel.')
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
} finally {
  await browser?.close()
  if (backend?.pid && backend.exitCode === null && backend.signalCode === null) {
    backend.kill()
    await new Promise(resolveExit => backend.once('exit', resolveExit))
  }
  await rm(temporary, { recursive: true, force: true })
}
