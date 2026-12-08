# Relatório de testes

Execução local em 8 de dezembro de 2026.

| Verificação | Resultado | Evidência |
|---|---|---|
| Unidade e integração Python | PASS — 21 testes | Migrações, classificação bilíngue, deduplicação, agrupamento, score, revisão, concorrência, proveniência e controles de entrada |
| Conectores com fixtures | PASS | Hacker News, GitHub Issues/Discussions, Reddit, Product Hunt, Stack Overflow e RSS. Sem tráfego de rede nos testes |
| API HTTP | PASS em processo | Bytes da requisição passam pelo handler real. Verificação de Host, Origin, tipos de conteúdo, paginação e mutações |
| Bundle React e TypeScript | PASS | Compilação a partir de npm ci offline e lockfile |
| Integração do dashboard | PASS em DOM de teste | Busca, ficha, favorito, projeto e relatório com bundle real e API/SQLite por transporte em processo |
| Playwright em navegador | BLOCKED | O ambiente negou a abertura da porta em loopback. Chromium também indisponível no conector de navegador |
| Coleta direta | BLOCKED | Hacker News registrou falha de DNS, 0 lidos e 0 inseridos |
| Pipeline com amostra pública | PASS | 2 documentos IMPORT, 2 problemas e 2 oportunidades. Sem dados MOCK nessa execução |
| Telegram | PASS com fixture, NOT_TESTED ao vivo | Comandos, filtro de origem e deduplicação testados. Validação externa exige token e chat |
| Provedor de IA opcional | PASS com fixture, NOT_TESTED ao vivo | Trecho inventado recusado e erro de transporte mantém fila |
| Backup SQLite | PASS | Cópia verificada e restauração em banco independente, com comparação do ranking |

## Reproduzir

```bash
python -W error::ResourceWarning -m unittest discover -s tests -v
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

O teste alternativo de DOM usa jsdom 26, disponível separadamente, e roda via `WDTE_JSDOM_PATH=/caminho/para/jsdom node frontend/dom-check.mjs`. Ele executa o bundle de produção e usa uma ponte de teste por stdin para a API real. Ele não mede renderização visual.

Logs: [Python](docs/evidence/python-tests.log), [instalação](docs/evidence/install.log), [dashboard DOM](docs/evidence/dashboard-dom.log), [Playwright](docs/evidence/playwright.log), [coleta](docs/evidence/hackernews-attempt.json).
