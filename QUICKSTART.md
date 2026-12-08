# Início rápido

## Instalação

```bash
scripts/install.sh
scripts/wdte doctor
```

O instalador usa o lockfile do npm, compila o dashboard, cria `.venv` e inicializa o SQLite. Em um pacote portátil, troque o primeiro comando por `scripts/install.sh --prebuilt`. O instalador copia `.env.example` quando `.env` está ausente.

A CLI pode ser chamada como `scripts/wdte` ou `python -m wdte` na raiz. O pacote Python declara `wdte` como entry point.

## Coleta, análise e busca

```bash
scripts/wdte sources
scripts/wdte collect --source hackernews
scripts/wdte analyze --all
scripts/wdte rank --origin LIVE --limit 20
scripts/wdte search 'backup'
scripts/wdte dashboard --port 8765
```

Para usar um feed público autorizado, execute `scripts/wdte source-config rss --url 'https://exemplo.com.br/rss.xml'` e `scripts/wdte collect --source rss`.

Para visualizar o fluxo em um banco vazio sem rede:

```bash
scripts/wdte import examples/hackernews-public.json --source hackernews
scripts/wdte analyze --all
scripts/wdte rank --origin IMPORT
```

`scripts/wdte demo` usa uma fonte `MOCK`. Para separar a demonstração, rode `WDTE_DB=/tmp/wdte-demo.sqlite scripts/wdte demo` e use a mesma variável ao abrir o dashboard.

## Agendamento e relatórios

```bash
scripts/wdte worker --once
scripts/wdte worker
scripts/wdte report --period weekly --output relatorio.md
scripts/wdte export 1 --output plano.md
```

Execute o worker em um terminal ou serviço local. Ajuste intervalo, hora, dia da semana e pontuação mínima em Configurações. Tendências usam a data da publicação, e relatórios usam a data da coleta ou importação. Uma análise manual opera um lote por padrão, enquanto `--all` processa a fila disponível.

### Telegram

1. Configure `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` no ambiente ou em `.env`.
2. Abra a conversa com o bot e envie `/start`.
3. Execute `scripts/wdte telegram test` para verificar as credenciais com `getMe`.
4. Ative Telegram em Configurações e deixe o worker em execução.

Comandos aceitos: `/start`, `/help`, `/top`, `/today`, `/search termo`, `/status`, `/report` e `/favorites`. O bot responde apenas ao chat configurado.

## Backup e restauração

```bash
scripts/backup.sh backups/minha-copia.sqlite
WDTE_DB=data/restaurado.sqlite scripts/restore.sh backups/minha-copia.sqlite
WDTE_DB=data/restaurado.sqlite scripts/wdte doctor
```

O backup aceita uso simultâneo pela CLI ou dashboard. A restauração usa bloqueio exclusivo e recusa sobrescrita por padrão. Para substituir um banco existente, encerre os processos WDTE, confira `WDTE_DB` e use `--replace`.

| Código | Significado |
|---|---|
| 0 | Comando concluído |
| 1 | Falha operacional ou de validação |
| 2 | Argumentos inválidos |
| 3 | Coleta, importação ou worker com falha parcial ou indisponibilidade |
| 130 | Interrompido pelo usuário |

Use `scripts/wdte --help` e `scripts/wdte <comando> --help` para ver opções.
