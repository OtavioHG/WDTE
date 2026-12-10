# WDTE 3.0 — Validação final

Data: 10 de dezembro de 2026 · Commit empacotado: `f0a775e`
Artefatos: `<local>/GENERAL_DIVINO/WDTE/wdte-3.0-dist/`

Este documento relata o que foi executado e medido. Nada aqui é projeção. Onde um
teste não pôde rodar, está marcado BLOCKED com o motivo.

---

## 1. Veredito em uma linha

A 3.0 é um salto de engenharia e um avanço parcial de produto: o motor ficou
**preciso e explicável** (P 0,72 em texto real nunca visto), o agrupamento foi
consertado e o sistema ganhou fila, autenticação e escrita segura do modelo. O
recall em dados independentes ficou em **0,34** e é o bloqueio que impede chamar o
WDTE de radar confiável. **Nota: 73/100** (era 68).

---

## 2. Funcionalidades implementadas nesta rodada

| # | Entrega | Estado |
|---|---|---|
| 1 | Detector híbrido (léxico EN/PT + Naive Bayes, documento e sentença) | PASS |
| 2 | Opportunity Score 2.0 com 9 critérios e tetos que somam 100 | PASS |
| 3 | Score provisório vs validado, com `potential` visível | PASS |
| 4 | Escrita atômica do modelo com lock, versão e histórico | PASS |
| 5 | Ponto de operação congelado (0,8 / 0,2 / 0,7 / 0,6) | PASS |
| 6 | Camada de IA opcional com cache, breaker, tokens e schema | PASS (contrato) |
| 7 | Configuração NEXUS (`NEXUS_BASE_URL`/`NEXUS_API_KEY`/`NEXUS_MODEL`) | PASS |
| 8 | `wdte ai-doctor` com detecção do alias `nexus-free` | PASS |
| 9 | GitHub com busca por frase, label e reações | PASS |
| 10 | Conector Trustpilot | PASS (contrato) / BLOCKED (chave) |
| 11 | Fila persistente de coleta e análise | PASS |
| 12 | Autenticação de operador fora do loopback | PASS |
| 13 | Telegram idempotente com recibo e teto diário | PASS (fixture) |
| 14 | Inteligência competitiva com procedência | PASS |
| 15 | Ponderação IDF no agrupamento | PASS |
| 16 | Benchmark com verdade-fundamental sintética | PASS |
| 17 | Conjunto de teste independente | PASS |
| 18 | Intervalos de confiança (Wilson) na avaliação | PASS |
| 19 | Dashboard: marcador provisório, painel de IA, fila | PASS |
| 20 | Pacote portátil 3.0 validado em diretório limpo | PASS |

---

## 3. Funcionalidades realmente operacionais

Só entram aqui as que foram exercitadas com execução real nesta rodada.

| Fluxo | Evidência |
|---|---|
| Inicialização e migração v1→v5 | teste + banco novo em diretório limpo |
| Importação CSV/JSON com dedup | 5 documentos do exemplo, 0 rejeitados |
| Análise, agrupamento e score | 5 documentos → 3 problemas → 3 oportunidades |
| Ranking e exportação | plano Markdown gerado |
| Backup verificado e restauração | `journal_mode=delete` + integrity_check |
| Coleta Hacker News | 16 documentos, incremental por checkpoint |
| Coleta Stack Overflow | 7 documentos, sem chave |
| Coleta RSS | 50 documentos, 304 na segunda execução |
| Coleta GitHub (busca direcionada) | 100 issues com `"i wish there was" label:enhancement` |
| Dashboard em Chromium real | badge conectado, 55 oportunidades, ficha, busca, favoritos, relatórios, mobile |
| CLI completa | init, doctor, import, analyze, rank, eval, backup, queue, ai-doctor, auth-token |
| Pacote portátil | Python 3.14.9 de sistema, sem dependências |

**Números da coleta real desta rodada:** 173 documentos, 55 problemas, 55
oportunidades, 2 lotes de análise.

---

## 4. Métricas de inteligência

### 4.1 Corpus de calibração (150 documentos, split de avaliação)

```
precision 0,500   recall 0,500   F1 0,500   p95 13,6 ms
```

### 4.2 Conjunto independente (269 documentos, nunca vistos)

```
geral      P 0,723  IC95 [0,582; 0,831]   R 0,337  IC95 [0,252; 0,433]   F1 0,460
github     P 1,000  R 0,675   (40, todos positivos por construção da consulta)
hackernews P 0,350  R 0,115   (224)
so_pt      P —      R 0,000   (5)
```

### 4.3 Comparação com a 2.0

| Motor | P | R | F1 | Conjunto |
|---|---:|---:|---:|---|
| 2.0 regex | 0,620 | 0,330 | 0,430 | eval |
| 3.0 híbrido | 0,500 | 0,500 | 0,500 | eval |
| 3.0 híbrido | **0,723** | **0,337** | 0,460 | holdout |

