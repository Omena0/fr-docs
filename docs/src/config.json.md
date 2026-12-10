# Configuration

Fr-docs reads settings from `config.json`. When `--config` is omitted, it checks `config.json` in the current working directory first, then `docs/config.json`. Paths such as `docs_dir` are resolved relative to the configuration file.

The configuration is merged with built-in defaults. The JSON schema does not mark any property as formally required, but setting `project_name` is recommended.

## General options

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `$schema` | string | — | JSON Schema URL used by editors for validation and completion. |
| `project_name` | string | `"Project Name"` | Project name shown in the site header and metadata. |
| `copyright_holder` | string | inferred | Copyright name. Defaults to `project_name` when set; otherwise fr-docs falls back to the parent directory name and emits a warning. |
| `project_url` | string | `""` | Link to the project's repository. |
| `site_url` | string | `""` | Canonical site URL. When set, production builds generate a sitemap. A trailing slash is added automatically. |
| `docs_dir` | string | `"."` | Documentation root, relative to the config file unless absolute. |
| `src_dir` | string | `"src"` | Markdown source directory, relative to `docs_dir`. |
| `out_dir` | string | `"site"` | Build output directory, relative to `docs_dir`. |
| `site_path_prefix` | string | `"/"` | URL path prefix used for production deployment, such as `"/my-project/"`. |
| `footer_text` | string | `""` | Custom footer HTML/text. When empty, fr-docs generates the copyright footer. |
| `header_links` | object or array | `{"Docs": "index.html"}` | Links shown in the top navigation. Use an object mapping labels to URLs, or an array of `{"name": "...", "href": "..."}` objects. |
| `custom_tags` | object or array | `{"ext": {...}}` | Custom inline tags such as `[ext]`. See the example below. |

## Pages and sidebars

The dictionary sidebar format supports multiple documentation groups. Each group receives its own sidebar and search index. This is useful when a project has separate server-side, client-side, or other API documentation.

```json
{
  "sidebar": {
    "server": {
      "Getting started": {
        "server": "Overview"
      },
      "API reference": {
        "server/auth": "Authentication",
        "server/users": "Users"
      }
    },
    "client": {
      "Getting started": {
        "client": "Overview"
      },
      "API reference": {
        "client/init": "Initialize",
        "client/connect": "Connect"
      }
    }
  }
}
```

The structure is:

- The top-level key (`server`, `client`) is the documentation-group name.
- Each key inside a group is a sidebar section heading.
- Each section maps a Markdown slug to its displayed label. The **key** is the slug; the **value** is the label.

With the default `src_dir`, the `server/auth` slug reads `docs/src/server/auth.md` and produces `server/auth.html`. Slugs are paths relative to `src_dir` and omit the `.md` extension.

Each Markdown slug must appear in only one group. Output paths are derived from slugs, not group names, so listing the same slug in multiple groups would make those builds target the same HTML file.

Use `header_links` to link to the landing page for each group. Fr-docs does not automatically create top-navigation links from the group names:

```json
{
  "header_links": {
    "Server API": "server.html",
    "Client API": "client.html"
  }
}
```

Any Markdown files under `src_dir` that are not listed in a sidebar are added to the `default` group automatically.

### Legacy single-page sidebar format

The previous nested-list format remains supported and is treated as one group named `default`:

```json
{
  "sidebar": [
    [
      "Getting started",
      [
        ["index", "Home"],
        ["installation", "Installation"]
      ]
    ],
    [
      "Usage",
      [
        ["build", "Build"]
      ]
    ]
  ]
}
```

## Source files and code references

`source_files` controls which project files are collected for code references and file/symbol search.

### Per-group format

```json
{
  "source_files": {
    "server": {
      "patterns": ["server/**/*.py"],
      "ignore": ["tests", "__pycache__"]
    },
    "client": {
      "patterns": ["client/**/*.ts"],
      "ignore": ["node_modules", "dist"]
    }
  }
}
```

The group names correspond to sidebar group names. The configured patterns are combined into one shared source-file collection; they do not create isolated source-code indexes for each documentation group. Patterns are glob expressions. `ignore` contains directory names to skip, not glob expressions. Hidden directories are skipped automatically.

If a group's `patterns` list is omitted or empty, fr-docs falls back to its built-in list of common source and documentation file extensions. Search directories default to the project parent, the source directory's parent, and the documentation directory.

### Legacy flat format

The previous flat shape is still supported for a single group. It uses `ignore_dirs` rather than `ignore`:

```json
{
  "source_files": {
    "search_dirs": ["parent", "src_parent", "docs"],
    "patterns": ["docs/src/*.md", "src/**/*.py"],
    "ignore_dirs": ["tests", "node_modules", "__pycache__"]
  }
}
```

## Build settings

```json
{
  "build": {
    "workers": 6,
    "minify_html": true,
    "optimize_html": true,
    "zstd_level": 22,
    "auto_update": true
  }
}
```

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `workers` | integer | `18` | Maximum number of worker threads used to build pages. |
| `minify_html` | boolean | `true` | Minify generated HTML during production builds. |
| `optimize_html` | boolean | `true` | Inline critical CSS during production builds. |
| `zstd_level` | integer | `22` | Zstandard compression level for generated indexes and metadata. |
| `auto_update` | boolean | `true` | Update the local fr-docs JavaScript, CSS, favicon, and fonts before building when those resources exist. |

A separate compressed search index is generated for each group, using the name `search_index_<group>.zst`. The legacy `search_index_filename` setting does not rename these per-group files.

## Versioning

Version options are extracted from Git commit messages that match `versioning.commit_message_pattern`.

```json
{
  "versioning": {
    "commit_message_pattern": "^\\s*([0-9]+[A-Za-z])\\s*[-:—–]\\s*(.+)",
    "live_label": "Live"
  }
}
```

The default pattern recognizes messages such as `4D - Improve authentication`. The version code is `4D`, and the remaining text becomes its label. Version controls are shown when the `features.versioning` feature is enabled.

## Features

Features can be enabled or disabled under `features`. The defaults are merged with your configuration, so omitted entries keep their built-in values.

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

The `search.include` switches control whether search indexes documentation pages, titles, headings, page content, source symbols, and source filenames. Search over documentation content is scoped to the current group; the source-file and symbol catalog is shared.

## Custom tags

Custom tags turn inline markers into badges and can tag sidebar section headings.

```json
{
  "custom_tags": {
    "ext": {
      "label": "Extensions",
      "display": "ext",
      "class": "ext-tag"
    }
  }
}
```

A list form is also accepted:

```json
{
  "custom_tags": [
    {
      "tag": "ext",
      "label": "Extensions",
      "display": "ext",
      "class": "ext-tag"
    }
  ]
}
```

## Complete example

```json
{
  "$schema": "https://raw.githubusercontent.com/Omena0/fr-docs/main/config.schema.json",
  "project_name": "My Project",
  "project_url": "https://github.com/your-org/my-project",
  "site_url": "https://docs.example.com/",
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
      "API": {
        "server/auth": "Authentication"
      }
    },
    "client": {
      "Getting started": {
        "client": "Overview"
      },
      "API": {
        "client/init": "Initialize"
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
