"""Search index building for fr-docs."""

import re
from pathlib import Path

from .config_accessors import feature_enabled
from .frontmatter import parse_frontmatter
from .slug import normalize_slug, slug_output_name
from .utils import output_href

# Symbol extraction patterns for various languages
# Use [^\S\n]* instead of \s* after ^ to avoid matching newlines
# (which would cause incorrect line numbers when there are blank lines)
HWS = r"[^\S\n]*"  # Horizontal whitespace only (space, tab, not newline)

SYMBOL_PATTERNS = {
    "python": [
        (re.compile(rf"^{HWS}def\s+(\w+)", re.MULTILINE), "function"),
        (re.compile(rf"^{HWS}class\s+(\w+)", re.MULTILINE), "class"),
        (re.compile(rf"^{HWS}async\s+def\s+(\w+)", re.MULTILINE), "function"),
        (
            re.compile(rf"^{HWS}@(\w+){HWS}\n{HWS}def\s+(\w+)", re.MULTILINE),
            "decorator_function",
        ),
    ],
    "javascript": [
        (
            re.compile(
                rf"^{HWS}(?:export\s+)?(?:async\s+)?function\s+(\w+)", re.MULTILINE
            ),
            "function",
        ),
        (
            re.compile(
                rf"^{HWS}(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>",
                re.MULTILINE,
            ),
            "function",
        ),
        (re.compile(rf"^{HWS}class\s+(\w+)", re.MULTILINE), "class"),
        (re.compile(rf"^{HWS}(?:export\s+)?const\s+(\w+)\s*=", re.MULTILINE), "variable"),
    ],
    "typescript": [
        (
            re.compile(
                rf"^{HWS}(?:export\s+)?(?:async\s+)?function\s+(\w+)", re.MULTILINE
            ),
            "function",
        ),
        (
            re.compile(
                rf"^{HWS}(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>",
                re.MULTILINE,
            ),
            "function",
        ),
        (re.compile(rf"^{HWS}class\s+(\w+)", re.MULTILINE), "class"),
        (re.compile(rf"^{HWS}interface\s+(\w+)", re.MULTILINE), "interface"),
        (re.compile(rf"^{HWS}type\s+(\w+)", re.MULTILINE), "type"),
        (re.compile(rf"^{HWS}enum\s+(\w+)", re.MULTILINE), "enum"),
    ],
    "rust": [
        (
            re.compile(rf"^{HWS}(?:pub\s+)?(?:async\s+)?fn\s+(\w+)", re.MULTILINE),
            "function",
        ),
        (re.compile(rf"^{HWS}(?:pub\s+)?struct\s+(\w+)", re.MULTILINE), "struct"),
        (re.compile(rf"^{HWS}(?:pub\s+)?enum\s+(\w+)", re.MULTILINE), "enum"),
        (re.compile(rf"^{HWS}(?:pub\s+)?trait\s+(\w+)", re.MULTILINE), "trait"),
        (re.compile(rf"^{HWS}(?:pub\s+)?mod\s+(\w+)", re.MULTILINE), "module"),
        (re.compile(rf"^{HWS}(?:pub\s+)?const\s+(\w+)", re.MULTILINE), "const"),
        (re.compile(rf"^{HWS}(?:pub\s+)?static\s+(\w+)", re.MULTILINE), "static"),
    ],
    "go": [
        (re.compile(rf"^{HWS}func\s+(?:\([^)]*\)\s+)?(\w+)", re.MULTILINE), "function"),
        (re.compile(rf"^{HWS}type\s+(\w+)\s+struct", re.MULTILINE), "struct"),
        (re.compile(rf"^{HWS}type\s+(\w+)\s+interface", re.MULTILINE), "interface"),
        (re.compile(rf"^{HWS}const\s+(\w+)", re.MULTILINE), "const"),
        (re.compile(rf"^{HWS}var\s+(\w+)", re.MULTILINE), "variable"),
    ],
    "java": [
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected)?\s*(?:static\s+)?(?:final\s+)?\w+\s+(\w+)\s*\(",
                re.MULTILINE,
            ),
            "method",
        ),
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected)?\s*class\s+(\w+)", re.MULTILINE
            ),
            "class",
        ),
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected)?\s*interface\s+(\w+)", re.MULTILINE
            ),
            "interface",
        ),
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected)?\s*enum\s+(\w+)", re.MULTILINE
            ),
            "enum",
        ),
    ],
    "c": [
        (
            re.compile(rf"^{HWS}(?:static\s+)?\w+\s+(\w+)\s*\([^)]*\)\s*{{", re.MULTILINE),
            "function",
        ),
        (re.compile(rf"^{HWS}struct\s+(\w+)", re.MULTILINE), "struct"),
        (re.compile(rf"^{HWS}enum\s+(\w+)", re.MULTILINE), "enum"),
    ],
    "cpp": [
        (
            re.compile(rf"^{HWS}(?:static\s+)?\w+\s+(\w+)\s*\([^)]*\)\s*{{", re.MULTILINE),
            "function",
        ),
        (re.compile(rf"^{HWS}class\s+(\w+)", re.MULTILINE), "class"),
        (re.compile(rf"^{HWS}struct\s+(\w+)", re.MULTILINE), "struct"),
        (re.compile(rf"^{HWS}enum\s+(\w+)", re.MULTILINE), "enum"),
        (re.compile(rf"^{HWS}namespace\s+(\w+)", re.MULTILINE), "namespace"),
    ],
    "csharp": [
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected|internal)?\s*(?:static\s+)?\w+\s+(\w+)\s*\(",
                re.MULTILINE,
            ),
            "method",
        ),
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected|internal)?\s*class\s+(\w+)",
                re.MULTILINE,
            ),
            "class",
        ),
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected|internal)?\s*interface\s+(\w+)",
                re.MULTILINE,
            ),
            "interface",
        ),
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected|internal)?\s*enum\s+(\w+)",
                re.MULTILINE,
            ),
            "enum",
        ),
        (
            re.compile(
                rf"^{HWS}(?:public|private|protected|internal)?\s*struct\s+(\w+)",
                re.MULTILINE,
            ),
            "struct",
        ),
    ],
}


