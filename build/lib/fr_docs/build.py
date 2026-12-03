#!/usr/bin/env python3
"""
Build script for the fr-docs documentation site.
Converts Markdown source files into a static HTML site using configuration.
"""

import argparse
import base64
import concurrent.futures
import contextlib
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import xxhash
import zstandard

from .config import load_config
from .config_accessors import (
    feature_enabled,
    out_dir,
    page_sidebars,
    project_name,
    site_url,
    workers,
    zstd_level,
)
from .config_accessors import (
    src_dir as config_src_dir,
)
from .git import build_version_options, collect_git_metadata
from .html_pipeline import build_page, minify_all_pages, optimize_all_pages
from .search import (
    build_all_page_search_indexes,
    search_include_config,
)
from .slug import (
    build_slug_page_keys,
    page_slugs_from_sidebars,
    slug_output_name,
)
from .syntax import highlight_source_lines
from .utils import canonical_url, normalized_site_prefix


def _compute_hash(data: str) -> str:
    """Compute xxhash hash of string data."""
    return xxhash.xxh3_128_hexdigest(data.encode())


def _best_zstd_level(raw: bytes, configured: int) -> int:
    """Pick the zstd compression level that minimizes compressed size.

    Scans levels 1..configured and returns the one producing the smallest
    output, breaking ties toward the lower level so decompression stays
    fast. Level 22 is very slow and rarely beats lower levels on real
    payloads, so this avoids paying for it when it doesn't help.
    """
    if len(raw) < 1024:
        return min(configured, 19)

    best_level, best_size = 1, len(zstandard.ZstdCompressor(level=1, threads=16).compress(raw))
    for level in range(2, configured + 1):
        size = len(zstandard.ZstdCompressor(level=level, threads=16).compress(raw))
        if size < best_size:
            best_level, best_size = level, size
    return best_level


def _script_version_hash(script_path):
    """Return (version, sha1_hex) for a script.js file.

    Looks for a ``// version: <n>`` comment on the first line. If no version
    is found, returns (0, sha1_of_content).
    """
    try:
        text = script_path.read_text(encoding="utf-8")
    except OSError:
        return 0, ""
    first_line = text.split("\n", 1)[0].strip()
    m = re.match(r"//\s*version:\s*(\d+)", first_line)
    version = int(m.group(1)) if m else 0
    return version, xxhash.xxh3_128_hexdigest(text.encode("utf-8"))


