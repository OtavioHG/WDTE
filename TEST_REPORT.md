# Relatório de testes — WDTE 3.0

Execução local em 10 de dezembro de 2026. Linux 7.3.6-arch1-1, Python 3.14.10
(venv do projeto), Node 26.13.1, Chromium 1255.

## Suíte automatizada

```
python -m unittest discover -s tests -v
Ran 58 tests in 2.816s
OK
```

Log completo: `docs/evidence/python-tests-3.0.log`.

| Verificação | Resultado | Evidência |
|---|---|---|
| Migração v1 → v5 e idempotência | PASS | schema, `task_queue`, `ai_cache`, `ai_usage`, `ai_state` |
| Migração reescreve critérios legados | PASS | `lacuna`/`crescimento` → `mercado` preservando linhas |
| Tetos do Score 2.0 somam 100 e são alcançáveis | PASS | teste por critério |
| Entrada desconhecida vale 0 e marca provisório | PASS | `scoring.compute` |
| Revisão com URL recalcula e valida | PASS | `potential`/`provisional`/`validated_at` |
| Revisão sem URL é rejeitada | PASS | `service.assess` |
| Detector separa demanda de anúncio | PASS | camada 1 |
| Léxico cobre inglês e português | PASS | 9 frases, 2 idiomas |
| Trecho de evidência é literal e limitado | PASS | 18–420 caracteres |
| Pagamento nunca é inferido | PASS | sinal sem declaração → `payment=False` |
| Deduplicação e isolamento de origem | PASS | digest + id externo |
| Agrupamento de necessidades semelhantes | PASS | 2 documentos → 1 cluster |
| Necessidades distintas não se fundem | PASS | 2 clusters |
| Sanitização de HTML e validação de entrada | PASS | `<script>` removido |
| Análise idempotente sob concorrência | PASS | 3 threads, 1 scan |
| Hacker News incremental | PASS | checkpoint por ID |
| GitHub busca por label/frase/reações | PASS | `/search/issues`, PR ignorado |
| Trustpilot exige chave e unidade | PASS | `NetworkError` explícito |
| Stack Overflow registra backoff | PASS | campo no checkpoint |
| RSS com ETag e rejeição de DTD | PASS | 304 e `BLOCKED` |
| Resolução pública de feed e limite de gzip | PASS | 5 faixas de IP privado |
| Cliente de IA desativado sem configuração | PASS | `ProviderUnavailable` |
| Cache e contabilidade de tokens | PASS | 2ª chamada não vai à rede |
| Retry de schema único e falha explícita | PASS | `SchemaError` |
| Circuit breaker abre após 3 falhas | PASS | estado em `ai_state` |
| Camada 2 rejeita trecho não literal | PASS | comparação por substring |
| Falha do gateway preserva a fila | PASS | `pending` inalterado |
| Perfil, favorito, projeto, concorrente, relatório | PASS | exportação Markdown |
| Cabeçalhos HTTP e mutações | PASS | CSP, 403/415/400 |
| Autenticação por token | PASS | 401 sem token, 200 com |
| Coleta via API enfileira em vez de bloquear | PASS | `task_queue` PENDING |
| Falha de tarefa não mata a fila | PASS | registro `FAILED` |
| Backup, restauração e CLI | PASS | `journal_mode=delete` |
| Telegram filtra origem e deduplica | PASS | `notify_once` único |
| Telegram respeita teto diário | PASS | `THROTTLED` |
| Ciclo do worker | PASS | drena fila e analisa |
| Demo e amostra arquivada | PASS | MOCK e IMPORT isolados |
| Faixas de prioridade | PASS | 10 limites |
| Corpus: tamanho, equilíbrio, diversidade | PASS | 428 documentos, 5 grupos |
| Corpus: métricas no split de avaliação | PASS | P 0,50 / R 0,50 / F1 0,50 |
| Corpus: anúncios não são sinalizados | PASS | 0 falsos positivos em 14 |
| Corpus: feature requests são encontrados | PASS | recall 0,69 |
| Corpus: supera o motor 2.0 | PASS | F1 0,50 vs 0,43 |
| Corpus: latência p95 < 60 ms | PASS | 13,6 ms |
| NLP: normalização, stemming, bigramas, idioma | PASS | 6 testes |
| NLP: Naive Bayes separa demanda de anúncio | PASS | probabilidade ordenada |
| Modelo: escrita atômica e histórico | PASS | sha256 + versão arquivada |
| Modelo: ponto de operação congelado | PASS | alteração recusada sem override |
| Modelo: override explícito é registrado | PASS | `drifted=true` no histórico |
| Modelo: segundo escritor bloqueado pelo lock | PASS | `RuntimeError` |
| Modelo: nenhum arquivo temporário residual | PASS | diretório limpo |
| Modelo: rollback por digest | PASS | restaura versão anterior |
| Conjunto independente (holdout) | PASS | P 0,723 IC[0,582–0,831] · R 0,337 IC[0,252–0,433] |

