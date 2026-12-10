# Inteligência — metodologia e qualidade medida

Todos os números abaixo vêm de execuções registradas em `docs/evidence/`. Onde a
medição não existe, está escrito que não existe.

**Resumo honesto em uma linha:** a 3.0 é um motor **preciso** (P ≈ 0,72) e de
**recall moderado** (R ≈ 0,34) em texto nunca visto. Não é inteligência de alta
precisão nem de alto recall; é uma melhora mensurável sobre o motor 2.0 em
precisão, com ganho de recall que **não se confirmou** fora do conjunto de
calibração.

## 1. Arquitetura em duas camadas

```
documento
   │
   ├─► Camada 1 (local, custo zero, sempre disponível)
   │     léxico de demanda  ─┐
   │     modelo estatístico ─┼─► score(nível documento) ─┐
   │     (unigramas+bigramas)│                          ├─► decisão
   │     ambos também por    └─► score(melhor sentença) ─┘
   │     sentença
   │
   └─► Camada 2 (opcional, gateway OpenAI-compatible)
         só para o que a Camada 1 rejeitou; trecho obrigatoriamente LITERAL
```

Decisão: `doc_score ≥ 0,70` **ou** `melhor_sentença ≥ 0,60`.
Pesos do blend: modelo 0,8 / léxico 0,2. Regra de blend: `max(léxico, média)`.

Esses quatro valores estão **congelados** em `wdte/training.py (FROZEN)`. O
treinador recusa gravá-los de forma diferente sem `--allow-config-change`, e toda
gravação fica registrada em `.wdte-artifacts/model_history.jsonl`.

### Por que a regra de evidência máxima

A primeira versão usava média ponderada pura. Um documento em português com a frase
explícita "eu pagaria por" recebeu score final 0,37, porque o modelo estatístico —
treinado majoritariamente em inglês — deu 0,18 e anulou o léxico, que era
categórico. Corrigido para `max(léxico, média)`: o sinal mais forte decide sozinho,
e o modelo continua servindo como resgate.

### Por que duas granularidades

Uma pergunta técnica longa contém, no meio de parágrafos de código, uma frase que
expressa necessidade. No nível do documento o sinal se dilui; no nível da sentença
ele aparece. A união dos dois foi o que sustentou a precisão sem perder recall no
split de desenvolvimento.

## 2. Léxico de demanda

`wdte/lexicon.py` — 9 categorias, inglês e português, aplicadas sobre texto
normalizado (minúsculas, sem acentos: `não` e `nao` casam com a mesma regra).

| Categoria | Exemplo de gatilho | Peso |
|---|---|---|
| `unmet_need` | "why doesn't this exist", "não existe uma ferramenta" | 3 |
| `manual_work` | "manually", "by hand", "toda semana" | 3 |
| `expensive` | "too expensive", "caro demais" | 3 |
| `complaint` | "keeps failing", "perco tempo" | 3 |
| `feature_request` | "feature request", "seria ótimo se" | 3 |
| `bad_experience` | "confusing", "difícil de usar" | 3 |
| `productivity` | "takes hours", "gargalo" | 2 |
| `automation` | "automate", "automatizar" | 2 |
| `market_gap` | "monopoly", "ninguém atende" | 2 |
| pagamento (separado) | "would pay", "eu pagaria" | 3 |

Regra de projeto: um padrão precisa expressar **necessidade, dor ou lacuna**.
Mencionar "planilha" não é sinal; "faço isso manualmente em planilha toda semana"
é. Cada acerto carrega o trecho literal que o disparou, o que torna a decisão
auditável e fornece a evidência exibida no dashboard.

## 3. Modelo estatístico

Naive Bayes com features binárias (unigramas com stemming leve + bigramas
adjacentes). Treinado offline por `scripts/train_model.py`, serializado em
`wdte/model.json` (81 KiB, 3.061 features).

Três defeitos encontrados e corrigidos durante o desenvolvimento, todos com o
motivo registrado no código:

1. **Multinomial NB saturava em 1,00.** Com features de presença/ausência, o termo
   de total por classe vira um prior de comprimento: a classe com mais documentos
   vence por margem constante. Trocado por Bernoulli.
2. **Bernoulli penalizava a classe minoritária.** Somar `log(1-p)` nos ~2.400
   termos ausentes fazia a classe com menos documentos perder por construção.
   Restringido a termos presentes; a desproporção fica só no prior.
3. **Documentos longos acumulavam evidência sem limite.** Uma pergunta de 200
   features acumulava micro-inclinações até parecer certeza. Normalizado por `√n`.

## 4. Conjuntos de avaliação

