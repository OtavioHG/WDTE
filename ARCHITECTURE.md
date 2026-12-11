# Arquitetura — WDTE 3.0

Aplicação local de operador único. API e arquivos estáticos do dashboard
compartilham a origem no loopback. CLI, API, fila e worker usam os mesmos módulos
de domínio e persistência.

```mermaid
flowchart LR
  Public["APIs e feeds autorizados"] --> Collector["Conectores HTTPS"]
  Files["CSV ou JSON"] --> Normalize["Normalização e deduplicação"]
  Collector --> Normalize
  Normalize --> DB[("SQLite • WAL • schema v6")]
  DB --> Queue["Fila de tarefas"]
  Queue --> Detect["Detector híbrido"]
  Detect -. "opcional" .-> Gateway["Gateway OpenAI-compatible"]
  Detect --> DB
  DB --> Score["Opportunity Score 2.0"]
  Score --> DB
  DB --> Domain["Serviços de oportunidades"]
  Domain --> API["API no loopback"]
  API --> UI["Dashboard React"]
  Domain --> CLI["CLI"]
  Queue --> Worker["Worker"]
  Worker --> Telegram["Telegram idempotente"]
```

## Módulos

| Módulo | Responsabilidade |
|---|---|
| `db.py` | Conexão, migrações versionadas, auditoria, PRAGMAs |
| `network.py` | HTTPS limitado, pinning de IP, retry/backoff, limite de resposta |
| `nlp.py` | Normalização, stemming, bigramas, vetorização, Naive Bayes |
| `lexicon.py` | Léxico de demanda EN/PT por categoria |
| `classifier.py` | Detector híbrido documento + sentença, limiares calibrados |
| `scoring.py` | Opportunity Score 2.0 e confiança |
| `ai.py` | Cliente OpenAI-compatible: cache, breaker, tokens, schema |
| `collect.py` | Conectores, normalização, dedup, importação |
| `intelligence.py` | Orquestração: detectar → agrupar → pontuar → explicar |
| `competitive.py` | Dossiê de concorrência com procedência |
| `service.py` | Consultas, revisões, perfil, relatórios, exportação |
| `jobs.py` | Fila persistente de coleta e análise |
| `auth.py` | Token de operador para bind não-loopback |
| `api.py` | HTTP local, roteamento, validação, CSP |
| `telegram.py` | Bot, comandos, entrega idempotente |
| `worker.py` | Ciclo agendado: fila → coleta → análise → notificação |
| `evaluate.py` | Métricas no corpus rotulado |

## Persistência

SQLite em WAL, migrações por `PRAGMA user_version` (atual: 5), chaves estrangeiras,
índices e restrições de unicidade duplas (`source_id+origin+external_id` e
`origin+digest`). O executor de migração remove comentários antes de dividir por
`;` — um `;` dentro de um comentário já truncou uma migração em produção de teste.

```mermaid
erDiagram
  SOURCES ||--o{ COLLECTION_RUNS : executa
  COLLECTION_RUNS ||--o{ RAW_DOCUMENTS : ingere
  RAW_DOCUMENTS ||--o| PROBLEMS : origina
  PROBLEM_CLUSTERS ||--o{ PROBLEMS : agrupa
  PROBLEM_CLUSTERS ||--o| OPPORTUNITIES : fundamenta
  OPPORTUNITIES ||--o{ EVIDENCE : referencia
  OPPORTUNITIES ||--o{ COMPETITORS : relaciona
  OPPORTUNITIES ||--o{ ASSESSMENTS : revisa
  OPPORTUNITIES ||--o| TRENDS : acompanha
  TASK_QUEUE }o--|| RAW_DOCUMENTS : alimenta
  AI_USAGE }o--|| AI_CACHE : acompanha
```

## Opportunity Score 2.0

| Critério | Peso | Entrada | Como chega ao teto |
|---|---:|---|---|
| Intensidade do problema | 15 | marcadores de dor | intensidade média 3/3 |
| Frequência da demanda | 15 | documentos deduplicados | ~12 relatos independentes |
| Disposição a pagar | 15 | declaração explícita | todos os relatos declaram |
| Lacuna competitiva | 15 | revisão com URL | revisão humana pontua 15 |
| Viabilidade técnica | 10 | estimativa de esforço | ≤16 h, ou revisão |
| Compatibilidade com habilidades | 10 | perfil do operador | 3 competências + interesse + executável |
| Potencial de mercado | 10 | revisão com URL | revisão humana pontua 10 |
| Qualidade das evidências | 5 | URL, fontes, volume, data | todos os cinco atributos |
| Recorrência comercial | 5 | variação entre janelas | 5 relatos novos acima do período anterior |

Soma dos tetos = 100, verificado por teste. Faixas: 90–100 excepcional, 75–89 alta
prioridade, 60–74 promissora, 40–59 investigar, 0–39 baixa prioridade.

Duas garantias semânticas:

1. **Ausência de informação vale zero.** Lacuna competitiva e mercado começam em 0
   até existir revisão humana com fonte.
2. **Provisório é visível.** `potential` mostra quanto o score pode subir se a
   pesquisa for feita; `provisional=1` até os dois critérios de pesquisa estarem
   preenchidos com URL.

Confiança é calculada separadamente (teto 80 para coleta direta, 60 para importação,
0 para simulação) e não se confunde com potencial comercial.

## Detecção

Detalhada em `INTELLIGENCE.md`. Em resumo: léxico + modelo estatístico, avaliados em
nível de documento e de sentença, com regra de evidência máxima e limiares
calibrados no split de desenvolvimento. Cada decisão cita o trecho literal que a
fundamentou.

## Decisões de implementação

Python usa apenas biblioteca padrão (`sqlite3`, `http.client`, `http.server`,
`argparse`, `unittest`). Frontend usa React, TypeScript, Vite, componentes Radix e
CSS do projeto. A combinação compila sem dependências Python e roda no hardware
alvo (Ryzen 3 2200G) sem servidor de modelo.

## Operação auditada em dezembro de 2026

O schema v6 acrescenta heartbeat, contadores de coleta e proveniência de modelo em análises assistidas. Um worker ativo usa lock próprio e pode operar ao lado do dashboard no SQLite em WAL. O status do último ciclo, a atividade observada pelo heartbeat e a saúde das fontes são sinais separados. A fila é persistente e as tarefas pendentes podem ser canceladas.

O score preserva critérios e revisões na escala base e repondera as contribuições durante a gravação do ranking. O detector local opera sem rede. O NEXUS entra apenas como segunda camada para documentos sem sinal local quando o modelo gratuito local está autorizado. O estágio comercial exige verificação humana das alternativas e das evidências de mercado. Consulte [Score](OPPORTUNITY_SCORE.md) e [NEXUS](NEXUS_INTEGRATION.md).

## Release boundaries

The development checkout contains source and regression fixtures. The public portable build ships the backend, migrations, model and compiled dashboard. Runtime state, including SQLite, operator credentials, notifications and job history, is created locally.
