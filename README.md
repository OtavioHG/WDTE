# WDTE 2.0 — Why Doesn’t This Exist?

WDTE transforma relatos públicos de problemas em hipóteses de produto que podem ser investigadas. Ele reúne documentos de fontes autorizadas, extrai sinais em português e inglês, agrupa relatos semelhantes e gera oportunidades com pontuação explicável, nível de confiança e links de evidência.

## Executar no Linux

Requisitos para compilar: Python 3.11 ou superior, Node.js 22.12 ou superior e npm. A distribuição portátil inclui o dashboard compilado e precisa apenas de Python. O modo padrão usa SQLite, um classificador por regras e dois workers de coleta. Funciona sem GPU, Docker ou API paga.

```bash
scripts/install.sh
scripts/wdte import examples/hackernews-public.json --source hackernews
scripts/wdte analyze --all
scripts/wdte dashboard
```

Abra `http://127.0.0.1:8765`. O exemplo inclui dois trechos públicos do Hacker News com URL e data e aparece como `IMPORT`. Com rede disponível, use `scripts/wdte collect --source hackernews` para fazer uma coleta direta e rode a análise novamente. Para usar dados de demonstração, execute `scripts/wdte demo`. O dashboard indica esses registros com `MOCK`.

## Funcionalidades

- Conectores por API e RSS/Atom, histórico, rate limiting, checkpoints e deduplicação. Importação por CSV ou JSON.
- Sinais bilíngues de busca, lacuna, reclamação e disposição de pagar. Agrupamento lexical com sinônimos, tendências e análise opcional via endpoint de chat compatível.
- Ranking com nove critérios, confiança separada, revisões com fontes, perfil de competências e estimativa de execução.
- Fichas com evidências, alternativas registradas, hipóteses de solução e monetização, plano de MVP e exportação Markdown.
- Dashboard React/TypeScript com 15 páginas, CLI, agendamento, relatórios, integração Telegram e backup verificável.

`LIVE` identifica documentos obtidos diretamente pelo coletor. `IMPORT` identifica documentos ingeridos por arquivo. `MOCK` identifica dados de demonstração. O score prioriza investigação, e a confiança representa a cobertura dos sinais observados. Preços, crescimento, competição e receita exigem evidência.

## Documentação

- [Operação e comandos](QUICKSTART.md)
- [Arquitetura e score](ARCHITECTURE.md)
- [API local](API.md)
- [Conectores e proveniência](CONNECTORS.md)
- [Segurança e privacidade](SECURITY.md)
- [Testes](TEST_REPORT.md)
- [Benchmark](BENCHMARK.md)
- [Validação final](FINAL_VALIDATION.md)
- [Portfólio](PORTFOLIO.md)
- [Próximas etapas e publicação](ROADMAP.md)
