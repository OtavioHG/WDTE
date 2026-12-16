# WDTE · Engineering overview

Market opportunity discovery with traceable evidence.

## Architecture

Connectors feed processing and evidence collection. SQLite persists data used by the Python CLI and frontend. See ARCHITECTURE.md and CONNECTORS.md.

## Setup and verification

Create a Python 3.11+ virtual environment, install with `python -m pip install -e '.[dev]'` and inspect the CLI with `wdte --help`. Run `python -m pytest` locally. Use authorized sample inputs and follow QUICKSTART.md.

## Development status

The project declares version 3.0.0 and has a v3.0.0-beta.1 tag. Treat it as pre-release. The existing MIT license applies.

# WDTE · Visão de engenharia

Descoberta de oportunidades de mercado com evidências rastreáveis.

## Arquitetura

Conectores alimentam o processamento e a coleta de evidências. SQLite persiste dados consumidos pela CLI Python e pelo frontend. Consulte ARCHITECTURE.md e CONNECTORS.md.

## Configuração e verificação

Crie um ambiente virtual Python 3.11+, instale com `python -m pip install -e '.[dev]'` e confira a CLI com `wdte --help`. Execute `python -m pytest` localmente e siga QUICKSTART.md com entradas autorizadas.

## Estado de desenvolvimento

O projeto declara a versão 3.0.0 e tem a tag v3.0.0-beta.1. Mantenha a classificação de pré-release. A licença MIT existente continua aplicável.
