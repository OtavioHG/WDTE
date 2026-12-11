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
| `wdte init` | cria e migra o banco |
| `wdte --version` | informa a versão instalada |
| `wdte status` | resume banco, dados, worker e fila |
| `wdte network` | sonda HTTPS e informa erros de DNS, HTTP e cotas com o modo de autenticação do GitHub |
| `wdte homologate [--live]` | verifica o banco em cópia isolada e pode tentar coleta |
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
| `wdte worker [run\|status\|pause\|resume] [--once]` | executa ou inspeciona a automação |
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
scripts/wdte collect --source hackernews             # fonte pública pronta para tentativa
scripts/wdte source-config stackoverflow --query "is there a tool for"
scripts/wdte source-config rss --url https://example.org/feed
scripts/wdte source-config github --query '"i wish there was"' --labels enhancement --min-reactions 2
scripts/wdte source-config trustpilot --business-unit-id ID_DA_UNIDADE
```

Credenciais (quando a fonte exige) ficam no `.env`, modo 600.

## Filas em vez de bloqueio

`POST /api/collect` e `POST /api/analyze` agora **enfileiram** e retornam o id da
tarefa. Use `?wait=1` para o comportamento síncrono (CLI e testes). O dashboard
processa a fila na tela *Inteligência e IA*; o worker a drena a cada ciclo.

## Gateway de IA

```bash
export NEXUS_BASE_URL=http://127.0.0.1:8787/v1
export NEXUS_MODEL=nexus-local
# Preencha NEXUS_API_KEY no .env local com a chave de projeto.
scripts/wdte ai-doctor
scripts/wdte ai-doctor --infer
```

`ai-doctor` consulta `/v1/models`, confere se o modelo configurado existe e informa
o estado do circuit breaker. Sem gateway, o sistema continua funcionando pela
camada local — a camada 2 é estritamente aditiva.

Para habilitar análise com IA, configure o alias `nexus-local` no gateway local e autorize explicitamente o envio de trechos com `WDTE_AI_SEND_DOCUMENTS=1`. O teste de inferência usa um prompt sintético. Consulte [Integração NEXUS](NEXUS_INTEGRATION.md).

## Autenticação

Por padrão o dashboard escuta em `127.0.0.1` e não exige token. Ao expor em outra
interface, o token passa a ser obrigatório automaticamente:

```bash
export WDTE_BIND=0.0.0.0        # ou WDTE_REQUIRE_AUTH=1
scripts/wdte auth-token          # gere e leia o token (arquivo 0600)
curl -H "Authorization: Bearer <token>" http://host:8899/api/overview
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
| `Banco em uso por outro processo WDTE` | segundo worker ou restauração concorrente | verifique processos antes de iniciar outro worker ou restaurar |
| Fonte em `NOT_CONFIGURED` | falta credencial ou config | `wdte source-config` / `.env` |
| Fonte em `BLOCKED` | 401/403/451 da origem | verifique token e termos de uso |
| `ai-doctor` com `reachable: false` | gateway desligado | inicie o NEXUS ou ignore: camada 1 basta |
| Score baixo e `prov` no ranking | falta revisão de lacuna e mercado | abra a ficha e registre com URL |
| `wdte eval` retorna 3 | métricas abaixo do piso | não publique; investigue regressão |

## Operação no host

```bash
scripts/wdte dashboard                     # http://127.0.0.1:8899
scripts/wdte worker                        # outro terminal
scripts/wdte doctor
scripts/wdte sources
scripts/wdte collect --source hackernews
scripts/wdte analyze --all
scripts/wdte rank --origin LIVE
scripts/wdte search automação --origin IMPORT
scripts/wdte queue list
scripts/wdte telegram test
python3 -m unittest discover -v
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

Encerre o dashboard e o worker com Ctrl+C nos terminais em que foram iniciados. `WDTE_PORT` configura a porta padrão e tem efeito no proxy do Vite quando exportada no mesmo terminal. `--port` sobrescreve a porta da CLI. O acesso padrão é por loopback.

As APIs assíncronas devolvem um ID de tarefa. Consulte a fila e o histórico para o resultado. Quando configurado, o worker atende a fila a cada 20 s e executa a coleta periódica de forma independente. Um diagnóstico Telegram com `--send` usa o destino ativo e deve ser executado com as credenciais já autorizadas. Consulte [Telegram](TELEGRAM_VALIDATION.md) e [NEXUS](NEXUS_INTEGRATION.md) para configuração.
