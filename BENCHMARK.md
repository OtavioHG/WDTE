# Benchmark — WDTE 3.0

Execução em 10 de dezembro de 2026. Linux 7.3.6-arch1-1, AMD Ryzen 3 2200G
(4 CPUs lógicas), Python 3.14.10, SQLite. Cada escala roda em processo novo e banco
temporário, isolada do banco real.

Dados brutos: `docs/evidence/benchmark-3.0.json`.

## 1. Por que este benchmark foi reescrito

O gerador anterior produzia todo documento a partir de uma única frase-modelo:
`"I would pay for a tool to automate {topic} every week; scenario {i}"`.

O boilerplate dominava o vetor de termos. Medido: **todos os 45 pares entre famílias
distintas ficaram entre 0,585 e 0,640 de cosseno**, contra limiar de merge de 0,42.
Resultado: 10 famílias colapsavam em **1 cluster**. O benchmark media o template,
não o motor.

Três correções:

1. **IDF no vetor de agrupamento** (`intelligence._ensure_fitted`): as frequências de
   documento são ajustadas no corpus vivo antes de comparar. Mediana entre famílias
   distintas caiu de 0,449 para 0,059.
2. **12 famílias com vocabulário disjunto** (8 termos próprios cada), em vez de
   frases geradas de um molde comum.
3. **Ruído variado**: anúncios compostos de 10 moldes × 26 projetos × versões e
   números aleatórios. Sem isso o ingest deduplicava 9.000 notas de versão em 6
   documentos e a "precisão 1,0" virava artefato da deduplicação.

## 2. Resultados

| Gerados | No banco | Clusters | Pureza | Precisão | Recall | F1 | Análise | docs/s | Ranking p95 | RSS | Banco |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.000 | 863 | 50 | 0,939 | 1,00 | 0,390 | 0,561 | 3,4 s | 293 | 1,84 ms | 44,7 MiB | 1,0 MiB |
| 5.000 | 4.178 | 74 | 0,928 | 1,00 | 0,323 | 0,488 | 23,2 s | 216 | 1,90 ms | 47,7 MiB | 3,3 MiB |
| 10.000 | 7.985 | 83 | 0,913 | 1,00 | 0,272 | 0,428 | 46,8 s | 214 | 1,96 ms | 52,0 MiB | 5,8 MiB |
| 50.000 | 29.445 | 108 | 0,916 | 1,00 | 0,168 | 0,288 | 178,7 s | 280 | 1,73 ms | 83,8 MiB | 18,8 MiB |

Famílias recuperadas: **12 de 12 em todas as escalas**.

### 2.1 Leitura dos números

- **Escalabilidade linear em tempo e memória.** 215–293 documentos por segundo; RSS
  de 45 a 84 MiB entre 1k e 50k. Um ciclo de 50 mil documentos consome menos de
  3 minutos e 90 MiB na máquina alvo.
- **O ranking melhora com volume**: correlação de Spearman entre tamanho do cluster
  e score subiu de 0,45 (1k) para 0,69 (50k). Mais evidência por cluster produz
  pontuação mais coerente.
- **A pureza se mantém** (0,91–0,94) em todas as escalas: cada cluster é quase
  sempre de uma única família.
- **O recall cai com o volume** (0,39 → 0,17). Não é regressão: é a limitação de
  paráfrase do item 3. Com mais documentos por família aparecem mais variações de
  frase, e o detector, que decide documento a documento, não acompanha. Recall é
  propriedade do detector, não da escala.
- **A precisão 1,00 é específica deste fixture.** O ruído sintético é composto de
  anúncios, notas de versão e registros de reunião — textos que o léxico não
  confunde com demanda. Em texto real a precisão medida é 0,72 (holdout). Não
  transportar 1,00 para o mundo real.

## 3. Qualidade do agrupamento e o limite que ele expõe

Amostra de 400 documentos por escala, com IDF ajustado como em produção:

| Escala | mesma família p05 / mediana / p95 | famílias distintas p05 / mediana / p95 |
|---|---|---|
| 1.000 | 0,088 / 0,402 / 0,786 | 0,030 / 0,119 / 0,248 |
| 50.000 | 0,081 / 0,402 / 0,786 | 0,030 / 0,115 / 0,243 |

As medianas estão bem ordenadas (0,40 contra 0,12), mas **as distribuições se
sobrepõem**: o p05 da mesma família (0,08) fica abaixo do p95 de famílias distintas
(0,24). Não existe limiar, com representação bag-of-words, que separe paráfrases de
problemas distintos.

Consequência prática, visível na tabela: com limiar 0,42 o agrupador tem alta pureza
e cobertura baixa — paráfrases do mesmo problema caem em clusters diferentes (50 a
108 clusters para 12 famílias) e a frequência observada fica subestimada.

## 4. Deduplicação