def get_language_from_path(file_path):
    """Determine language from file extension.\n
        :param file_path: Path to the file
        :type file_path: str
        :return: Language name or None
        :rtype: str | None
    """
    ext = file_path.split(".").pop().lower()
    lang_map = {
        "py": "python",
        "js": "javascript",
        "jsx": "javascript",
        "mjs": "javascript",
        "cjs": "javascript",
        "ts": "typescript",
        "tsx": "typescript",
        "rs": "rust",
        "go": "go",
        "java": "java",
        "c": "c",
        "h": "c",
        "cpp": "cpp",
        "cc": "cpp",
        "cxx": "cpp",
        "hpp": "cpp",
        "hxx": "cpp",
        "cs": "csharp",
    }
    return lang_map.get(ext)


def extract_symbols_from_content(content, language):
    """Extract symbols (functions, classes, etc.) from source code content.\n
        :param content: Source code content
        :type content: str
        :param language: Programming language
        :type language: str
        :return: List of symbol dictionaries
        :rtype: list[dict]
    """
    if not language or language not in SYMBOL_PATTERNS:
        return []

    symbols = []
    lines = content.split("\n")
    patterns = SYMBOL_PATTERNS[language]

    for pattern, symbol_type in patterns:
        for match in pattern.finditer(content):
            # Get the matched group - usually group 1 is the name
            if match.lastindex and match.lastindex >= 1:
                name = match.group(1)
            else:
                name = match.group(0)

            # Get line number
            line_num = content[: match.start()].count("\n") + 1

            # Get context (the line itself)
            context = lines[line_num - 1].strip() if line_num <= len(lines) else ""

            # Compute end_line for functions/methods to enable full function highlighting
            end_line = None
            if symbol_type in ("function", "method", "decorator_function") and language == "python":
                # Find function end by indentation
                indent_match = re.match(r"^[^\S\n]*", lines[line_num - 1])
                indent = len(indent_match[0]) if indent_match else 0
                end_line = line_num

                for i in range(line_num, len(lines)):
                    if lines[i].strip():
                        indent_match = re.match(r"^[^\S\n]*", lines[i])
                        line_indent = len(indent_match[0]) if indent_match else 0
                        if line_indent <= indent:
                            end_line = i
                            break

                    end_line = i + 1

            symbols.append(
                {
                    "name": name,
                    "type": symbol_type,
                    "line": line_num,
                    "end_line": end_line,
                    "context": context[:200],  # Limit context length
                }
            )

    return symbols


