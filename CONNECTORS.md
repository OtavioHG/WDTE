# Conectores e procedência — WDTE 3.0

Estado verificado em 2026-12-10 com chamadas reais às APIs públicas.

| Fonte | Método | API oficial | Configuração | Verificação |
|---|---|---|---|---|
| Hacker News | Firebase `askstories` + `item` | Sim | nenhuma | **LIVE PASS** — 16 docs/execução, incremental |
| Stack Overflow | Stack Exchange 2.3 `/search/advanced` | Sim | consulta | **LIVE PASS** — 7 docs |
| RSS / Atom | HTTPS direto com ETag/Last-Modified | N/A | URL | **LIVE PASS** — 50 docs; 304 na 2ª execução |
| GitHub Issues | `/search/issues` com frase, label e reações | Sim | `query`, `labels`, `min_reactions`, `repos` | **LIVE PASS** — 100 docs com `"i wish there was" label:enhancement` |
| GitHub Discussions | GraphQL paginado | Sim | repositórios + token | Fixture PASS / LIVE BLOCKED (token) |
| Reddit | OAuth `/r/{sub}/new` | Sim | subreddits + token | Fixture PASS / LIVE BLOCKED (token) |
| Product Hunt | GraphQL | Sim, com termos restritivos | token + autorização explícita | Fixture PASS / LIVE BLOCKED |
| Trustpilot | `/v1/business-units/{id}/reviews` | Sim (chave pública) | `TRUSTPILOT_API_KEY` + `business_unit_id` | Fixture PASS / LIVE BLOCKED (chave) |
| Indie Hackers | — | Não existe | importação manual | SEM CONECTOR — termos proíbem coleta automatizada |
| Reclame Aqui | — | Não existe | importação manual | SEM CONECTOR — apenas via parceria |
| G2 | — | API de fornecedor | importação manual | SEM CONECTOR |
| Capterra | — | Não existe | importação manual | SEM CONECTOR — adquirida pela G2 |
| Voicepit | — | Não confirmado | importação manual | SEM CONECTOR — é concorrente do WDTE |
| Problemo | — | Não verificado | importação manual | SEM CONECTOR |
| Importação CSV/JSON | manual | N/A | arquivo até 2 MB | PASS |

## Modos do GitHub

O modo antigo baixava as issues atualizadas mais recentes de um repositório — o que
transforma o radar em um leitor de bug tracker. Agora existem dois modos, escolhidos
pela configuração:

1. **Busca direcionada** (preferido) — `query`, `labels`, `min_reactions` montam uma
   requisição `/search/issues`. Exemplo que funcionou:
   `{"query": "\"i wish there was\"", "labels": ["enhancement"], "min_reactions": 2}`
   → 100 issues de demanda real, 55 oportunidades.
2. **Listagem por repositório** (legado) — `/repos/{owner}/{repo}/issues`.

Limite medido: 60 requisições/hora sem token (o contador chegou a 3 restantes após
57 usos durante a auditoria). Use `GITHUB_TOKEN` em operação contínua.

## Configuração por fonte

```bash
scripts/wdte source-config github --query '"i wish there was"'
scripts/wdte source-config stackoverflow --query "is there a tool for"
scripts/wdte source-config rss --url https://exemplo.org/feed
scripts/wdte source-config trustpilot --business_unit_id <id>   # chave no ambiente
```

Via API/dashboard: `PUT /api/sources/{id}` com JSON
(`query`, `labels`, `min_reactions`, `repos`, `business_unit_id`, `url`).

## Estados

- `LIVE` — última tentativa direta bem-sucedida, mesmo com zero documentos novos.
- `DEGRADED` — erro transitório, DNS, resposta inesperada ou parte do lote rejeitada.
- `BLOCKED` — acesso recusado (401/403/451), redirecionamento ou destino de feed proibido.
- `NOT_CONFIGURED` — fonte inativa ou sem credencial.
- `MOCK` — demonstração. Importações têm origem `IMPORT` no histórico.

## Regras de coleta

- Use apenas APIs e feeds disponibilizados para a finalidade pretendida. Confirme
  limites, termos e licença de cada fonte.
- **Hacker News**: até 16 itens inéditos de Ask HN por execução, checkpoint por ID.
- **Stack Overflow**: respeita o campo `backoff` da resposta e o registra no
  checkpoint; sem chave, a cota é de ~300 requisições/dia por IP.
- **GitHub**: 60 req/h sem token, 5.000/h com token; pull requests são ignorados.
- **RSS**: cache condicional por ETag/Last-Modified; DTD é rejeitado por segurança.
- **Trustpilot**: lê apenas avaliações públicas de uma unidade de negócio.
- Feeds configuráveis precisam resolver para endereços públicos — o transporte usa
  o IP validado e recusa redirecionamento (proteção contra SSRF).

## Deduplicação

Três níveis, todos ativos:

1. `UNIQUE(source_id, origin, external_id)` — mesmo item não entra duas vezes.
2. `UNIQUE(origin, digest)` — mesmo conteúdo não entra duas vezes, mesmo com id
   externo diferente.
3. Supressão de quase-duplicata no agrupamento (similaridade ≥ 0,94): cópias
   sindicadas não inflam a frequência e, portanto, não inflam o score.

## Importação manual

JSON: lista de objetos. CSV: cabeçalho. Campos `url`, `title`, `body`, `id`
opcional e `published_at` opcional (ISO 8601 ou timestamp Unix). A URL e pelo menos
um campo textual são obrigatórios. Limites: 2 MB e 5.000 registros.
