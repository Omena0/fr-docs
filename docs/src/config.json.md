# Configuration

Fr-docs is configured via a `config.json` file in your project root.

## Required Fields

| Field | Type | Description |
| ----- | ---- | ----------- |
| `project_name` | string | Display name for the project |

## Optional Fields

| Field | Type | Default | Description |
| ------- | ------ | --------- | ------------- |
| `project_url` | string | `""` | Link to project repository |
| `site_url` | string | `""` | Canonical site URL (used for sitemap.xml, must end with `/`) |
| `site_path_prefix` | string | `"/"` | Base URL path for deployment (e.g. `"/fr-docs"`) |
| `docs_dir` | string | `"."` | Root directory for docs |
| `src_dir` | string | `"src"` | Source markdown directory (relative to docs_dir) |
| `out_dir` | string | `"site"` | Output directory (relative to docs_dir) |
| `footer_text` | string | `""` | Custom footer text |
| `header_links` | object/array | `{"Docs": "index.html"}` | Header navigation links |
| `custom_tags` | object/array | `{"ext": {...}}` | Custom tag markers (e.g. `[ext]`) |
| `source_files` | object | see below | Source code files for code reference search |

## Pages & Sidebar (multi-page)

Fr-docs supports multiple documentation "pages" — each page has its own sidebar
sections and its own search index. This lets you separate, for example,
server-side API docs from client-side API docs.

### Sidebar format (dict)

```json
{
  "sidebar": {
    "server": {
      "API Reference": {
        "auth": "Authentication",
        "users": "Users",
        "entities": "Entities"
      },
      "Getting Started": {
        "index": "Home",
        "installation": "Installation"
      }
    },
    "client": {
      "Client API": {
        "init": "Initialize",
        "connect": "Connect"
      }
    }
  }
}
```

Each top-level key is a page name (`"server"`, `"client"`). Each page has an
object of sections, mapping a section header to `{entry_name: "file_path"}` pairs.
The `file_path` value is used as the display label and maps to
`docs/src/<file_path>.md`.

### Sidebar format (list — backward compatible)

The old nested-list format still works for a single page:

```json
{
  "sidebar": [
    ["Category Name", [
      ["page_slug", "Display Title"],
      ["another_page", "Another Title"]
    ]]
  ]
}
```

This is treated as the `"default"` page.

## Source files (per-page)

```json
{
  "source_files": {
    "server": {
      "patterns": ["docs/src/*.md", "server/*.py"],
      "ignore": ["**/tests/**"]
    },
    "client": {
      "patterns": ["client/**/*.ts"],
      "ignore": ["**/node_modules/**"]
    }
  }
}
```

Each page name maps to `{"patterns": [...], "ignore": [...]}`. If omitted, the
old flat format (`{"patterns": [...], "ignore_dirs": [...]}`) is still supported
and treated as the `"default"` page.

## Build Settings

```json
{
  "build": {
    "workers": 4,
    "minify_html": true,
    "optimize_html": true,
    "zstd_level": 22,
    "search_index_filename": "search_index.zst",
    "git_meta_filename": "git_meta.json",
    "auto_update": true
  }
}
```

## Versioning

```json
{
  "versioning": {
    "commit_message_pattern": "^\\s*([0-9]+[A-Za-z])\\s*[-:—–]\\s*(.+)",
    "live_label": "Live"
  }
}
```

## Features

```json
{
  "features": {
    "backlinks": false,
    "related": false,
    "auto_link": true,
    "versioning": false,
    "search": {
      "enabled": true,
      "include": {
        "pages": true,
        "titles": true,
        "headings": true,
        "content": true,
        "symbols": true,
        "files": true
      }
    },
    "code_references": true,
    "link_preview": true,
    "code_highlighting": true,
    "blockquotes": true,
    "ext_tags": true,
    "inline_copy": true
  }
}
```

## Example

```json
{
  "$schema": "https://raw.githubusercontent.com/Omena0/fr-docs/main/config.schema.json",
  "project_name": "My Project",
  "site_url": "https://docs.example.com/",
  "sidebar": {
    "default": {
      "Getting started": {
        "index": "Home",
        "installation": "Installation"
      }
    }
  },
  "source_files": {
    "default": {
      "patterns": ["docs/src/*.md", "docs/*.py"],
      "ignore": []
    }
  }
}
```