def build_symbol_index(source_files, config):
    """Build a search index of symbols from source files.\n
        :param source_files: Dictionary of file path to content
        :type source_files: dict[str, str]
        :param config: Configuration dictionary
        :type config: dict
        :return: List of symbol index entries
        :rtype: list[dict]
    """
    symbol_index = []

    if not feature_enabled(config, "search"):
        return symbol_index

    for file_path, content in source_files.items():
        language = get_language_from_path(file_path)
        if not language:
            continue

        symbols = extract_symbols_from_content(content, language)

        symbol_index.extend(
            {
                "file": file_path,
                "name": symbol["name"],
                "type": symbol["type"],
                "line": symbol["line"],
                "end_line": symbol["end_line"],
                "context": symbol["context"],
                "language": language,
            }
            for symbol in symbols
        )
    return symbol_index


def _parse_search_sections(body_md):
    """Extract searchable text sections from markdown body.\n
        :param body_md: Markdown body text
        :type body_md: str
        :return: List of section dictionaries
        :rtype: list[dict]
    """
    title = None
    current_heading = title

    sections = []
    in_table = False

    table_first_cols = []
    table_header_seen = False

    for line in body_md.split("\n"):
        stripped = line.strip()

        if stripped.startswith("|") and "|" in stripped[1:]:
            if re.match(r"^\|[\s\-:|]+\|$", stripped):
                table_header_seen = True
                continue

            if not in_table:
                in_table = True
                table_header_seen = False
                continue

            if not table_header_seen:
                continue

            if (cols := [c.strip() for c in stripped.strip("|").split("|")]) and (
                col := re.sub(r"[`*\[\]()]", "", cols[0]).strip()
            ):
                table_first_cols.append(col)

            continue

        if in_table and table_first_cols:
            sections.append(
                {
                    "heading": current_heading,
                    "text": ", ".join(table_first_cols),
                }
            )
            table_first_cols = []

        in_table = False
        table_header_seen = False

        if stripped.startswith("#"):
            current_heading = stripped.lstrip("#").strip()

        elif (
            stripped
            and not stripped.startswith("```")
            and not stripped.startswith("---")
            and (clean := re.sub(r"[`*\[\]()]", "", stripped))
        ):
            sections.append({"heading": current_heading, "text": clean})

    if table_first_cols:
        sections.append(
            {"heading": current_heading, "text": ", ".join(table_first_cols)}
        )

    return sections


def _extract_links(body_md):
    """Extract all markdown links from body.\n
        :param body_md: Markdown body text
        :type body_md: str
        :return: List of link targets
        :rtype: list[str]
    """
    links = []
    # Match [text](url) but not images ![text](url)
    link_pattern = re.compile(r"(?<!\!)\[([^\]]+)\]\(([^)]+)\)")
    for match in link_pattern.finditer(body_md):
        target = match.group(2).strip()
        # Only consider internal .md links
        if target.endswith(".md") or (
            not target.startswith("http")
            and not target.startswith("mailto:")
            and not target.startswith("#")
            and ":" not in target
        ):
            # Remove .md extension
            target = target.replace(".md", "").replace(".html", "")
            links.append(target)
    return links


