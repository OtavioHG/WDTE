# WDTE 2.0 — Inteligência de oportunidades

## Problema

Relatos de tarefas manuais, produtos insuficientes e buscas por ferramentas aparecem dispersos em comunidades e plataformas. O WDTE organiza esses sinais para responder quais problemas se repetem, quem os enfrenta e quais soluções merecem investigação.

## Implementação

1. **Coleta.** Conectores por API e feed, histórico, importação e rastreabilidade da origem.
2. **Inteligência.** Extração bilíngue, agrupamento incremental, sinais de pagamento e tendências por janela de publicação.
3. **Decisão.** Score explicável, confiança, ajuste ao perfil, concorrentes com evidências e exportação do plano de MVP.
4. **Operação.** Dashboard React/TypeScript, CLI, SQLite, tarefas recorrentes e backup restaurável.

## Demonstração reproduzível

```bash
scripts/install.sh
scripts/wdte import examples/hackernews-public.json --source hackernews
scripts/wdte analyze --all
scripts/wdte rank --origin IMPORT
```

Abra o radar. Escolha uma ficha, confira o trecho e a URL, revise o score e exporte o MVP. Para demonstrar o agrupamento com mais volume, ative os dados simulados em um banco separado.

## Escopo comprovado

O pipeline processou a amostra pública por importação e conservou sua proveniência. A suíte inclui contratos de conectores com fixtures, integração do dashboard em DOM de teste, exportação e restauração. O benchmark mede processamento de documentos em uma máquina de quatro núcleos. [Validação final](FINAL_VALIDATION.md)
