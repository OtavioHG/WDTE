# Installation

## From source

Use Python 3.11 or newer, Bash and Node.js 22.12 or newer. The backend uses the Python standard library.

```bash
scripts/install.sh
scripts/wdte --version
scripts/wdte dashboard
```

The installer builds the frontend with the committed npm lockfile, creates a repository-local virtual environment and initializes the database. It preserves an existing `.env`. Configuration starts from [.env.example](.env.example).

For Python development tools, use a virtual environment with pip.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

## Portable distribution

Verify the download with `sha256sum -c SHA256SUMS` before extracting. In the extracted directory, run `scripts/install.sh --prebuilt` and `scripts/wdte dashboard`. The first run initializes an empty local database. The archive includes the project license and notices for the frontend dependencies. The labeled evaluation corpus belongs to the development checkout and is omitted from the portable distribution.

Store real credentials locally in `.env` with mode `600`. See [the quick start](QUICKSTART.md) for connector configuration and backups.

Maintainers can build this archive from an audited checkout with `npm --prefix frontend run build` followed by `scripts/package-public.sh OUTPUT_DIRECTORY`. The original `scripts/package.sh` creates a private development bundle with a database snapshot.
