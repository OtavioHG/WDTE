# WDTE 3.0 — Why Doesn’t This Exist?

Radar de oportunidades comerciais: coleta relatos públicos de problemas, decide
quais expressam demanda real, agrupa necessidades semelhantes, pontua o potencial
comercial com evidências rastreáveis e entrega um plano de MVP.

## O que mudou na 3.0

- **Motor híbrido de detecção** — léxico de demanda (9 categorias, EN/PT) + modelo
  estatístico calibrado, avaliado nos níveis documento e sentença. Recall medido
  subiu de 33% para 50% no corpus de avaliação. Ver `INTELLIGENCE.md`.
- **Opportunity Score 2.0** — 9 critérios cujos tetos somam exatamente 100 pontos.
  Distingue **score provisório** de **score validado com fonte**. O teto automático
  agora é 100, não 78.
- **Camada de IA opcional** via gateway compatível com OpenAI (NEXUS AI,
  `NEXUS_BASE_URL`/`NEXUS_API_KEY`/`NEXUS_MODEL`): cache, circuit breaker,
  contabilidade de tokens, schema validado, trecho obrigatoriamente literal.
- **Coletores direcionados** — GitHub passou a buscar por frase, label e reações em
  vez de baixar issues recentes às cegas. Conector Trustpilot adicionado.
- **Fila de tarefas persistente** — coleta e análise saíram do ciclo HTTP.
- **Autenticação de operador** por token quando o bind deixa o loopback.
- **Telegram idempotente** com recibo de `message_id`, teto diário e limiar
  recalibrado (45 em vez de 75, que era inalcançável).
- **Inteligência competitiva** com procedência obrigatória: preço e funcionalidade
  só existem se foram observados em uma URL, com data.

## Executar no Linux

Requisitos para compilar: Python 3.11+, Node.js 22.12+ e npm. A distribuição
portátil inclui o dashboard compilado e precisa apenas de Python.

```bash
scripts/install.sh              # ou scripts/install.sh --prebuilt
scripts/wdte demo               # dados explícitos de demonstração (MOCK)
scripts/wdte dashboard          # http://127.0.0.1:8899
```

Coleta real, sem credencial alguma:

```bash
scripts/wdte collect --source hackernews
scripts/wdte analyze --all
scripts/wdte rank --limit 20
```

Com o gateway NEXUS AI (compatível com OpenAI, `http://127.0.0.1:8787/v1`):

```bash
export NEXUS_BASE_URL=http://127.0.0.1:8787/v1
export NEXUS_MODEL=nexus-free    # ou nexus-auto / nexus-fast / nexus-local
export NEXUS_API_KEY=<chave do projeto>   # se o gateway exigir
scripts/wdte ai-doctor           # valida /v1/models antes de gastar tokens
scripts/wdte analyze --all       # camada 2 cobre o que a camada 1 não pegou
scripts/wdte eval --split eval   # métricas no corpus de calibração
scripts/wdte eval --split holdout # conjunto independente, de uso único
```

As variáveis `WDTE_AI_BASE_URL`/`WDTE_AI_MODEL`/`AI_API_KEY` continuam aceitas como
alternativa. O WDTE funciona igual sem gateway — a camada 2 é estritamente aditiva.

## Como ler os números

- `score` — pontos obtidos com evidência observada. Entrada desconhecida vale 0.
- `potential` — score + o que uma revisão humana ainda pode somar (lacuna
  competitiva e mercado). É o que mostra o que falta pesquisar.
- `confidence` — 0–80, mede cobertura de evidência. Separado do potencial
  comercial de propósito.
- `LIVE` / `IMPORT` / `MOCK` — procedência de cada documento, sempre visível.

## Documentação

- [Inteligência, corpus e métricas](INTELLIGENCE.md)
- [Arquitetura e score](ARCHITECTURE.md)
- [Conectores e procedência](CONNECTORS.md)
- [Operação e comandos](QUICKSTART.md)
- [API local](API.md)
- [Segurança e privacidade](SECURITY.md)
- [Testes](TEST_REPORT.md)
- [Benchmark](BENCHMARK.md)
- [Validação final 3.0](WDTE-3.0-FINAL-VALIDATION.md)
- [Próximas etapas](ROADMAP.md)

## Auditoria Radar Supremo · dezembro de 2026

O [relatório de validação](WDTE_FINAL_VALIDATION.md) reúne o estado operacional, as evidências do processamento real por importação, os bloqueios externos e as medições. Para iniciar os serviços e restaurar uma cópia, consulte o [guia de operação](QUICKSTART.md).

## Licença

O código do WDTE é distribuído sob a [licença MIT](LICENSE). Dependências e materiais de terceiros seguem os respectivos termos.
