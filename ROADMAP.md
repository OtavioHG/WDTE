# Roadmap — WDTE 3.0

Estado em 2026-12-10. Cada item traz o que falta e como saber que terminou.

## Concluído na 3.0

| Entrega | Verificação |
|---|---|
| Motor híbrido (léxico + modelo estatístico, documento e sentença) | corpus rotulado + teste de regressão |
| Opportunity Score 2.0 com tetos somando 100 | teste por critério |
| Score provisório vs validado, com `potential` | testes de revisão |
| Camada de IA opcional (cache, breaker, tokens, schema, trecho literal) | testes com stub OpenAI-compatible |
| GitHub com busca por frase, label e reações | teste de contrato + coleta real de 100 issues |
| Conector Trustpilot | teste de contrato |
| Fila persistente de tarefas | testes de fila e falha |
| Autenticação por token fora do loopback | teste de 401/200 |
| Telegram idempotente com recibo e teto diário | testes de entrega |
| Inteligência competitiva com procedência | testes de dossiê |
| Escrita atômica e versionada do modelo | 7 testes de treino |
| Ponderação IDF no agrupamento | benchmark de agrupamento |

## Próximos passos, por valor

### 1. Recall em dados não vistos — prioridade máxima

O conjunto independente mostrou recall de 0,34 (IC95 0,25–0,43) contra 0,50 no
split de avaliação usado na calibração. O ganho de recall **não generalizou**. É o
único item que separa o produto de um radar confiável.

- Reconstruir o conjunto independente com um protocolo de rotulagem idêntico ao do
  treino (dois anotadores + medida de concordância), porque parte da diferença
  medida vem de deriva de rótulo entre os conjuntos.
- Avaliar a camada 2 (LLM) no mesmo conjunto, com custo medido por documento.
- Meta: recall ≥ 0,60 em conjunto independente com precisão ≥ 0,60.

### 2. Agrupamento por paráfrase

Medido no benchmark: pureza alta (0,93) e cobertura baixa — paráfrases do mesmo
problema caem em clusters diferentes porque as distribuições de similaridade se
sobrepõem (mesma família p05 = 0,089; famílias distintas p95 = 0,240). Consequência
prática: a frequência de uma oportunidade fica subestimada.

- Substituir o cosseno de termos por embeddings (`/v1/embeddings` do NEXUS) com
  limiar derivado da janela medida, não ajustado a métrica.
- Manter o caminho lexical como fallback quando não houver gateway.

### 3. Camada 2 medida com gateway real

O contrato está provado com stub; a precisão da camada 2 não foi medida.

- Rodar `wdte ai-doctor` contra o NEXUS e registrar tokens por documento.
- Medir precisão/recall da camada 2 isoladamente e combinada.
- Definir teto de custo por ciclo (`WDTE_AI_MAX_TOKENS` e orçamento diário).

### 4. Fontes sem conector

Trustpilot está implementado e bloqueado por chave; Reddit, Product Hunt e
Discussions bloqueados por token. Indie Hackers, Reclame Aqui, G2, Capterra,
Voicepit e Problemo não têm API pública — permanecem como importação manual.

- Ativar Trustpilot com uma chave real e medir qualidade das avaliações coletadas.

### 5. Operação contínua

- Execução agendada por systemd/cron com alerta de falha (hoje o worker é manual).
- Retenção de dados e exclusão por autor.
- Backup automático com rotação.
- TLS e proxy reverso quando houver acesso remoto.

### 6. Distribuição

- Testar em outra distribuição Linux além do Arch.
- Container opcional (o NEXUS tem `Dockerfile`; o WDTE não).
- Executar a CI de Python, TypeScript, Playwright e segurança no GitHub. Incluir benchmark em alterações do motor de análise.

## Não recomendado

- Baixar o limiar do detector para "melhorar recall". A curva medida mostra que
  cada 0,1 de recall custa ~0,1 de precisão; o ganho seria cosmético.
- Scraping de Indie Hackers, Capterra, G2 ou Reclame Aqui. Os termos proíbem e o
  risco jurídico fica com o operador.
- Aumentar o número de fontes antes de resolver o recall. Mais documentos com o
  mesmo detector produz mais ruído, não mais oportunidades.
