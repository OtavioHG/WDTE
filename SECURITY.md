# Segurança e confiabilidade

## Implantação

Execute como usuário sem privilégios. O dashboard escuta em `127.0.0.1` e pressupõe uso de operador único. O servidor verifica Host e Origin, limita requisições simultâneas, valida entradas e restringe o tamanho das mensagens. Uso multiusuário exige autenticação e autorização próprias.

Os coletores usam HTTPS com validação TLS. Feeds configuráveis precisam resolver para endereços públicos. A conexão usa o IP validado, e solicitações que exigem redirecionamento são recusadas. Use URLs públicas sem segredos e respeite políticas de acesso e licenças.

## Conteúdo externo e IA

A ingestão sanitiza HTML e limita texto. O frontend renderiza conteúdo em texto, aplica política de segurança de conteúdo e usa links com protocolos validados. Consultas SQL parametrizam dados externos.

A IA trata documentos como entrada não confiável. O provedor opcional recebe o documento em um campo separado, sem acesso a ferramentas, e a resposta é restrita a tipos permitidos e trechos literais. Um erro do modelo ainda pode classificar ou selecionar um trecho inadequado. O envio para um provedor externo exige ativação explícita. Preserve dados confidenciais em processamento local.

## Credenciais e dados

- Mantenha tokens no ambiente ou em `.env` com modo 600. O exemplo guarda somente nomes de variáveis e valores públicos.
- Backups contêm documentos, perfil, favoritos e histórico. Proteja o acesso e cifre o armazenamento quando os dados exigirem. SQLite guarda o conteúdo sem cifra própria.
- Revogue tokens expostos. A política de retenção e a exclusão por autor exigem procedimento operacional externo nesta versão.
- O Telegram responde somente ao chat configurado. O teste CLI usa `getMe`. A entrega pode duplicar se o processo cair entre o envio remoto e a confirmação gravada no SQLite.

## Recuperação e limites

WAL, transações, ingestão idempotente e bloqueios de processo protegem reexecuções. Uma execução `RUNNING` abandonada fica elegível para recuperação após duas horas. O backup usa a API SQLite, verifica integridade e chaves estrangeiras e só publica o destino após a validação. A restauração usa exclusividade no WDTE.

| Limite | Valor |
|---|---:|
| Workers de coleta | 2 padrão, até 8 |
| Lote econômico | Até 100 |
| Lote intensivo | Até 500 |
| Lote com classificador opcional | Até 8 |
| Resposta de fonte | Até 2 MB, inclusive após descompactar |
| Importação | Até 2 MB e 5.000 registros |
| Página da API | Até 100 itens |
| Requisições concorrentes | Até 16 |

## Private vulnerability reports

Use GitHub private vulnerability reporting when enabled. If the option is unavailable, contact the maintainer privately before sharing evidence. Include the affected version, reproduction steps using test data and the impact. Redact tokens, local paths and customer data.