### 4.1 Corpus de calibração (`tests/fixtures/corpus.jsonl`)

428 documentos reais, rotulados manualmente, coletados de quatro APIs públicas.
Split determinístico por SHA-256 da URL: 278 dev / 150 eval. O eval nunca foi
usado para treinar nem para escolher limiar.

| Grupo | Documentos | Positivos |
|---|---:|---:|
| Hacker News (Ask HN) | 120 | 20 |
| GitHub Issues (label enhancement) | 49 | 39 |
| Stack Overflow (EN) | 82 | 6 |
| Stack Overflow (PT) | 127 | 13 |
| RSS (blog oficial do Python) | 50 | 0 |
| **Total** | **428** | **78 (18,2%)** |

### 4.2 Conjunto independente (`tests/fixtures/corpus_holdout.jsonl`)

269 documentos reais coletados **depois** do congelamento do modelo: páginas 6–8 do
feed Ask HN por data (o treino usou 0–5), consultas de Stack Overflow PT não usadas
antes, e issues do GitHub com outra frase de demanda ("it would be great if" em vez
de "i wish there was"). O agregado não é representativo porque o GitHub é 100%
positivo por construção da consulta; por isso as métricas são por fonte.

## 5. Resultados medidos

### 5.1 Split de avaliação do corpus de calibração (150 documentos)

```
Camada 1 (local, sem IA)
  precision 0,500   recall 0,500   F1 0,500
  latência p50 3,2 ms · p95 13,6 ms

  github     P 1,000  R 0,692
  hackernews P 0,500  R 0,300
  so_pt      P 0,400  R 0,400
  so_en      P 0,100  R 0,500
  rss        0 falsos positivos em 14 anúncios
```

### 5.2 Conjunto independente (269 documentos, nunca vistos)

```
geral      P 0,723  IC95 [0,582; 0,831]   R 0,337  IC95 [0,252; 0,433]   F1 0,460
github     P 1,000  R 0,675   (n=40, todos positivos por construção)
hackernews P 0,350  R 0,115   (n=224)
so_pt      P —      R 0,000   (n=5)
```

Intervalos de Wilson 95%, calculados em `wdte/evaluate.py (wilson)`.

### 5.3 Comparação com o motor 2.0

| Motor | Precision | Recall | F1 | Conjunto |
|---|---:|---:|---:|---|
| 2.0 (regex) | 0,620 | 0,330 | 0,430 | eval (150) |
| 3.0 (híbrido) | 0,500 | 0,500 | 0,500 | eval (150) |
| 3.0 (híbrido) | 0,723 | 0,337 | 0,460 | holdout (269) |

**Leitura correta desses três números.** No split de calibração o recall subiu de
0,33 para 0,50. No conjunto independente o recall ficou em 0,34 — praticamente
idêntico ao motor antigo — enquanto a precisão subiu de 0,62 para 0,72. Conclusão
defensável: a 3.0 é uma melhora de **precisão**; o ganho de recall medido na
calibração **não generalizou**.

Duas causas concorrem, e não consigo separá-las com os dados atuais:

1. **Deriva de rótulo.** Rotulei o holdout de forma mais permissiva: 27% de
   positivos no HN, contra 17% no treino, incluindo posts de discussão que
   expressam frustração sem pedir solução. Parte do recall "perdido" é definição.
2. **Ajuste ao instantâneo do corpus.** O modelo aprendeu o vocabulário de um
   recorte específico de Ask HN e transfere mal para páginas novas.

Separar as duas exige re-rotular o holdout com o mesmo protocolo do treino e com
dois anotadores independentes — não foi feito, e é a maior limitação desta
avaliação.

### 5.4 Onde a Camada 1 falha

- **Stack Overflow (EN)**: precisão 0,10. Vocabulário de problema ("doesn't work",
  "keeps failing") é idêntico ao de demanda real. É a maior fonte de falsos
  positivos e não foi resolvida por bigramas nem por pontuação por sentença.
- **Discussões do Hacker News** que mencionam dor sem pedir solução.
- **Português**: o modelo estatístico tem pouca cobertura; o léxico sustenta quase
  toda a detecção nesse idioma.

## 6. Agrupamento

Vetores de termos com hash (512 dimensões), cosseno, limiar de merge 0,42 e
supressão de quase-duplicata em 0,94.

### 6.1 Correção do benchmark

O gerador antigo produzia todos os documentos a partir de uma única frase-modelo.
O boilerplate dominava o vetor: **todos os 45 pares entre famílias distintas ficavam
entre 0,585 e 0,640 de cosseno**, contra limiar 0,42 — tudo colapsava em um único
cluster. O benchmark media o template, não o motor.

