![WDTE · WHYDOESNTTHISEXIST](docs/assets/portfolio-banner.png)

# WDTE · WHYDOESNTTHISEXIST

Market opportunity discovery backed by traceable evidence.

[Leia em português](README.pt-BR.md) · [Engineering guide](docs/PORTFOLIO_GUIDE.md)

## Problem and approach

Signals about product gaps often lose their context before they turn into hypotheses. WDTE connects collected observations with evidence and opportunity records.

## Implemented capabilities

Data connectors, evidence processing, opportunity records, persistence and a local CLI.

## Architecture

Python · SQLite · JavaScript

```mermaid
flowchart LR
    A["Source connectors"]
    B["Signal processing"]
    C["Evidence store"]
    D["Opportunity queries"]
    A --> B
    B --> C
    C --> D
```

## Status and limitations

Version 3.0.0 remains a pre-release. The repository contains the `v3.0.0-beta.1` tag. The audit ran 72 tests successfully on the reviewed commit.

## Local usage

Use Python 3.11+ and follow [installation](INSTALLATION.md). Run `python -m wdte --help` and use authorized sample inputs. Reproduce the audit with `python -m unittest discover -s tests`.

## Evidence

[Architecture](ARCHITECTURE.md) · [Quickstart](QUICKSTART.md) · [Test sources](tests/) · [Roadmap](ROADMAP.md)

## Roadmap

Follow the project roadmap and keep evidence reproducibility explicit through pre-release changes.

## License

[MIT](LICENSE)