| Gerados | Rejeitados no ingest | Duplicata exata | Suprimidos na análise |
|---:|---:|---:|---:|
| 1.000 | 137 | 13,7% | 0 |
| 5.000 | 822 | 16,4% | 0 |
| 10.000 | 2.015 | 20,2% | 0 |
| 50.000 | 20.555 | 41,1% | 0 |

A proporção cresce com a escala porque o espaço de frases sintéticas é finito: com
12 famílias e poucas variações, documentos distintos passam a colidir. A rejeição no
ingest é o comportamento correto — `UNIQUE(origin, digest)` impede que a mesma
frase conte duas vezes na frequência.

A supressão de quase-duplicata em análise (limiar 0,94) não atuou neste fixture
porque o ingest já removeu as cópias exatas. Ela existe para o caso real de conteúdo
sindicado entre fontes diferentes.

## 5. Comparação com a versão anterior

| Métrica | 2.0 (com o bug) | 3.0 |
|---|---|---|
| Clusters para 10–12 famílias | 1 | 50–108 |
| Pureza | não mensurável (cluster único) | 0,91–0,94 |
| Recall sintético (1k) | não medido | 0,390 |
| Recuperação de famílias | 1/10 | 12/12 |
| Análise de 1.000 documentos | 0,25 s (motor regex) | 3,4 s (híbrido) |

O motor 3.0 é ~14× mais lento por documento no nível local e ainda assim entrega
215–293 docs/s — mais rápido do que qualquer coleta de rede. O custo é o preço da
pontuação por sentença e do ajuste de IDF.

## 6. O que este benchmark não mede

- **Qualidade semântica**: dado sintético não tem ambiguidade real. As métricas em
  texto real estão em `INTELLIGENCE.md` §5.
- **Rede**: toda coleta é simulada no nível do banco.
- **Camada 2 (IA)**: desligada, para medir apenas o motor local.
- **Concorrência**: execução single-process.

## 7. Reproduzir

```bash
PYTHONPATH=. python scripts/benchmark.py --documents 1000 5000 10000 50000 \
    --output docs/evidence/benchmark-3.0.json
```

## Radar Supremo · comparação antes e depois

Uma execução por volume e versão, em SQLite temporário e com registros MOCK. O benchmark preservou as sementes e a instrumentação originais. Os tempos de ingestão incluem normalização, deduplicação exata e inserção. A análise inclui classificação, deduplicação aproximada, agrupamento e persistência das oportunidades.

| Entrada sintética | Linhas únicas | Tempo total antes → depois | Análise antes → depois | RAM pico antes → depois | Banco antes → depois |
|---:|---:|---:|---:|---:|---:|
| 10.000 | 7.985 | 49,0 → 49,2 s | 45,73 → 45,94 s | 52,1 → 52,3 MiB | 5,75 → 5,75 MiB |
| 50.000 | 29.445 | 177,1 → 177,4 s | 169,28 → 169,82 s | 83,4 → 83,4 MiB | 18,77 → 18,77 MiB |
| 100.000 | 44.911 | 269,3 → 271,9 s | 256,49 → 259,05 s | 119,1 → 119,2 MiB | 27,07 → 27,08 MiB |

No maior lote, o tempo de inicialização SQLite foi 5,9 → 7,3 ms e a ingestão foi 9,54 → 9,62 s. A análise final processou cerca de 173 linhas únicas por segundo nesse lote. O ranking SQL e serialização final ficaram em p95 de 1,828 ms. A API na cópia real via roteador sem rede mediu p95 de 0,715–1,582 ms entre cinco rotas (50 chamadas por rota). O teste de DOM completo levou 1,863 s, incluindo a inicialização da fixture e do processo Python. Os tempos de carregamento no Chromium e de coleta com resposta externa continuam indisponíveis.

F1 sintético de 0,428, 0,288 e 0,258 à medida que o volume cresce. O benchmark histórico usa a saída agrupada como proxy do detector. O campo legado `near_duplicate_suppressed_in_analysis` calcula a diferença entre armazenados e analisados e não mede supressões semânticas. As amostras e os números publicados não permitem isolar tempo de classificação, agrupamento ou deduplicação aproximada. Os volumes de entrada contêm duplicatas intencionais e não representam 100.000 textos únicos. A pequena diferença de tempo após as correções é observacional, com uma repetição por volume.

[Baseline](docs/evidence/radar-supremo/benchmark-before.json) · [Após correções](docs/evidence/radar-supremo/benchmark-after.json) · [API sem rede](docs/evidence/radar-supremo/api-competitors.json)

Com o worker pausado, a segunda leitura de heartbeat em 20 s encontrou 34.008 KiB de RSS e 0,16 s de CPU acumulada. Esses números medem o processo ocioso, com a aplicação sem coleta em andamento. [Worker](docs/evidence/radar-supremo/worker-liveness.json)

```bash
python3 scripts/benchmark.py --documents 10000 50000 100000 --output /tmp/wdte-benchmark.json
```