## Frontend

```
cd frontend && npx tsc --noEmit      -> 0 erros
npm run build                        -> built in 2.60s
node e2e.mjs                         -> PASS (navegação, busca, ficha, favoritos,
                                        projetos, relatórios, download, mobile)
```

Validação adicional em Chromium real contra o servidor ao vivo com 173 documentos
coletados: badge "API conectada", 55 oportunidades no radar, ficha exibindo
"Score provisório. Potencial de 57/100…", página *Inteligência e IA* com três
painéis (gateway, consumo de tokens, fila), página de inteligência competitiva.

## Conjunto independente

`wdte eval --split holdout` sobre 269 documentos coletados depois do congelamento
do modelo, nunca usados para treino nem calibração:

```
geral      P 0,723  IC95 [0,582; 0,831]   R 0,337  IC95 [0,252; 0,433]
github     P 1,000  R 0,675   (40, todos positivos por construção)
hackernews P 0,350  R 0,115   (224)
so_pt      P —      R 0,000   (5)
```

O recall caiu de 0,50 (calibração) para 0,34 (independente) enquanto a precisão
subiu de 0,50 para 0,72. A 3.0 é uma melhora de precisão; o ganho de recall não
generalizou. Análise completa em `INTELLIGENCE.md` §5.

## Coleta real

| Fonte | Resultado | Observação |
|---|---|---|
| Hacker News | PASS — 16 docs | incremental por checkpoint |
| Stack Overflow | PASS — 7 docs | sem chave de API |
| RSS (blog Python) | PASS — 50 docs | 304 na segunda execução |
| GitHub Issues | PASS — 100 docs | `"i wish there was" label:enhancement`, 55 oportunidades |

Total da rodada: 173 documentos, 55 problemas, 55 oportunidades, 2 lotes de análise.

## O que NÃO foi testado ao vivo

| Item | Estado | Motivo |
|---|---|---|
| Reddit | BLOCKED | sem `REDDIT_ACCESS_TOKEN` |
| Product Hunt | BLOCKED | sem token e sem autorização de termos |
| GitHub Discussions | BLOCKED | sem token |
| Trustpilot | BLOCKED | sem `TRUSTPILOT_API_KEY` |
| Telegram | BLOCKED | sem token e chat |
| Gateway de IA real | BLOCKED | nenhum gateway ativo; sem autorização para custo |

Nesses casos o contrato está coberto por fixture e o comportamento de falha por
teste. Nada foi declarado operacional sem coleta real.

## Reproduzir

```bash
python -m unittest discover -s tests -v
cd frontend && npx tsc --noEmit && npm run build && node e2e.mjs
scripts/wdte eval --split eval
PYTHONPATH=. python scripts/benchmark.py --documents 1000
```

## Radar Supremo · execução atual

| Resultado | Evidência |
|---|---|
| PASS | 58 testes Python no baseline, 61 testes finais cobrindo unitários, integração local, fixtures, mocks e regressões |
| PASS | Build TypeScript/Vite e validação do handler HTTP em memória |
| PASS | Instalação isolada com bundle pré-compilado, CLI, restauração, migração e verificação de integridade em SQLite isolado |
| PASS | Worker em processo separado, heartbeat, exclusão, encerramento, retomada de fila e deduplicação |
| PASS | 3 consultas externas GitHub via aplicativo, 31 documentos reais importados, reimportação com 31 duplicatas, relatório e 9 fichas disponíveis no roteador da API |
| BLOCKED | 4 adaptadores elegíveis falharam em DNS; Telegram real sem credenciais; NEXUS sem configuração |
| BLOCKED | Socket do servidor proibido. Playwright local: Chromium presente falhou no ambiente com EPERM de socket. Playwright integrado: Chrome ausente |
| SKIPPED | Cancelamento durante coleta e recuperação sob carga, integração real com fontes restritas |
| WARNING | A amostra segue enviesada para bugs técnicos. As hipóteses não validam demanda de mercado |

[Log Python](docs/evidence/radar-supremo/tests.log) · [Build](docs/evidence/radar-supremo/frontend-build.log) · [Integração isolada](docs/evidence/radar-supremo/runtime.json). Os testes acima não usam o banco de produção para escrita.

A [verificação alternativa do DOM](docs/evidence/radar-supremo/dom.log) passou com o bundle final. Ela executa React em JSDOM e usa o roteador Python e um arquivo SQLite reais via stdio. Layout em viewport, acessibilidade por navegador, screenshot e latência HTTP continuam sem comprovação. A revisão suplementar no Hacker News importou dois trechos atuais, ambos sem sinal aceito pelo detector.

[Instalação pré-compilada isolada](docs/evidence/radar-supremo/install.log) · [Liveness do worker](docs/evidence/radar-supremo/worker-liveness.json)
