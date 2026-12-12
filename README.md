# WHYDOESNTTHISEXIST? · WDTE

[Leia em português](README.pt-BR.md) · [Installation](INSTALLATION.md) · [Quick start](QUICKSTART.md) · [Architecture](ARCHITECTURE.md)

WDTE is an AI-assisted market intelligence and opportunity discovery engine. It turns recurring problems in public discussions into ranked hypotheses for products, services and freelance projects, with links back to the evidence.

**Version 3.0.0 · pre-release.** The engine runs locally with Python and SQLite. An optional OpenAI-compatible NEXUS AI gateway can augment analysis. The local detector remains available without gateway credentials.

## What you can use

| Status | Capabilities |
| --- | --- |
| Implemented | Connector and file ingestion, text normalization, deduplication, bilingual problem detection, clustering, evidence-linked ranking, CLI, local HTTP API, React dashboard, SQLite backups and persistent task queue |
| Optional integrations | Telegram Bot API notifications and NEXUS AI diagnostics and structured inference. Configuration and successful delivery or inference determine operational status |
| Experimental | Classifier coverage on independent data, paraphrase clustering and enrichment through an AI gateway |
| Planned | Expanded source validation, stronger independent evaluation and easier unattended deployment. See the [roadmap](ROADMAP.md) |

```mermaid
flowchart LR
    Sources["Public APIs, authorized feeds, imports"] --> Collect["Collectors and normalization"]
    Collect --> Store[("SQLite documents, jobs and evidence")]
    Store --> Detect["Deduplication, detection and clustering"]
    Nexus["Optional local NEXUS AI"] -.-> Detect
    Detect --> Store
    Worker["Persistent worker"] --> Store
    Store --> API["Local HTTP API and CLI"]
    API --> UI["React dashboard"]
    Worker --> TG["Optional Telegram notifications"]
```

## Run a local demo

Python 3.11+ is required. Building the React dashboard from source also requires Node.js 22.12+ and npm.

```bash
scripts/install.sh
export WDTE_DB=data/demo.sqlite
scripts/wdte --version
scripts/wdte demo
scripts/wdte rank --origin MOCK --limit 5
scripts/wdte dashboard
```

Open the loopback address printed by the dashboard. Demo opportunities are tagged `MOCK`. To inspect source health and look for newly collected evidence, run:

```bash
export WDTE_DB=data/wdte.sqlite
scripts/wdte sources
scripts/wdte collect --source hackernews
scripts/wdte analyze --all
scripts/wdte rank --origin LIVE --limit 10
scripts/wdte status
```

See [connector configuration](CONNECTORS.md) and the [API reference](API.md).

## Verification and limitations

The local portfolio candidate passed **72 tests** under both unittest and pytest, the production frontend build and the dashboard DOM integration test with the real API dispatcher and temporary SQLite. See [testing instructions](TESTING.md) for reproduction and current verification limits.

Rankings express evidence strength. Market size, buyer intent and willingness to pay still need independent validation. Connectors can require authorization, credentials or operator-supplied feeds and queries. Live collection depends on provider availability. See the [source coverage notes](CONNECTORS.md).

See [contributing](CONTRIBUTING.md) for changes and [security](SECURITY.md) for private reports.

## License

WDTE source code is distributed under the [MIT License](LICENSE). Third-party dependencies and source material retain their respective terms.