Duas correções:

1. **Ponderação IDF** em `_ensure_fitted`: as frequências de documento são
   ajustadas no corpus vivo antes de comparar vetores. Sem isso, 11 dos 17 tokens
   de dois problemas **não relacionados** vinham da estrutura de frase comum e o
   cosseno entre eles dava 0,39. Com IDF, a mediana cruzada caiu de 0,449 para 0,059.
2. **Fixture com vocabulário disjunto**: 12 famílias com 8 termos próprios cada,
   mais duplicatas exatas e ruído.

### 6.2 O que o benchmark revelou (limitação real do agrupador)

Amostra de 400 documentos por escala, com IDF ajustado como em produção
(`scripts/benchmark.py`):

| Escala | mesma família p05 / mediana / p95 | famílias distintas p05 / mediana / p95 |
|---|---|---|
| 1.000 | 0,088 / 0,402 / 0,786 | 0,030 / 0,119 / 0,248 |
| 50.000 | 0,081 / 0,402 / 0,786 | 0,030 / 0,115 / 0,243 |

As medianas estão bem ordenadas (0,40 contra 0,12), mas **as distribuições se
sobrepõem**: o p05 da mesma família (0,08) fica abaixo do p95 de famílias distintas
(0,24). Não existe limiar, com representação bag-of-words, que separe paráfrases de
problemas distintos.

Na prática, com limiar 0,42 o agrupador tem **alta pureza e baixa cobertura** —
paráfrases do mesmo problema caem em clusters diferentes e a frequência observada
fica subestimada. Medido: 50 clusters (1k) a 108 clusters (50k) para 12 famílias,
pureza 0,91–0,94, 12/12 famílias recuperadas em todas as escalas.

Correção definitiva: embeddings (`/v1/embeddings` do NEXUS). Está no roadmap.

## 7. Camada 2 — gateway de IA

Implementada em `wdte/ai.py` e `wdte/intelligence.py (LlmAnalyzer)`. Configuração
por `NEXUS_BASE_URL`, `NEXUS_API_KEY` e `NEXUS_MODEL` (com `WDTE_AI_*` como
alternativa). O alias `nexus-free` é reportado por `ai-doctor` quando o gateway o
anuncia.

Garantias verificadas por teste:
- só aceita resposta cujo `excerpt` seja substring literal do documento;
- schema com `is_problem`, `category`, `excerpt`, `confidence` validado;
- uma violação de schema gera **um** retry de correção e depois falha explícita;
- cache persistente por (modelo, payload): a segunda chamada idêntica não vai à rede;
- contabilidade de tokens por modelo em `ai_usage`;
- circuit breaker abre após 3 falhas e permanece aberto 5 minutos;
- falha de transporte não perde documento: ele permanece na fila;
- nenhum caminho infere disposição a pagar a partir do modelo.

**Não medido**: a precisão da Camada 2. Não havia gateway ativo nem autorização de
custo durante a validação. O que está comprovado é o contrato de transporte, o
schema, o cache, o breaker, a contabilidade e a rejeição de trechos não literais,
exercitados com um stub local compatível com OpenAI. `wdte ai-doctor` contra
`127.0.0.1:8787` retornou `reachable: false` — comportamento correto, com degradação
graciosa para o motor local.

## 8. Limitações estatísticas

- 78 positivos no corpus de calibração e 101 no holdout: intervalos largos (o IC95
  de recall no holdout vai de 0,25 a 0,43).
- Um único anotador em ambos os conjuntos; não há medida de concordância (kappa).
  É o próximo passo metodológico antes de qualquer afirmação forte.
- Proporção de fontes não reflete uso real; o GitHub é 100% positivo por construção.
- O corpus sintético mede escalabilidade e agrupamento, não qualidade semântica.
- Nenhum teste com gateway real; custo por documento não medido.

## 9. Como reproduzir

```bash
scripts/wdte eval --split eval        # corpus de calibração
scripts/wdte eval --split holdout     # conjunto independente
python scripts/train_model.py         # recalibra (exige --allow-config-change
                                      # se o ponto de operação mudar)
python -m unittest tests.test_corpus  # regressão
python scripts/benchmark.py --documents 1000 5000 10000 50000
```

`tests/test_corpus.py` impõe pisos de **precisão 0,45 e recall 0,45** no split de
avaliação. Esses pisos são **requisitos mínimos provisórios**, não padrão de
excelência: existem para impedir regressão silenciosa e não autorizam chamar o
motor de preciso. O ganho de F1 sobre o motor 2.0 também é verificado. Nenhum teste
consome o holdout — ele é de uso único, para não virar conjunto de ajuste.