def _git_script_versions(repo_root, script_rel_path):
    """Return a list of (version, sha1) for every historical version of the
    script found in the git tree.

    The script's own ``// version: <n>`` comment is the source of truth;
    if a blob in git history has no version comment, its sha1 is still
    recorded so we can detect whether the local file matches a known
    historical version.
    """
    versions = []
    seen_blobs = set()
    try:
        out = subprocess.check_output(
            ["git", "log", "--all", "--pretty=format:%H", "--", script_rel_path],
            cwd=repo_root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (subprocess.CalledProcessError, OSError):
        return versions

    for commit in out.splitlines():
        commit = commit.strip()
        if not commit:
            continue
        try:
            blob = subprocess.check_output(
                ["git", "rev-parse", f"{commit}:{script_rel_path}"],
                cwd=repo_root,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        except (subprocess.CalledProcessError, OSError):
            continue
        if not blob or blob in seen_blobs:
            continue
        seen_blobs.add(blob)
        try:
            content = subprocess.check_output(
                ["git", "show", blob],
                cwd=repo_root,
                stderr=subprocess.DEVNULL,
            ).decode("utf-8", errors="replace")
        except (subprocess.CalledProcessError, OSError):
            continue
        first_line = content.split("\n", 1)[0].strip()
        m = re.match(r"//\s*version:\s*(\d+)", first_line)
        ver = int(m.group(1)) if m else 0
        h = xxhash.xxh3_128_hexdigest(content.encode("utf-8"))
        versions.append((ver, h))

    return versions


def _resolve_script_version(repo_root, script_rel_path, local_path):
    """Resolve the version and content to use for script.js.

    Returns (version, content_text) where content_text is the script to write
    to the output directory. If the local script has no version comment but
    its hash matches a known historical version, the historical version
    number is used. If the remote (repo HEAD) has a higher version, the
    remote content is used instead.
    """
    local_version, local_hash = _script_version_hash(local_path)
    remote_version, _remote_hash = _script_version_hash(
        Path(repo_root, script_rel_path)
    )

    # If local has no version but matches a known historical blob, adopt
    # that version number so future comparisons work.
    if local_version == 0:
        hist = _git_script_versions(repo_root, script_rel_path)
        for ver, h in hist:
            if h == local_hash and ver > 0:
                local_version = ver
                break

    # If remote is newer, use remote content.
    if remote_version > local_version:
        try:
            content = Path(repo_root, script_rel_path).read_text(encoding="utf-8")
            return remote_version, content
        except OSError:
            pass

    # Otherwise use local content.
    try:
        content = local_path.read_text(encoding="utf-8")
    except OSError:
        content = ""
    return local_version, content


def _write_script_js(out_path, version, content):
    """Write script.js with a ``// version: <n>`` first line."""
    if not content:
        return
    first_line = content.split("\n", 1)[0].strip()
    if re.match(r"//\s*version:\s*\d+", first_line):
        out_path.write_text(content, encoding="utf-8")
    else:
        out_path.write_text(f"// version: {version}\n{content}", encoding="utf-8")


def _minify_static_asset(config, src: Path, dst: Path, name: str) -> None:
    """Minify a static asset in-place (JS via terser, CSS via html-minifier).

    Falls back to a plain copy if the minifier is unavailable. CSS is minified
    by wrapping it in a `<style>` tag (html-minifier-next only processes CSS
    embedded in HTML) and stripping the wrapper afterwards.
    """
    repo_root = Path(config["_docs_dir"]).resolve().parent
    node_modules = repo_root / "node_modules"

    if name.endswith(".js"):
        terser_bin = node_modules / ".bin" / "terser"
        cmd = [
            str(terser_bin) if terser_bin.exists() else "npx",
            "" if terser_bin.exists() else "--yes",
            *([] if terser_bin.exists() else ["terser"]),
            str(src),
            "--compress",
            "warnings=false",
            "--mangle",
            "--output",
            str(dst),
        ]
        cmd = [c for c in cmd if c]
        result = subprocess.run(
            cmd, capture_output=True, text=True, check=False, cwd=str(repo_root)
        )
        if result.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
            print(f"  ! minify failed for {name}, copying raw: {result.stderr[-300:]}")
            shutil.copyfile(src, dst)
        return

    # CSS: html-minifier-next only minifies CSS embedded in HTML, so wrap the
    # stylesheet in a <style> tag, minify, then strip the wrapper.
    minifier_bin = node_modules / ".bin" / "html-minifier-next"
    raw_css = src.read_text(encoding="utf-8")
    wrapped = f"<style>{raw_css}</style>"
    wrapper = Path(tempfile.mkstemp(suffix=".html")[1])
    min_out = Path(tempfile.mkstemp(suffix=".html")[1])
    try:
        wrapper.write_text(wrapped, encoding="utf-8")
        cmd = [
            str(minifier_bin) if minifier_bin.exists() else "npx",
            "" if minifier_bin.exists() else "--yes",
            *("" if minifier_bin.exists() else ["html-minifier-next"]),
            "--minify-css=true",
            "--remove-comments",
            "--output",
            str(min_out),
            str(wrapper),
        ]
        cmd = [c for c in cmd if c]
        result = subprocess.run(
            cmd, capture_output=True, text=True, check=False, cwd=str(repo_root)
        )
        if result.returncode == 0 and min_out.exists():
            out = min_out.read_text(encoding="utf-8")
            if m := re.search(r"<style>([\s\S]*)</style>", out):
                dst.write_text(m[1], encoding="utf-8")
                return
        print(f"  ! minify failed for {name}, copying raw: {result.stderr[-300:]}")
    finally:
        with contextlib.suppress(OSError):
            wrapper.unlink()
        with contextlib.suppress(OSError):
            min_out.unlink()
    shutil.copyfile(src, dst)


class BuildCache:
    """Manage caching of build data to avoid unnecessary regeneration."""

    def __init__(self, cache_path: str) -> None:
        self.cache_path = Path(cache_path)
        self.cache = self._load_cache()

    def _load_cache(self) -> dict:
        """Load the build cache from disk."""
        if not self.cache_path.exists():
            return {}
        try:
            with self.cache_path.open() as f:
                return json.load(f)
        except json.JSONDecodeError, OSError:
            return {}

    def _save_cache(self) -> None:
        """Save the build cache to disk."""
        with self.cache_path.open("w") as f:
            json.dump(self.cache, f, separators=(",", ":"))

    def needs_regeneration(self, key: str, current_hash: str) -> bool:
        """Check if data needs regeneration based on hash."""
        cached_hash = self.cache.get(key)
        return True if cached_hash is None else cached_hash != current_hash

    def update_cache(self, key: str, new_hash: str) -> None:
        """Update cache with new hash."""
        self.cache[key] = new_hash
        self._save_cache()

    def get_cached_path(self, filename: str, out_dir: str) -> Path:
        """Get the path to cached .zst file."""
        return Path(out_dir) / f"{filename}.zst"


def _write_zstd_json(config, filename, value):
    raw = json.dumps(value, separators=(",", ":")).encode("utf-8")
    raw_hash = _compute_hash(raw.decode("utf-8"))
    cache = BuildCache(str(Path(config["_out_dir"]) / ".build_cache.json"))

    if not cache.needs_regeneration(filename, raw_hash):
        src = cache.get_cached_path(filename, config["_out_dir"])
        if src.exists():
            return len(raw), src.stat().st_size

    compressed = zstandard.ZstdCompressor(
        level=_best_zstd_level(raw, zstd_level(config)), threads=16
    ).compress(raw)
    path = Path(config["_out_dir"]) / filename
    path.write_bytes(compressed)
    cache.update_cache(filename, raw_hash)
    return len(raw), len(compressed)


def _should_skip_file(rel_path, ignore_dirs, seen_paths):
    """Check if a file should be skipped based on hidden dirs, ignore dirs, or duplicates."""
    rel_parts = rel_path.parts
    if any(p.startswith(".") for p in rel_parts):
        return True
    if any(p in ignore_dirs for p in rel_parts):
        return True
    rel_str = str(rel_path)
    return rel_str in seen_paths


def _process_pattern(pattern, search_dir, ignore_dirs, seen_paths, source_files):
    """Process a single glob pattern within a search directory."""
    for match in glob.glob(str(search_dir / pattern), recursive=True):
        file_path = Path(match)
        if not file_path.is_file():
            continue

        try:
            rel_path = file_path.relative_to(search_dir)
        except ValueError:
            continue

        if _should_skip_file(rel_path, ignore_dirs, seen_paths):
            continue

        seen_paths.add(str(rel_path))
        with contextlib.suppress(OSError, UnicodeDecodeError):
            source_files[str(rel_path)] = file_path.read_text(encoding="utf-8")


def collect_source_files(config) -> dict:
    """Collect source code files for code reference feature using glob patterns.

    Supports both the new per-page source_files format::

        {"page_name": {"patterns": [...], "ignore": [...]}}

    and the old flat format (single page, backward compatible)::

        {"patterns": [...], "ignore_dirs": [...]}

    When per-page format is used, patterns from all pages are aggregated.
    """
    source_files: dict = {}
    docs_path = Path(config["_docs_dir"])
    src_dir_path = Path(config["_src_dir"])
    source_config = config.get("source_files", {})

    # Normalize to a list of (page_name, {patterns, ignore}) entries.
    if isinstance(source_config, dict) and (
        "patterns" in source_config
        or "search_dirs" in source_config
        or "ignore_dirs" in source_config
    ):
        # Old flat format — single page
        page_configs: list[tuple[str, dict]] = [
            ("default", source_config),
        ]
    elif isinstance(source_config, dict):
        # New per-page format
        page_configs = [
            (page_name, pc if isinstance(pc, dict) else {})
            for page_name, pc in source_config.items()
        ]
    else:
        page_configs = [("default", {})]

    seen_paths: set[str] = set()
    for _page_name, page_cfg in page_configs:
        patterns = page_cfg.get("patterns", [])
        ignore_dirs = set(page_cfg.get("ignore", []))

        # Resolve search directories
        search_dirs_raw = page_cfg.get("search_dirs", ["parent", "src_parent", "docs"])
        search_dirs = []
        for sd in search_dirs_raw:
            if sd == "parent":
                search_dirs.append(docs_path.parent)
            elif sd == "src_parent":
                search_dirs.append(src_dir_path.parent)
            elif sd == "docs":
                search_dirs.append(docs_path)
            elif Path(sd).exists():
                search_dirs.append(Path(sd))

        if not patterns:
            patterns = [
                "**/*.py",
                "**/*.js",
                "**/*.ts",
                "**/*.tsx",
                "**/*.jsx",
                "**/*.java",
                "**/*.cpp",
                "**/*.c",
                "**/*.h",
                "**/*.hpp",
                "**/*.rs",
                "**/*.go",
                "**/*.rb",
                "**/*.php",
                "**/*.cs",
                "**/*.kt",
                "**/*.swift",
                "**/*.scala",
                "**/*.clj",
                "**/*.hs",
                "**/*.ml",
                "**/*.fs",
                "**/*.vim",
                "**/*.sh",
                "**/*.bash",
                "**/*.zsh",
                "**/*.fish",
                "**/*.ps1",
                "**/*.bat",
                "**/*.cmd",
                "**/*.sql",
                "**/*.html",
                "**/*.htm",
                "**/*.xml",
                "**/*.json",
                "**/*.yaml",
                "**/*.yml",
                "**/*.toml",
                "**/*.ini",
                "**/*.cfg",
                "**/*.conf",
                "**/*.md",
                "**/*.txt",
                "**/*.rst",
                "**/*.css",
                "**/*.scss",
                "**/*.sass",
                "**/*.less",
                "**/*.styl",
                "**/*.vue",
                "**/*.svelte",
                "**/*.astro",
                "**/*.mdx",
            ]

        for search_dir in search_dirs:
            if not search_dir.exists():
                continue
            for pattern in patterns:
                _process_pattern(
                    pattern, search_dir, ignore_dirs, seen_paths, source_files
                )

    return source_files


def _build_sitemap_urls(slugs, config):
    """Build a list of canonical sitemap URLs for all pages.

    Each URL ends with a trailing slash so it matches the canonical URL
    served by static hosting (e.g. GitHub Pages rewrites ``/fr-os`` to
    ``/fr-os/``, and a sitemap URL without the trailing slash would
    trigger a redirect — which Google rejects).
    """
    site_url_val = site_url(config) or ""
    if not site_url_val:
        return []

    urls = []
    for slug in slugs:
        canonical = canonical_url(slug, config)
        if canonical:
            urls.append(canonical)
    return urls


def _write_sitemap(slugs, config):
    """Write sitemap.xml to the output directory.

    Only generated when ``site_url`` is configured; otherwise there is
    no canonical origin to report to crawlers.
    """
    if not config.get("production", False):
        return
    site_url_val = site_url(config) or ""
    out_dir = Path(config["_out_dir"])
    sitemap_path = out_dir / "sitemap.xml"

    if not site_url_val:
        sitemap_path.unlink(missing_ok=True)
        return

    urls = _build_sitemap_urls(slugs, config)
    now = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%S+00:00")

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        *[f"  <url><loc>{url}</loc><lastmod>{now}</lastmod></url>" for url in urls],
        "</urlset>",
    ]

    sitemap_path.write_text("\n".join(parts), encoding="utf-8")
    print(f"   Sitemap: {len(urls)} URLs → sitemap.xml")


def _write_robots(config):
    """Write robots.txt to the output directory.

    If ``docs/robots.txt`` exists it is copied verbatim. Otherwise a
    default permissive policy is written to ``site/robots.txt``.
    """
    out_dir = Path(config["_out_dir"])
    docs_path = Path(config["_docs_dir"])
    robots_path = out_dir / "robots.txt"

    src_robots = docs_path / "robots.txt"
    if src_robots.is_file():
        shutil.copyfile(src_robots, robots_path)
        print("   robots.txt: copied from docs/")
        return

    robots_path.write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    print("   robots.txt: default allow-all")


def main(argv=None) -> None:
    if argv is not None and argv and argv[0] == "build":
        argv = argv[1:]

    elif argv is None and (
        Path(sys.argv[0]).name == "fr-docs"
        and len(sys.argv) > 1
        and sys.argv[1] == "build"
    ):
        sys.argv.pop(1)
        argv = sys.argv[1:]

    parser = argparse.ArgumentParser(description="Build the documentation site.")
    parser.add_argument(
        "--production",
        action="store_true",
        help="Rewrite internal links to site-root absolute paths for deployed docs.",
    )
    parser.add_argument(
        "--symlink",
        action="store_true",
        help="Create a {site_prefix}/ symlink dir under site/ so a local "
        "production build can be opened in a browser. Off by default: in "
        "CI the whole docs/site/ tree is deployed as-is, and a nested "
        "fr-docs/ symlink folder would show up as omena0.dev/fr-docs/fr-docs/.",
    )
    parser.add_argument(
        "--config",
        help="Path to the configuration JSON file.",
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
    config["production"] = bool(args.production)

    print(f"📖 Building {project_name(config)} docs...")
    print(f"   Source: {config_src_dir(config)}")
    print(f"   Output: {out_dir(config)}")
    print(f"   Mode: {'production' if args.production else 'development'}")
    if args.production:
        print(f"   Site prefix: {normalized_site_prefix(config)}")
    print()

    # Auto-update resources if enabled
    if config.get("build", {}).get("auto_update", True):
        from .update import update_resources
        update_resources(config)
        print()

    # Collect source files for code references
    search_includes = search_include_config(config)
    if feature_enabled(config, "code_references") or (
        feature_enabled(config, "search")
        and (search_includes["files"] or search_includes["symbols"])
    ):
        print("📂 Collecting source files for code references...")
        source_files = collect_source_files(config)
        config["_source_files"] = source_files
        print(f"   Found {len(source_files)} source files")

    # Copy static assets (minifying JS/CSS when production)
    docs_path = Path(config["_docs_dir"])
    Path(config["_out_dir"]).mkdir(parents=True, exist_ok=True)
    for legacy_name in (
        "file_index.json",
        "git_meta.json",
        "source_files.json",
        "source_highlights.json",
        "symbol_index.json",
    ):
        Path(config["_out_dir"], legacy_name).unlink(missing_ok=True)

    for name in ("favicon.svg", "fonts.css", "style.css"):
        src = docs_path / name
        dst = Path(config["_out_dir"]) / name

        try:
            if config.get("production", False) and name.endswith((".js", ".css")):
                _minify_static_asset(config, src, dst, name)
            else:
                shutil.copyfile(src, dst)
        except FileNotFoundError:
            print(f"File not found: {Path.cwd()}, {src}->{dst}")
        except OSError as e:
            print(f"OSError: {e}")

    # script.js: check version comment and update from repo if needed
    repo_root = Path(config["_docs_dir"]).resolve().parent
    script_rel = str(Path(config["_docs_dir"]).resolve().relative_to(repo_root)) + "/script.js"
    local_script = docs_path / "script.js"
    out_script = Path(config["_out_dir"]) / "script.js"

    if local_script.exists():
        version, content = _resolve_script_version(repo_root, script_rel, local_script)
        if config.get("production", False):
            # Minify the resolved content
            _minify_static_asset(config, local_script, out_script, "script.js")
            # Re-write version header on minified output
            minified = out_script.read_text(encoding="utf-8")
            first_line = minified.split("\n", 1)[0].strip()
            if not re.match(r"//\s*version:\s*\d+", first_line):
                out_script.write_text(f"// version: {version}\n{minified}", encoding="utf-8")
        else:
            _write_script_js(out_script, version, content)
        print(f"   script.js: version {version}")

    # Copy locally-fetched fonts (if present) so the site doesn't need
    # to reach out to fonts.gstatic.com. fonts.css is minified along
    # with style.css below.
    fonts_dir = docs_path / "fonts"
    if fonts_dir.is_dir():
        out_fonts = Path(config["_out_dir"]) / "fonts"
        out_fonts.mkdir(parents=True, exist_ok=True)
        for stale in out_fonts.iterdir():
            if stale.is_file():
                stale.unlink()
        for f in fonts_dir.iterdir():
            if f.is_file():
                shutil.copy2(f, out_fonts / f.name)
        print(f"   Copied {len(list(out_fonts.iterdir()))} font files")

    page_slugs = get_all_slugs(config)

    # Also check for any .md files not in any sidebar (add to "default" page)
    all_slugs_set: set[str] = set()
    for slugs in page_slugs.values():
        all_slugs_set.update(slugs)
    src_dir = Path(config["_src_dir"])
    if src_dir.is_dir():
        for dirpath, _dirnames, filenames in os.walk(src_dir):
            for fname in filenames:
                if fname.endswith(".md"):
                    rel = os.path.relpath(Path(dirpath, fname), src_dir)
                    s = rel[:-3]
                    if s not in all_slugs_set:
                        page_slugs.setdefault("default", []).append(s)
                        all_slugs_set.add(s)

    # Build combined slug list and slug_page_keys for all pages
    all_slugs: list[str] = []
    for slugs in page_slugs.values():
        all_slugs.extend(slugs)
    config["_slug_page_keys"] = build_slug_page_keys(all_slugs)

    # Build per-page search indexes (each page searches only its own content)
    page_search_indexes: dict[str, list[dict]] = {}
    if feature_enabled(config, "search"):
        page_search_indexes = build_all_page_search_indexes(page_slugs, config)

    # Combined global search index (all pages) for backlinks/related computation
    config["_search_index"] = []
    for pindex in page_search_indexes.values():
        config["_search_index"].extend(pindex)

    # Write per-page search index zst files
    for page_name, pindex in page_search_indexes.items():
        pindex_raw = json.dumps(pindex, separators=(",", ":")).encode("utf-8")
        pindex_compressed = zstandard.ZstdCompressor(
            level=_best_zstd_level(pindex_raw, zstd_level(config)), threads=16
        ).compress(pindex_raw)
        page_index_path = Path(
            config["_out_dir"], f"search_index_{page_name}.zst"
        )
        page_index_path.parent.mkdir(parents=True, exist_ok=True)
        page_index_path.write_bytes(pindex_compressed)
        print(f"   Search index ({page_name}): written → search_index_{page_name}.zst")

    # Save source files for code references
    source_files = collect_source_files(config)
    config["_source_files"] = source_files
    if (
        feature_enabled(config, "code_references")
        or (search_includes["files"] or search_includes["symbols"])
    ) and config.get("_source_files"):
        raw_size, compressed_size = _write_zstd_json(
            config, "source_files.zst", config["_source_files"]
        )
        print(
            f"   Source files: {len(config['_source_files'])} files saved "
            f"({raw_size:,} bytes → {compressed_size:,} zstd)"
        )

        # Generate source highlights with per-file caching
        cache = BuildCache(str(Path(config["_out_dir"]) / ".build_cache.json"))
        highlights_cache_dir = Path(config["_out_dir"]) / ".highlight_cache"
        highlights_cache_dir.mkdir(parents=True, exist_ok=True)
        source_highlights = {}

        for path, content in config["_source_files"].items():
            content_hash = _compute_hash(content)
            cache_key = f"highlight_{path.replace('/', '__').replace(chr(92), '__')}"
            highlight_cache_file = highlights_cache_dir / f"{cache_key}.zst"

            if (
                cache.needs_regeneration(cache_key, content_hash)
                or not highlight_cache_file.exists()
            ):
                # Need to recompute highlights
                highlighted_lines = highlight_source_lines(content, path)
                source_highlights[path] = highlighted_lines

                # Save to per-file cache
                raw = json.dumps(highlighted_lines, separators=(",", ":")).encode(
                    "utf-8"
                )
                compressed = zstandard.ZstdCompressor(
                    level=_best_zstd_level(raw, zstd_level(config)), threads=16
                ).compress(raw)
                highlight_cache_file.parent.mkdir(parents=True, exist_ok=True)
                highlight_cache_file.write_bytes(compressed)
                cache.update_cache(cache_key, content_hash)
            else:
                # Load from per-file cache
                compressed = highlight_cache_file.read_bytes()
                decompressed = zstandard.ZstdDecompressor().decompress(compressed)
                source_highlights[path] = json.loads(decompressed.decode())

        # Write the highlights to zstd
        if source_highlights:
            raw_size, compressed_size = _write_zstd_json(
                config, "source_highlights.zst", source_highlights
            )
            print(
                f"   Source highlights: {len(source_highlights)} files saved "
                f"({raw_size:,} bytes → {compressed_size:,} zstd)"
            )
        else:
            print("   Source highlights: 0 files saved (0 bytes → 0 zstd)")

    if search_includes["files"] and config.get("_source_files"):
        file_index = [
            {"file": path, "name": Path(path).name}
            for path in sorted(config["_source_files"])
        ]
        raw_size, compressed_size = _write_zstd_json(
            config, "file_index.zst", file_index
        )
        print(
            f"   File index: {len(file_index)} files saved "
            f"({raw_size:,} bytes → {compressed_size:,} zstd)"
        )

    # Save symbol index for search
    if search_includes["symbols"] and config.get("_symbol_index"):
        raw_size, compressed_size = _write_zstd_json(
            config, "symbol_index.zst", config["_symbol_index"]
        )
        print(
            f"   Symbol index: {len(config['_symbol_index'])} symbols saved "
            f"({raw_size:,} bytes → {compressed_size:,} zstd)"
        )

    # Git metadata
    git_meta = collect_git_metadata(config)
    raw_size, compressed_size = _write_zstd_json(config, "git_meta.zst", git_meta)
    print(f"   Git metadata: {raw_size:,} bytes → {compressed_size:,} zstd")

    # Build version options
    build_version_options(git_meta, config)

    # Build per-page inline search index data (base64) for embedding in each page's HTML
    page_search_index_inline: dict[str, str] = {}
    if feature_enabled(config, "search"):
        for page_name, pindex in page_search_indexes.items():
            pindex_raw = json.dumps(pindex, separators=(",", ":")).encode("utf-8")
            pindex_compressed = zstandard.ZstdCompressor(
                level=_best_zstd_level(pindex_raw, zstd_level(config)), threads=16
            ).compress(pindex_raw)
            page_search_index_inline[page_name] = (
                '<script id="zstd-data" type="text/plain">'
                f"  {base64.b64encode(pindex_compressed).decode('ascii')}"
                "</script>"
            )

    built = 0

    # Build pages with page-specific sidebar and per-page search index
    sidebars = page_sidebars(config)
    slugs_to_build: list[tuple[str, str]] = []  # (slug, page_name)
    for page_name, slugs in page_slugs.items():
        for slug in slugs:
            src = Path(config["_src_dir"], f"{slug}.md")
            if src.exists():
                slugs_to_build.append((slug, page_name))

    if slugs_to_build:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=workers(config)
        ) as executor:
            future_to_slug = {
                executor.submit(
                    build_page,
                    slug,
                    config,
                    page_name=page_name,
                    page_sidebar=sidebars.get(page_name),
                    search_index_inline=page_search_index_inline.get(page_name),
                ): (slug, page_name)
                for slug, page_name in slugs_to_build
            }
            for fut in concurrent.futures.as_completed(future_to_slug):
                slug, page_name = future_to_slug[fut]
                try:
                    fut.result()
                    print(f"  ✓ {slug_output_name(slug, config)}")
                    built += 1
                except Exception as e:  # noqa: BLE001
                    print(f"  ✗ {slug_output_name(slug, config)} (error: {e})")
    else:
        print("No pages found to build.")

    if config.get("production", False):
        print()
        print("🔧 Optimizing HTML (critical CSS inlining)...")
        try:
            optimize_all_pages(config)
            print("   ✓ Critical CSS inlined")
        except Exception as e:  # noqa: BLE001
            print(f"   ✗ Critical failed: {e}")

        print("🔧 Minifying HTML...")
        try:
            minify_all_pages(config)
            print("   ✓ HTML minified")
        except Exception as e:  # noqa: BLE001
            print(f"   ✗ Minification failed: {e}")

        # Create a {site_prefix}/ directory under site/ and symlink every
        # file into it, so a production build works locally (the HTML
        # references absolute paths like /fr-docs/style.css). Without
        # this, running `python -m fr_docs build --production` and then
        # opening site/index.html in a browser would 404 on every asset.
        #
        # Off by default: in CI the whole docs/site/ tree is deployed
        # as-is, and a nested fr-docs/ symlink folder would show up as
        # omena0.dev/fr-docs/fr-docs/. Pass --symlink to enable it.
        if args.symlink:
            prefix = normalized_site_prefix(config).strip("/") or "fr-docs"
            prefix_dir = Path(config["_out_dir"]) / prefix
            try:
                if prefix_dir.is_symlink() or prefix_dir.exists():
                    shutil.rmtree(prefix_dir, ignore_errors=True)
                prefix_dir.mkdir(parents=True, exist_ok=True)
                symlinked = 0
                for f in sorted(Path(config["_out_dir"]).rglob("*")):
                    if not f.is_file() or f.name.startswith("."):
                        continue
                    # Skip files inside the prefix directory itself
                    try:
                        f.relative_to(prefix_dir)
                        continue
                    except ValueError:
                        pass
                    rel = f.relative_to(config["_out_dir"])
                    link_path = prefix_dir / rel
                    link_path.parent.mkdir(parents=True, exist_ok=True)
                    if link_path.is_symlink() or link_path.exists():
                        with contextlib.suppress(OSError):
                            link_path.unlink()
                    link_path.symlink_to(f.resolve())
                    symlinked += 1
                gitignore_path = prefix_dir / ".gitignore"
                gitignore_path.write_text("*\n!.gitignore\n", encoding="utf-8")
                print(f"   ✓ Created .gitignore in {prefix}/")
            except OSError as e:
                print(f"   ✗ Failed to create {prefix}/ symlinks: {e}")

    # Generate sitemap.xml and robots.txt for production builds
    if config.get("production", False):
        _write_sitemap(all_slugs, config)
        _write_robots(config)

    print(f"\n✅ Built {built} pages")


def get_all_slugs(config: dict) -> dict[str, list[str]]:
    """Get all markdown file slugs per page from the sidebar definition.

    Supports both new dict format and old list format (single page).

    :return: {page_name: [slugs]}
    :rtype: dict[str, list[str]]
    """
    return page_slugs_from_sidebars(page_sidebars(config))

