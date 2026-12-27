import { readdir, readFile, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(path.join(process.cwd(), "package.json"));
const { critical } = await import(require.resolve("critical"));
const { minify } = await import(require.resolve("html-minifier-next"));

const [outDirArg, mode] = process.argv.slice(2);
if (!outDirArg || !["critical", "minify"].includes(mode)) {
  console.error("Usage: node process_html.mjs <output-directory> <critical|minify>");
  process.exit(2);
}
const outDir = path.resolve(outDirArg);

async function collectHtml(dir) {
  const files = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) files.push(...await collectHtml(fullPath));
    else if (entry.isFile() && entry.name.endsWith(".html") && !entry.name.startsWith(".")) files.push(fullPath);
  }
  return files;
}

async function runLimited(items, limit, task) {
  let next = 0;
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (true) {
      const index = next++;
      if (index >= items.length) return;
      await task(items[index]);
    }
  }));
}

const files = await collectHtml(outDir);
const started = performance.now();
if (mode === "critical") {
  await runLimited(files, 4, async file => {
    try {
      const result = await critical({ src: file, base: outDir, engine: "static", inline: true, minify: true });
      if (!result.html.includes("</html>")) throw new Error("Critical returned truncated HTML");
      await writeFile(file, result.html, "utf8");
      console.log(`  critical: ${path.relative(outDir, file)} (${result.report?.durationMs ?? "?"} ms)`);
    } catch (error) {
      console.warn(`  critical skipped ${path.relative(outDir, file)}: ${error.message}`);
    }
  });
} else {
  await runLimited(files, 4, async file => {
    const source = await readFile(file, "utf8");
    const result = await minify(source, {
      minifyCSS: true, minifyJS: true, minifySVG: true, minifyURLs: true,
      removeAttributeQuotes: true, collapseWhitespace: true,
      removeTagWhitespace: true, removeComments: true,
    });
    await writeFile(file, result, "utf8");
  });
}
console.log(`  processed ${files.length} HTML files in ${Math.round(performance.now() - started)} ms`);