**Conclusão que os dados sustentam:** a 3.0 melhorou a **precisão** (0,62 → 0,72 em
dados não vistos). O ganho de recall medido na calibração (0,33 → 0,50) **não se
reproduziu** em dados independentes (0,34). Duas causas concorrem e não consigo
separá-las com os dados disponíveis: deriva de rótulo entre os dois conjuntos (27%
de positivos no holdout contra 17% no treino) e ajuste do modelo a um recorte
específico de Ask HN. Detalhamento em `INTELLIGENCE.md` §5.

Não apresento este motor como "alta precisão": 0,72 de precisão com 0,34 de recall
significa que ele acerta o que mostra, mas mostra pouco mais de um terço do que
deveria.

---

## 5. Benchmarks

Máquina alvo: Ryzen 3 2200G, 4 CPUs lógicas, Python 3.14.10, SQLite.

| Gerados | No banco | Clusters | Pureza | P | R | F1 | Análise | docs/s | RSS |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.000 | 863 | 50 | 0,939 | 1,00 | 0,390 | 0,561 | 3,4 s | 293 | 44,7 MiB |
| 5.000 | 4.178 | 74 | 0,928 | 1,00 | 0,323 | 0,488 | 23,2 s | 216 | 47,7 MiB |
| 10.000 | 7.985 | 83 | 0,913 | 1,00 | 0,272 | 0,428 | 46,8 s | 214 | 52,0 MiB |
| 50.000 | 29.445 | 108 | 0,916 | 1,00 | 0,168 | 0,288 | 178,7 s | 280 | 83,8 MiB |

- 12/12 famílias recuperadas em todas as escalas (antes: 1 cluster para 10 famílias).
- Escalabilidade linear; 50 mil documentos em 3 minutos e 84 MiB.
- **A precisão 1,00 vale só para este fixture.** O ruído sintético é anúncio e nota
  de versão, que o léxico não confunde com demanda. Em texto real é 0,72.
- Recall cai com o volume porque cresce a variedade de paráfrases — a limitação
  descrita em §7.2. Não é regressão de escala.

Detalhes e a janela de similaridade medida estão em `BENCHMARK.md`.

---

## 6. Resultados E2E

```
cd frontend && node e2e.mjs
PASS: navegação, busca, ficha, favoritos, projetos, relatórios, download e layout móvel.
```

Cobre: carregamento do bundle real, badge de conexão, busca global, abertura da
ficha de oportunidade, favoritar, selecionar projeto, exportar plano (download
`wdte-plano.md`), página de favoritos, geração e exportação de relatório, e layout
móvel a 390 px sem overflow horizontal.

Validação adicional em Chromium contra servidor ao vivo: 55 oportunidades, ficha
exibindo "Score provisório. Potencial de 57/100…", página *Inteligência e IA* com
três painéis, página de inteligência competitiva.

`tsc --noEmit`: 0 erros. `npm run build`: 2,6 s.

---

## 7. Segurança

### Verificado por teste
- Host/Origin/Sec-Fetch-Site inválidos → 403; content-type errado → 415; paginação abusiva → 400.
- Token de operador obrigatório fora do loopback; sem token → 401; força bruta não testada.
- Path traversal (`/../../etc/passwd`, `%2e%2e`, `--path-as-is`) serve `index.html`, sem vazamento.
- XSS em título importado é removido no armazenamento.
- SSRF: feed precisa resolver para IP público; 5 faixas privadas rejeitadas; IP fixado no handshake.
- SQL sempre parametrizado; CSP no HTML servido.
- Cache do gateway indexado por hash do payload; chave nunca vai ao log.
- Teto de mensagens do Telegram por dia; entrega idempotente.

### Pendente
- Sem TLS (depende de proxy reverso).
- Multiusuário e autorização por papel não existem.
- Rate limiting de API por IP não implementado.
- Retenção e exclusão por autor continuam procedimento externo.

---

## 8. Limitações declaradas

1. **Recall 0,34 em dados independentes.** É o bloqueio principal.
2. **Agrupamento por paráfrase não resolvido.** As distribuições de similaridade se
   sobrepõem (mesma família p05 0,08; famílias distintas p95 0,24): a frequência de
   uma oportunidade fica subestimada quando há variação de frase.
3. **Camada 2 não medida.** Contrato provado com stub; precisão e custo por
   documento exigem gateway real.
4. **Um único anotador** nos dois conjuntos, sem medida de concordância.
5. **Precisão 1,00 do benchmark sintético não é transferível** para texto real.
6. **7 das 11 fontes pedidas** continuam sem conector nativo (Indie Hackers, Reclame
   Aqui, G2, Capterra, Voicepit, Problemo) ou sujeitas a credencial (Trustpilot).
7. **Sem CI.** Toda verificação foi manual nesta rodada.

---

## 9. Pendências

