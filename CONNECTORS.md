# Fontes e conectores

| Fonte | Método implementado | Configuração | Validação nesta entrega |
|---|---|---|---|
| Hacker News | API Firebase Ask HN e itens | Nenhuma | Fixture PASS, rede direta BLOCKED por DNS, amostra pública IMPORT PASS |
| GitHub Issues | REST Issues, ignora pull requests | WDTE_GITHUB_REPOS, GITHUB_TOKEN opcional | Fixture PASS, LIVE NOT_TESTED |
| GitHub Discussions | GraphQL com paginação | Repositórios e token com acesso | Fixture PASS, LIVE NOT_TESTED |
| Reddit | API OAuth, listagem recente | WDTE_REDDIT_SUBREDDITS, REDDIT_ACCESS_TOKEN | Fixture PASS, LIVE NOT_TESTED |
| Product Hunt | API GraphQL | PRODUCT_HUNT_TOKEN, WDTE_PRODUCT_HUNT_AUTHORIZED=1 | Fixture PASS, LIVE NOT_TESTED |
| Stack Overflow | Stack Exchange API | Consulta e STACKEXCHANGE_KEY opcional | Fixture PASS, LIVE NOT_TESTED |
| RSS, fóruns e sites personalizados | RSS 2/Atom público via HTTPS | URL autorizada | Fixture com ETag PASS, LIVE NOT_TESTED |
| Indie Hackers, Reclame Aqui, G2, Capterra, Trustpilot, Voicepit e Problemo | Catálogo, importação ou feed autorizado | Arquivo com atribuição ou feed autorizado | Integrações nativas não implementadas |
| Demonstração | Gerador local explícito | scripts/wdte demo | MOCK PASS |

- Use APIs e feeds disponibilizados para a finalidade em questão. Confirme limites, termos e licença de cada fonte.
- Para Product Hunt, habilite a variável de autorização quando o uso estiver de acordo com seus termos. A documentação restringe uso comercial sem contato com a plataforma. [Documentação Product Hunt](https://api.producthunt.com/v2/docs)
- O operador provisiona e renova o token OAuth do Reddit. Use repositórios públicos e tokens de escopo mínimo no GitHub. [REST Issues](https://docs.github.com/en/rest/issues/issues)
- Hacker News processa até 16 itens inéditos da lista Ask HN por execução. Reddit lê uma janela recente. A cobertura depende da cadência, dos limites e da retenção de cada API. [API oficial Hacker News](https://github.com/HackerNews/API)
- Stack Exchange aplica backoff quando indicado na resposta e impõe limites para paginação sem credenciais. [API Stack Exchange](https://api.stackexchange.com/docs)

A primeira versão retém o primeiro snapshot de cada identidade e deduplica conteúdo exato por origem. Usa checkpoints, IDs já vistos, rate limiting por host por processo, retry com backoff e cache condicional de feeds. Alterar a URL ou a busca reinicia o checkpoint. O filtro `WDTE_KEYWORDS` vale para coleta direta.

## Estados

- `LIVE` — última tentativa direta bem-sucedida, ainda que o lote tenha zero novos documentos.
- `DEGRADED` — erro transitório, DNS, resposta inesperada ou parte do lote rejeitada.
- `BLOCKED` — acesso recusado, autenticação inválida, redirecionamento ou destino de feed proibido.
- `NOT_CONFIGURED` — fonte inativa ou primeira coleta direta pendente.
- `MOCK` — fonte de demonstração. Importações têm origem `IMPORT` no histórico.

## Importação

JSON recebe lista de objetos e CSV usa cabeçalho. Campos: `url`, `title`, `body`, `id` opcional e `published_at` opcional em ISO 8601 ou timestamp Unix no JSON. `html` é opcional em JSON e controla a leitura de HTML. A URL e pelo menos um campo textual são obrigatórios. Limites: 2 MB e 5.000 registros.

A amostra contém títulos editoriais e trechos curtos dos posts públicos. Foi obtida por consulta manual e mantém a atribuição. [Digital Life Concierge](https://news.ycombinator.com/item?id=43772295) · [Backup no Linux](https://news.ycombinator.com/item?id=28758415)
