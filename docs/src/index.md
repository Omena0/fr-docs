# Fr-docs

Fr-docs is a generic, configurable documentation builder. It converts Markdown source files into a searchable, optimized static HTML site.

## Quick Links

- [Installation](installation.md)
- [Quickstart](quickstart.md)
- [Configuration](config.json.md)
- [Showcase](showcase.md)

## Getting Started in 5 Minutes

1. Install fr-docs: c`pip install fr-docs`
2. Create `docs/config.json` with your project settings.
3. Add Markdown files to `docs/src/`.
4. Build the site: c`fr-docs build`
5. Deploy the generated `docs/site/` directory to your static host.

## Features

- **Multiple documentation groups**: Give server-side and client-side documentation independent sidebars and search indexes.
- **Config-driven navigation**: Define pages, sections, labels, and header links in `config.json`.
- **Search**: Search documentation pages, headings, content, source files, and symbols.
- **Code references**: Link to source files, line ranges, and symbols from Markdown.
- **Versioning**: Generate documentation versions from Git history and matching commit messages.
- **Optimized output**: Production builds can minify HTML and assets, inline critical CSS, and emit Zstandard-compressed indexes.
- **Git integration**: Generate metadata used for version history and source links.
- **Inline copy commands**: Prefix inline code with `c` to turn it into a copy-on-click command.

## Navigation

### Getting Started

- [Installation](installation.md) — install fr-docs.
- [Quickstart](quickstart.md) — create a documentation site with separate server and client groups.
- [Configuration](config.json.md) — configure navigation, source indexing, build options, and features.
- [Showcase](showcase.md) — see the supported Markdown and site features.
