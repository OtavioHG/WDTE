![WDTE · WHYDOESNTTHISEXIST](docs/assets/portfolio-banner.png)

# WDTE · WHYDOESNTTHISEXIST

Descoberta de oportunidades de mercado baseada em evidências rastreáveis.

[Read in English](README.md) · [Engineering guide](docs/PORTFOLIO_GUIDE.md)

## Problema e abordagem

Sinais de lacunas em produtos muitas vezes perdem o contexto antes de virar hipóteses. O WDTE relaciona observações coletadas, evidências e registros de oportunidades.

## Recursos implementados

Conectores, processamento de evidências, registros de oportunidades, persistência e CLI local.

## Arquitetura

Python · SQLite · JavaScript

```mermaid
flowchart LR
    A["Conectores de origem"]
    B["Processamento de sinais"]
    C["Banco de evidências"]
    D["Consultas de oportunidades"]
    A --> B
    B --> C
    C --> D
```

## Estado e limitações

A versão 3.0.0 permanece em pré-release. O repositório contém a tag `v3.0.0-beta.1`. A auditoria executou 72 testes com sucesso no commit revisado.

## Uso local

Use Python 3.11+ e siga a [instalação](INSTALLATION.md). Execute `python -m wdte --help` e use entradas autorizadas. Reproduza a auditoria com `python -m unittest discover -s tests`.

## Evidências

[Architecture](ARCHITECTURE.md) · [Quickstart](QUICKSTART.md) · [Test sources](tests/) · [Roadmap](ROADMAP.md)

## Roadmap

Acompanhar o roadmap e manter explícita a reprodutibilidade das evidências durante o pré-release.

## Licença

[MIT](LICENSE)