def _resolve_link(link, current_slug, slug_to_source, search_index):
    """Resolve a link to a target slug.\n
        :param link: Link target
        :type link: str
        :param current_slug: Current page slug
        :type current_slug: str
        :param slug_to_source: Mapping of slug to index
        :type slug_to_source: dict[str, int]
        :param search_index: Search index list
        :type search_index: list[dict]
        :return: Resolved slug or None
        :rtype: str | None
    """
    # Try direct match
    if link in slug_to_source:
        return search_index[slug_to_source[link]]["slug"]
    # Try normalized
    norm = normalize_slug(link)
    if norm in slug_to_source:
        return search_index[slug_to_source[norm]]["slug"]
    # Try relative to current page
    if current_slug:
        base_dir = current_slug.rsplit("/", 1)[0] if "/" in current_slug else ""
        if base_dir:
            rel_link = normalize_slug(f"{base_dir}/{link}")
            if rel_link in slug_to_source:
                return search_index[slug_to_source[rel_link]]["slug"]
    return None


def _compute_backlinks_and_related(search_index, config) -> None:
    """Compute backlinks and related pages for each page.\n
        :param search_index: Search index list
        :type search_index: list[dict]
        :param config: Configuration dictionary
        :type config: dict
    """
    # Build a map of page slugs to their index
    {item["slug"]: i for i, item in enumerate(search_index)}
    slug_to_source = {item["source_slug"]: i for i, item in enumerate(search_index)}

    # First pass: collect all links from each page
    page_links = {}  # slug -> set of target slugs
    for item in search_index:
        src = Path(config["_src_dir"], f"{item['source_slug']}.md")

        if src.exists():
            raw = src.read_text(encoding="utf-8")

            _, body_md = parse_frontmatter(raw)

            links = _extract_links(body_md)

            # Resolve links to actual slugs
            resolved = set()
            for link in links:
                if resolved_slug := _resolve_link(
                    link,
                    item["source_slug"],
                    slug_to_source,
                    search_index,
                ):
                    resolved.add(resolved_slug)

            page_links[item["slug"]] = resolved

    # Compute backlinks (reverse links)
    backlinks: dict[str, set[str]] = {item["slug"]: set() for item in search_index}
    for source_slug, targets in page_links.items():
        for target_slug in targets:
            backlinks[target_slug].add(source_slug)

    # Compute related pages (simple: pages that share links or are linked together)
    related: dict[str, set[str]] = {item["slug"]: set() for item in search_index}
    for item in search_index:
        # Pages that link to the same targets
        source_links = page_links.get(item["slug"], set())

        for other_item in search_index:
            if other_item["slug"] == item["slug"]:
                continue

            other_links = page_links.get(other_item["slug"], set())

            # If they share at least one link target, they're related
            if source_links & other_links:
                related[item["slug"]].add(other_item["slug"])

            # If they link to each other, they're related
            if item["slug"] in other_links or other_item["slug"] in source_links:
                related[item["slug"]].add(other_item["slug"])

    # Convert to sorted lists and add to search index
    for item in search_index:
        slug = item["slug"]
        bl = sorted(backlinks.get(slug, []))
        rel = sorted(related.get(slug, []))

        # Limit to reasonable numbers
        item["backlinks"] = bl[:50]
        item["related"] = rel[:12]


def search_include_config(config):
    """Get search include configuration.\n
        :param config: Configuration dictionary
        :type config: dict
        :return: Dictionary of search include options
        :rtype: dict[str, bool]
    """
    defaults = {
        "pages": True,
        "titles": True,
        "headings": True,
        "content": True,
        "symbols": True,
        "files": True,
    }
    value = config.get("features", {}).get("search", True)
    if isinstance(value, dict):
        value = value.get("include", value)
    if isinstance(value, dict):
        return {key: bool(value.get(key, default)) for key, default in defaults.items()}
    if isinstance(value, list):
        return {key: key in value for key in defaults}
    return defaults


