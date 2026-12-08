# Benchmark

Execução local em 8 de dezembro de 2026, em Linux com AMD Ryzen 3 2200G, quatro CPUs lógicas, Python 3.14.10 e SQLite. O modo econômico analisou lotes de 100 registros e usou o classificador padrão. Cada cenário rodou em um processo novo e em um banco temporário.

| Documentos MOCK | Lotes | Ingestão | Análise | Ranking p95 | Pico RSS do processo |
|---:|---:|---:|---:|---:|---:|
| 1.000 | 10 | 78,20 ms | 168,87 ms | 1,18 ms | 33,55 MiB |
| 5.000 | 50 | 398,20 ms | 1.136,92 ms | 1,14 ms | 36,72 MiB |

O ranking mede 30 consultas depois de cinco consultas de aquecimento. O pico RSS inclui Python, geração da massa sintética, ingestão, análise e consultas. Ambos os cenários construíram dez clusters a partir de dez famílias sintéticas. Essa distribuição tem alta repetição e não mede precisão em texto real, volume de clusters em produção, uso de navegador ou latência de rede.

```bash
PYTHONPATH=. python scripts/benchmark.py --documents 1000
PYTHONPATH=. python scripts/benchmark.py --documents 5000
```

Dados brutos: [1.000 documentos](docs/evidence/benchmark-1000.json) e [5.000 documentos](docs/evidence/benchmark-5000.json).
