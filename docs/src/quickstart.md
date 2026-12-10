# Quickstart

This walkthrough creates a documentation site with separate server and client documentation groups. Each group has its own sidebar and page-search index.

## Step 1: Create a project

```bash
mkdir my-project
cd my-project

uv venv
uv pip install fr-docs
mkdir -p docs/src
```

You can also run `fr-docs init` to scaffold a `docs/` directory and starter files.

## Step 2: Create `docs/config.json`

The example below uses the multi-page sidebar format. The top-level `server` and `client` keys are group names. Each group contains section names, and each section maps Markdown slugs to their display labels.

```json
{
  "$schema": "https://raw.githubusercontent.com/Omena0/fr-docs/main/config.schema.json",
  "project_name": "My Project",
  "project_url": "https://github.com/your-org/my-project",
  "site_path_prefix": "/my-project/",
  "header_links": {
    "Server API": "server.html",
    "Client API": "client.html"
  },
  "sidebar": {
    "server": {
      "Getting started": {
        "server": "Overview"
      },
      "API reference": {
        "server-auth": "Authentication"
      }
    },
    "client": {
      "Getting started": {
        "client": "Overview"
      },
      "API reference": {
        "client-init": "Initialize"
      }
    }
  },
  "source_files": {
    "server": {
      "patterns": ["server/**/*.py"],
      "ignore": ["tests", "__pycache__"]
    },
    "client": {
      "patterns": ["client/**/*.ts"],
      "ignore": ["node_modules", "dist"]
    }
  },
  "build": {
    "workers": 6,
    "minify_html": true,
    "optimize_html": true,
    "zstd_level": 22,
    "auto_update": true
  }
}
```

The `header_links` entries provide direct links to each group's landing page. In this example, the corresponding output files are `server.html` and `client.html`.

`source_files` patterns from all groups are combined into the shared source-code index used by code references and file/symbol search. The `ignore` entries are directory names, not glob patterns.

## Step 3: Add Markdown files

Each sidebar slug corresponds to a Markdown file under `docs/src/`. For example, the `server-auth` slug uses `docs/src/server-auth.md`.

```text
docs/
├── config.json
└── src/
    ├── server.md
    ├── server-auth.md
    ├── client.md
    └── client-init.md
```

Start each file with a heading. For example, `docs/src/server.md` could contain:

```markdown
# Server API

Documentation for the server-side API.
```

## Step 4: Build the site

From the project root:

```bash
fr-docs build
```

When no `--config` option is supplied, fr-docs looks for `config.json` in the current directory and then `docs/config.json`. You can also select a file explicitly:

```bash
fr-docs build --config docs/config.json
```

For deployed URLs and production asset optimization, use:

```bash
fr-docs build --production
```

The generated site is written to `docs/site/` by default.

## Step 5: Preview locally

```bash
cd docs/site
python -m http.server 8000
```

Open `http://localhost:8000` in your browser.

## Backward-compatible single-page configuration

The older nested-list sidebar format is still supported for a single documentation group:

```json
{
  "sidebar": [
    [
      "Getting started",
      [
        ["index", "Home"],
        ["quickstart", "Quickstart"]
      ]
    ]
  ]
}
```

It is treated as the `default` group. See [Configuration](config.json.md) for the full format and the behavior of unlisted Markdown files.
