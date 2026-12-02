// Bundle the editor into one file in the Python package: npm run build. npm run check fails when that file is
// not what the sources build, as CI checks.

import * as esbuild from "esbuild";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const OUTPUT = fileURLToPath(new URL("../../src/techwright/web/static/editor.js", import.meta.url));

const result = await esbuild.build({
  entryPoints: [fileURLToPath(new URL("src/editor.js", import.meta.url))],
  bundle: true,
  minify: true,
  format: "iife",
  target: ["es2022"],
  legalComments: "eof",
  loader: { ".code-snippets": "json" },
  banner: { js: "/* The editor of techwright web, built from editors/web with npm run build: do not edit by hand. */" },
  write: false,
  outfile: OUTPUT,
});
const built = result.outputFiles[0].text;

if (process.argv.includes("--check")) {
  let shipped = "";
  try { shipped = readFileSync(OUTPUT, "utf8"); } catch { /* not built yet */ }
  if (shipped !== built) {
    console.error("src/techwright/web/static/editor.js is not what editors/web builds: run npm run build in editors/web");
    process.exit(1);
  }
  console.log("editor.js is up to date");
} else {
  writeFileSync(OUTPUT, built);
  console.log(`wrote src/techwright/web/static/editor.js: ${(built.length / 1024).toFixed(0)} KB`);
}
