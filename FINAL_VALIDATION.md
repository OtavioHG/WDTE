# Validação final — WDTE 2.0

**Resultado geral: BLOCKED para os critérios integrais.** O core foi implementado e exercitado. Falta comprovar uma coleta direta autorizada e executar o fluxo de navegador com sockets e Chromium. A amostra pública foi validada como importação e mantém origem `IMPORT`.

| Critério | Estado | Evidência |
|---|---|---|
| Instalação reproduzível | PASS | Lockfile, npm ci em cache, build TypeScript/Vite e criação de ambiente Python |
| Banco operacional e migrações | PASS | SQLite WAL, versão 3 e recuperação a partir da versão 1 |
| Coleta real direta autorizada | BLOCKED | API Hacker News configurada, execução degradada por DNS, saída 3, 0 documentos |
| Ingestão de evidências públicas | PASS | 2 trechos do Hacker News com URLs originais, 0 rejeitados |
| Identificação, agrupamento, score e confiança | PASS | Análise da amostra produziu 2 problemas e 2 oportunidades. Regressões com corpus simulado |
| Dashboard conectado ao backend | PASS em DOM de teste | Bundle executado, API e SQLite reais mediados pelo transporte de teste |
| Dashboard em navegador e capturas reais | BLOCKED | Permissão de socket negada e Chromium ausente. Teste com geração de capturas incluído |
| CLI | PASS | Inicialização, diagnóstico, importação, análise, ranking, exportação e backup exercitados |
| Telegram e IA opcional | NOT_TESTED ao vivo | Contratos exercitados com fixtures. Credenciais e rede indisponíveis |
| Documentação solicitada | PASS | Guias, contratos, diagramas, relatório, benchmark e roadmap |
| Backup restaurável, portátil e Git bundle | PASS | SQLite restaurado, pacote pré-compilado instalado em diretório temporário e histórico validado |

## Evidências

- [Importação](docs/evidence/import.json), [análise](docs/evidence/analysis.json), [ranking](docs/evidence/ranking-import.json) e [plano exportado](docs/evidence/plano-amostra.md).
- [Teste do dashboard](docs/evidence/dashboard-dom.log), [Playwright](docs/evidence/playwright.log) e [registro da tentativa Hacker News](docs/evidence/hackernews-attempt.json).
- [Relatório de testes](TEST_REPORT.md) e [benchmark](BENCHMARK.md).
- [Amostra pública original · Digital Life Concierge](https://news.ycombinator.com/item?id=43772295) · [Amostra pública original · Backup no Linux](https://news.ycombinator.com/item?id=28758415)

## Avaliação técnica

| Dimensão | Pontos | Fundamentação |
|---|---:|---|
| Núcleo e rastreabilidade | 22/25 | Pipeline completo, migrações, deduplicação e API local. Implantação de operador único |
| Inteligência e personalização | 15/20 | Score explicável e evidências. Cobertura semântica limitada e análise competitiva com pesquisa manual |
| Coletores | 13/20 | Estratégias implementadas e testadas com fixtures. Coleta ao vivo ainda bloqueada e parte das fontes usa feed ou importação |
| Experiência e integrações | 12/20 | Dashboard e CLI operacionais em teste. Browser, capturas e Telegram real pendentes |
| Qualidade e distribuição | 12/15 | Suíte, benchmark, logs, documentação, recuperação e backups. Verificação em uma distribuição Linux |
| **Total** | **74/100** | Avaliação da implementação e da evidência disponível |

Caminho do projeto: `<local>/GENERAL_DIVINO/WDTE/wdte-2.0`. Artefatos em `backups/`: pacote portátil, backup SQLite, Git bundle e manifesto SHA-256. O plano de publicação está no [roadmap](ROADMAP.md).