| Item | Prioridade | Observação |
|---|---|---|
| Recall ≥ 0,60 em conjunto independente | P0 | exige re-rotulagem com 2 anotadores e camada 2 medida |
| Agrupamento por embeddings | P1 | `/v1/embeddings` do NEXUS; limiar derivado da janela medida |
| Medir camada 2 com gateway real | P1 | inclui custo por documento |
| CI (unittest + tsc + e2e + benchmark) | P2 | |
| TLS, multiusuário, rate limit | P2 | só se houver acesso remoto |
| Trustpilot com chave real | P2 | |
| Execução agendada por systemd/cron | P2 | |

---

## 10. Pacote portátil

```
<local>/GENERAL_DIVINO/WDTE/wdte-3.0-dist/
  wdte-3.0-portatil.tar.gz   862.168 bytes
  wdte-3.0.bundle            528.401 bytes
  wdte-evidencias.sqlite     184.320 bytes
  SHA256SUMS
```

SHA-256 (verificado com `sha256sum -c`, todos SUCESSO):

```
73ab326f7264ca3283266eb5fce07ddb2942d9bb4b23d46d7c1673d428a114f7  wdte-3.0-portatil.tar.gz
61104b858a31b785d6dba01bfa390a88babe025a884f6c366702e894f8dc4f2d  wdte-3.0.bundle
65034e44a57b55e5d072715cbf7a484b6fec76394a16d029c8e05664aba6d8d8  wdte-evidencias.sqlite
```

Os artefatos correspondem ao commit `f0a775e`. Validação em diretório limpo com
Python 3.14.9 de sistema, sem venv: `init` → `import` (5 docs) → `analyze` (3
oportunidades) → `rank` → `eval` (P 0,5 / R 0,5) → `backup` → `doctor` (integridade
ok) → `dashboard` (HTTP 200, versão 3.0.0). Tudo PASS.

---

## 11. Commits locais

```
f0a775e Benchmark reescrito: causa raiz do cluster unico corrigida
05b91ad Documentacao da 3.0: inteligencia, benchmark, roadmap e configuracao NEXUS
13b5888 Corpus rotulado, conjunto independente, testes e benchmark reescrito
0e37f16 Dashboard: score provisorio, painel de IA e execucao da fila
e4aa131 Coletores direcionados: busca no GitHub e Trustpilot
1f1fa08 Camada de IA opcional, fila persistente e autenticacao
df7d79a Substitui o motor de regras por detector hibrido e Score 2.0
```

Backup pré-3.0 verificado em `../backups-pre-3.0/` (bundle, banco e código, com
SHA256SUMS). Nada foi publicado em remoto.

---

## 12. Nota de maturidade

| Dimensão | 2.0 | 3.0 | Justificativa |
|---|---:|---:|---|
| Arquitetura | 78 | 82 | +8 módulos coesos, sem ciclo; fila e IA isoladas |
| Backend | 76 | 80 | fila persistente, auth, validação; ainda http.server single-process |
| Frontend | 82 | 83 | semântica provisório/validado legível; painel de IA |
| Coleta | 58 | 68 | GitHub com mira real, Trustpilot; 7 fontes ainda manuais |
| Inteligência | 42 | 58 | precisão 0,72 e explicável; recall 0,34 trava o teto |
| Banco de dados | 80 | 82 | schema v5, migração segura, artefato versionado |
| Segurança | 68 | 76 | auth, SSRF, CSP, XSS; sem TLS nem multiusuário |
| Desempenho | 74 | 74 | 293 docs/s; 14× mais lento por doc que o regex |
| Confiabilidade | 66 | 72 | escrita atômica, lock, breaker, recuperação de fila; sem CI |
| Testes | 72 | 78 | 58 testes + e2e real + regressão de corpus + benchmark |
| Experiência do usuário | 80 | 82 | provisório vs validado comunica o que falta pesquisar |
| Prontidão comercial | 38 | 45 | recall insuficiente para radar autônomo |
| **Geral** | **68** | **73** | |

**Por que não 90.** A missão pedia 90. Não é alcançável com recall de 0,34 em dados
independentes, agrupamento de paráfrase não resolvido, camada 2 não medida e nenhum
CI. Os 73 refletem engenharia sólida com uma capacidade de produto ainda incompleta.
Daria 85+ se o recall independente chegasse a 0,60 com precisão mantida, ou se a
camada 2 fosse medida e provasse recuperar os falsos negativos.

---

## 13. O que a 2.0 dizia e deixou de ser verdade

Correções honestas a afirmações anteriores:

1. "Recall subiu 52%" — **não se sustenta**. O ganho existia no split de calibração
   e desapareceu no conjunto independente.
2. "Score máximo alcançável é 78" — corrigido: os tetos agora somam 100 e cada
   critério alcança o próprio teto.
3. "Clustering funciona" — funciona com alta pureza e baixa cobertura; paráfrase
   continua sendo o problema.
4. "Benchmark mede 10 famílias em 10 clusters" — falso na 2.0; o gerador colapsava
   tudo em 1 cluster. Corrigido e documentado.
