# API local WDTE 2.0

Base local: `http://127.0.0.1:8765/api`. Envie JSON com `Content-Type: application/json`, exceto na importação CSV. Erros retornam `{"error":"mensagem"}`. A exportação do plano retorna Markdown.

| Método | Rota | Uso |
|---|---|---|
| GET | /health | Versão e estado do banco |
| GET | /overview | Contagens por origem, prioridades, fontes e fila |
| GET | /search?q=texto | Pesquisa em oportunidades e problemas |
| GET | /opportunities | Ranking paginado |
| GET | /opportunities/{id}?evidence_page=1 | Ficha, evidências e alternativas |
| GET | /opportunities/{id}/plan | Download Markdown do MVP |
| PUT | /opportunities/{id}/favorite | Define favorite com {"value":true} ou false |
| PUT | /opportunities/{id}/selected | Define seleção com {"value":true} ou false |
| POST | /opportunities/{id}/competitors | name, url, notes, price opcional |
| POST | /opportunities/{id}/assessments | criterion, points, reason, url |
| GET | /problems, /trends, /competitors, /runs, /logs | Listas paginadas |
| GET | /sources | Catálogo e estado |
| PUT | /sources/{id} | Objeto com url de feed ou query |
| POST | /collect | Objeto com source opcional |
| POST | /import?format=csv&source=import | Corpo CSV ou JSON bruto |
| POST | /analyze | Executa um lote pendente |
| GET, PUT | /profile | Competências, interesses, tecnologias, orçamento, horas, experiência e dificuldade |
| GET, PUT | /settings | Configuração do worker e Telegram |
| POST | /reports | Objeto com period daily ou weekly |
| GET | /reports, /reports/{id} | Histórico e corpo Markdown |

Listas retornam `items`, `total`, `page` e `size`. Filtros comuns incluem `q`, `page` e `size`. Listas de análise aceitam `origin=LIVE|IMPORT|MOCK`. O ranking também aceita `min_score`, `favorite=1` e `selected=1`.

Campos de perfil: `skills`, `technologies`, `interests`, `budget`, `hours`, `experience` e `difficulty`. Configuração: `interval_minutes`, `min_score`, `daily_hour`, `weekly_day` (0 para segunda) e `telegram_enabled`.

A coleta retorna estado, contagens e mensagem por fonte. Erros de requisição usam 400, 403, 404, 409, 413 ou 415. Erros internos retornam 500.

```bash
curl 'http://127.0.0.1:8765/api/opportunities?origin=IMPORT&size=10'
curl -X POST 'http://127.0.0.1:8765/api/analyze' -H 'Content-Type: application/json' -d '{}'
```
