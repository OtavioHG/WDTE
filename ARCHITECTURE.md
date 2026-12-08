# Arquitetura

O WDTE roda como aplicação local de operador único. A API e os arquivos de produção do dashboard compartilham uma origem no loopback. CLI, API e worker usam os mesmos módulos de domínio e persistência.

```mermaid
flowchart LR
  Public["APIs e feeds autorizados"] --> Collector["Conectores HTTPS"]
  Files["CSV ou JSON"] --> Normalize["Normalização e deduplicação"]
  Collector --> Normalize
  Normalize --> DB[("SQLite • WAL")]
  DB --> Analyze["Classificador e agrupamento"]
  Analyze -. "Opcional" .-> Model["Endpoint de chat"]
  Analyze --> DB
  DB --> Domain["Serviços de oportunidades"]
  Domain --> API["API no loopback"]
  API --> UI["Dashboard React"]
  Domain --> CLI["CLI"]
  Domain --> Worker["Worker"]
  Worker --> Collector
  Worker --> Telegram["Telegram opcional"]
```

## Persistência

O SQLite usa migrações SQL versionadas por `PRAGMA user_version`, chaves estrangeiras, índices e WAL. A rastreabilidade passa pela evidência, pelo problema, pelo documento, pela execução da coleta e pela fonte.

```mermaid
erDiagram
  SOURCES ||--o{ COLLECTION_RUNS : executa
  COLLECTION_RUNS ||--o{ RAW_DOCUMENTS : ingere
  RAW_DOCUMENTS ||--o| PROBLEMS : origina
  PROBLEM_CLUSTERS ||--o{ PROBLEMS : agrupa
  PROBLEM_CLUSTERS ||--o| OPPORTUNITIES : fundamenta
  OPPORTUNITIES ||--o{ EVIDENCE : referencia
  RAW_DOCUMENTS ||--o{ EVIDENCE : comprova
  OPPORTUNITIES ||--o{ COMPETITORS : relaciona
  OPPORTUNITIES ||--o{ ASSESSMENTS : revisa
  OPPORTUNITIES ||--o| TRENDS : acompanha
  OPPORTUNITIES ||--o| FAVORITES : guarda
```

`user_profiles` e `skills` guardam preferências e competências. `jobs` contém agenda e cursores operacionais. `reports`, `notifications`, `analysis_state` e `audit_logs` registram relatórios, envios, estágio do pipeline e eventos.

## Inteligência e score

O motor preserva um trecho literal normalizado. A comparação lexical usa palavras informativas, sinônimos de domínio e candidatos selecionados por índice invertido. O agrupamento é incremental e mantém cada origem isolada. O resultado depende da ordem de ingestão e da cobertura da taxonomia.

| Critério | Peso | Entrada principal |
|---|---:|---|
| Frequência | 15 | Documentos únicos em escala logarítmica |
| Intensidade | 15 | Marcadores de reclamação e recorrência |
| Disposição de pagar | 15 | Proporção de relatos com expressão explícita |
| Demanda não atendida | 15 | Busca e lacuna textual ou revisão com URL |
| Espaço competitivo | 10 | Revisão com URL. Pontuação inicial zero por incerteza |
| Viabilidade técnica | 10 | Heurística de esforço ou revisão com URL |
| Perfil | 10 | Competências e disponibilidade |
| Crescimento | 5 | Revisão com URL. Pontuação inicial zero por incerteza |
| Tendência | 5 | Variação entre janelas de 30 dias ou revisão com URL |

Faixas inclusivas: 90–100 excepcional, 75–89 alta prioridade, 60–74 promissora, 40–59 investigar e 0–39 baixa prioridade. Confiança considera volume, diversidade das fontes e sinais de pagamento. Aplica tetos heurísticos de 80% para coleta direta, 60% para importação e 0% para simulação. Frequência mede o corpus, com cobertura limitada para estimar mercado.

O perfil calcula interesse e execução separadamente. Estima semanas com base nas horas disponíveis e considera dificuldade, experiência e competências. Registra orçamento e informa que custos operacionais dependem de pesquisa. A estimativa de esforço cobre apenas o MVP local.

## IA intercambiável

`Analyzer.detect(title, body)` é o contrato Python. O padrão usa regras. Para um endpoint compatível com chat completions, configure `WDTE_AI_URL` e `WDTE_AI_MODEL`. Um exemplo local é `http://127.0.0.1:11434/v1/chat/completions`. Para HTTPS remoto, configure `WDTE_AI_REMOTE_ALLOWED=1` e, quando requerido, `AI_API_KEY`.

O modelo complementa documentos sem correspondência nas regras. A resposta deve devolver um trecho presente no texto e uma classificação permitida. O modelo não atribui intenção de compra. Uma falha de transporte mantém documentos pendentes.

## Decisões de implementação

Python usa `sqlite3`, `http.client`, `http.server`, `argparse` e `unittest`. O frontend usa React, TypeScript, Vite, componentes Radix e CSS do projeto. A combinação pôde ser construída com o cache local e mantém a execução Python sem instalar pacotes. PostgreSQL, FastAPI, SQLAlchemy e Alembic permanecem no roadmap.
