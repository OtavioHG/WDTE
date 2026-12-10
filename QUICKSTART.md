# Operação — WDTE 3.0

## Instalação

```bash
scripts/install.sh              # compila o dashboard (Node) e cria o venv
scripts/install.sh --prebuilt   # usa o dashboard já compilado (só Python)
scripts/wdte doctor             # banco, integridade, dashboard e conectores
```

Requisitos: Python 3.11+. Node 22.12+ apenas para compilar o frontend.
Nenhuma dependência Python — o backend usa só biblioteca padrão.

## Comandos

| Comando | Função |
|---|---|
| `wdte init` | cria e migra o banco (schema v5) |
| `wdte doctor` | diagnóstico de banco, dashboard e conectores |
| `wdte collect [--source X]` | executa coletores autorizados |
| `wdte analyze --all` | classifica a fila de documentos |
| `wdte rank [--limit N] [--min-score N]` | lista oportunidades |
| `wdte search TERMO` | busca em oportunidades |
| `wdte sources` | lista fontes e estados |
| `wdte source-config FONTE …` | configura feed, consulta, busca GitHub ou unidade Trustpilot |
| `wdte import ARQUIVO` | importa CSV ou JSON |
| `wdte eval [--split eval\|dev\|all]` | métricas do detector no corpus rotulado |
| `wdte ai-doctor` | valida o gateway OpenAI-compatible (`/v1/models`) |
| `wdte queue [list\|drain]` | inspeciona ou processa a fila de tarefas |
| `wdte auth-token` | imprime o token de operador (uso local) |
| `wdte demo` | insere dados MOCK e roda a análise |
| `wdte report --period weekly` | gera relatório Markdown |
| `wdte export ID` | exporta o plano de MVP |
| `wdte worker [--once]` | ciclo agendado completo |
| `wdte dashboard [--port N]` | inicia o dashboard local |
| `wdte backup ARQUIVO` | cópia consistente + verificação de integridade |
| `wdte restore ARQUIVO [--replace]` | restaura cópia verificada |
| `wdte telegram test` | valida credenciais do bot |

## Fluxo diário

```bash
scripts/wdte collect            # coleta todas as fontes configuradas
scripts/wdte analyze --all      # classifica, agrupa, pontua
scripts/wdte rank --min-score 40
scripts/wdte dashboard
```

Ou, em produção, deixe o worker cuidando disso:

```bash
scripts/wdte worker
```

O worker a cada ciclo: drena a fila de tarefas, coleta, analisa até esvaziar,
recalcula oportunidades e envia notificações. Intervalo configurável na tela de
Configurações (5 a 10.080 minutos).

## Configurar uma fonte

Nada de editar `.env` para fontes que não exigem credencial:

```bash
scripts/wdte source-config hackernews                 # já pronto, sem configuração
scripts/wdte source-config stackoverflow --query "is there a tool for"
scripts/wdte source-config rss --url https://exemplo.org/feed
scripts/wdte source-config github --query '"i wish there was"' --labels enhancement --min-reactions 2
scripts/wdte source-config trustpilot --business-unit-id <id>
```

Credenciais (quando a fonte exige) ficam no `.env`, modo 600.

## Filas em vez de bloqueio

`POST /api/collect` e `POST /api/analyze` agora **enfileiram** e retornam o id da
tarefa. Use `?wait=1` para o comportamento síncrono (CLI e testes). O dashboard
processa a fila na tela *Inteligência e IA*; o worker a drena a cada ciclo.

## Gateway de IA

```bash
export WDTE_AI_BASE_URL=http://127.0.0.1:8787/v1
export WDTE_AI_MODEL=nexus-auto
export AI_API_KEY=<chave do projeto>      # se o gateway exigir
scripts/wdte ai-doctor
```

`ai-doctor` consulta `/v1/models`, confere se o modelo configurado existe e informa
o estado do circuit breaker. Sem gateway, o sistema continua funcionando pela
camada local — a camada 2 é estritamente aditiva.

Modelos econômicos/locais são preferíveis: use `nexus-local` ou `nexus-fast` para
volume e `nexus-reasoning` apenas em revisão.

## Autenticação

Por padrão o dashboard escuta em `127.0.0.1` e não exige token. Ao expor em outra
interface, o token passa a ser obrigatório automaticamente:

```bash
export WDTE_BIND=0.0.0.0        # ou WDTE_REQUIRE_AUTH=1
scripts/wdte auth-token          # gere e leia o token (arquivo 0600)
curl -H "Authorization: Bearer <token>" http://host:8765/api/overview
```

## Backup e restauração

```bash
scripts/backup.sh /caminho/wdte-$(date +%F).sqlite
scripts/restore.sh /caminho/copia.sqlite --replace
```

O backup usa a API SQLite (não copia arquivo em uso), roda `integrity_check` e
`foreign_key_check` antes de publicar o destino, e verifica a versão de schema.

## Problemas comuns

| Sintoma | Causa provável | Ação |
|---|---|---|
| `Banco em uso por outro processo WDTE` | worker ou dashboard ativo | encerre um dos dois ou use `--once` |
| Fonte em `NOT_CONFIGURED` | falta credencial ou config | `wdte source-config` / `.env` |
| Fonte em `BLOCKED` | 401/403/451 da origem | verifique token e termos de uso |
| `ai-doctor` com `reachable: false` | gateway desligado | inicie o NEXUS ou ignore: camada 1 basta |
| Score baixo e `prov` no ranking | falta revisão de lacuna e mercado | abra a ficha e registre com URL |
| `wdte eval` retorna 3 | métricas abaixo do piso | não publique; investigue regressão |