def build_search_index_for_page(slugs, config, page_name="default"):
    """Build the search index from markdown sources for a specific page.

    Only includes entries for the given slugs. Does not modify config
    globals (search_map, symbol_index) — those are built globally.

    :param slugs: List of page slugs for this page
    :type slugs: list[str]
    :param config: Configuration dictionary
    :type config: dict
    :param page_name: Name of the page
    :type page_name: str
    :return: Search index list for this page
    :rtype: list[dict]
    """
    search_index = []

    for slug in slugs:
        src = Path(config["_src_dir"], f"{slug}.md")

        if src.exists():
            raw = src.read_text(encoding="utf-8")

            meta, body_md = parse_frontmatter(raw)

            title = meta.get("title", slug.capitalize())
            sections = _parse_search_sections(body_md)

            page_key = normalize_slug(slug)
            url = output_href(slug_output_name(slug, config), config)
            search_index.append(
                {
                    "slug": page_key,
                    "source_slug": normalize_slug(slug),
                    "title": title,
                    "url": url,
                    "sections": sections,
                    "page": page_name,
                }
            )

    # Compute backlinks and related if enabled
    if feature_enabled(config, "backlinks") or feature_enabled(config, "related"):
        _compute_backlinks_and_related(search_index, config)
    else:
        for item in search_index:
            item["backlinks"] = []
            item["related"] = []

    return search_index


def build_all_page_search_indexes(page_slugs, config):
    """Build search indexes for all pages.

    :param page_slugs: {page_name: [slugs]} mapping
    :type page_slugs: dict[str, list[str]]
    :param config: Configuration dictionary
    :type config: dict
    :return: {page_name: search_index} mapping
    :rtype: dict[str, list[dict]]
    """
    result = {}
    for page_name, slugs in page_slugs.items():
        result[page_name] = build_search_index_for_page(slugs, config, page_name)
    return result


def build_search_index(slugs, config):
    """Build the search index from markdown sources.

    :param slugs: List of page slugs
    :type slugs: list[str]
    :param config: Configuration dictionary
    :type config: dict
    :return: Search index list
    :rtype: list[dict]
    """
    search_index = []

    for slug in slugs:
        src = Path(config["_src_dir"], f"{slug}.md")

        if src.exists():
            raw = src.read_text(encoding="utf-8")

            meta, body_md = parse_frontmatter(raw)

            title = meta.get("title", slug.capitalize())
            sections = _parse_search_sections(body_md)

            page_key = normalize_slug(slug)
            url = output_href(slug_output_name(slug, config), config)
            search_index.append(
                {
                    "slug": page_key,
                    "source_slug": normalize_slug(slug),
                    "title": title,
                    "url": url,
                    "sections": sections,
                }
            )

    config["search_map"] = {}
    for item in search_index:
        title = item.get("title") or ""
        source_slug = item.get("source_slug") or item.get("slug")
        if not title or not source_slug:
            continue

        cleaned = re.sub(r"\[ext\]", "", title)
        cleaned = re.sub(r"[`*()]+", "", cleaned).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)

        config["search_map"][cleaned] = f"{source_slug}.md"
        if title != cleaned:
            config["search_map"][title] = f"{source_slug}.md"

    # Build symbol index from source files if code_references is enabled
    if (
        feature_enabled(config, "code_references")
        or search_include_config(config)["symbols"]
    ) and config.get("_source_files"):
        symbol_index = build_symbol_index(config["_source_files"], config)
        config["_symbol_index"] = symbol_index

        # Add symbols to search_map for auto-linking
        for symbol in symbol_index:
            config["search_map"][symbol["name"]] = f"#{symbol['file']}:{symbol['line']}"

    # Compute backlinks and related if enabled
    if feature_enabled(config, "backlinks") or feature_enabled(config, "related"):
        _compute_backlinks_and_related(search_index, config)
    else:
        # Ensure fields exist but empty
        for item in search_index:
            item["backlinks"] = []
            item["related"] = []

    return search_index
