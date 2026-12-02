---
title: The build pipeline
---

# The build pipeline

`techwright build` makes every output of a document in five steps. `techwright docx` and `techwright slides` run the same steps for a single file, and `techwright site` runs the first three for each page. Around the documents, `app.py` runs the project's generators first and its lint and site on request, as the last section describes.

```mermaid
flowchart LR
  config[techwright.yml] --> sources[Expand C4 sources]
  sources --> join[Join sources]
  join --> draw[Draw diagrams]
  draw --> pandoc[pandoc and Lua filters]
  pandoc --> finish[Finish Word and PowerPoint]
  finish --> out[Outputs and report]
```

## 1. Configuration

`config.py` loads `techwright.yml` into typed objects (`ProjectConfig`, `DocumentConfig`, `Source`, `OutputSettings`, `SiteConfig`). Each section has a parser that accepts only its known keys and types, so the rest of the code never sees a value it did not expect. Paths are resolved against the file's folder.

## 2. C4 sources

A source with `structurizr:` is replaced by Markdown files before anything else (`c4/source.py`). The `structurizr-cli` program exports the workspace to JSON, cached by the hash of the DSL and its includes. `c4/generate.py` writes the chapters. Structurizr Local draws the views (`c4/render.py`), or they are written as PlantUML or Mermaid for the diagram step. The result is cached in `.techwright/c4/<document>`, keyed by the workspace and the source's options.

## 3. Joining

`pandoc/source.py` reads each included source and expands its directives (`directives.py`: includes, conditions, variables). The same pass turns each `[[LISTTABLE]]` into a pandoc grid table in a Div, and each `[[BLOCK:]]` into a Div of its own (`listtable.py`). Done here, their warnings name the file and line, even inside an included file. It splits off the front matter, applies the title and heading offset, and puts a page break block before sources that ask for one. The metadata of the document is merged from the configuration, the first source's front matter and its first heading (`build.py`). Headings are found line by line outside code fences, so a `#` in a code block is never mistaken for one.

## 4. Diagrams

`diagrams/render.py` finds the diagram fences (`diagrams/scan.py`) and draws each with the renderer for its fence (`diagrams/registry.py`) in the tool container. HTML and site pages get SVG where the tool can write it, other formats PNG at 192 dpi, shrunk to the page width. Pictures are cached by a key of the tool image, the renderer scripts, the format, the orientation and the diagram text. The fence is replaced by a picture line, inside a centring div for Word, PDF and HTML. PowerPoint gets the bare picture, because pandoc's PowerPoint writer prints the alt text of a picture inside a div instead of the picture.

## 5. Pandoc and finishing

`pandoc/engine.py` writes the joined Markdown, the pictures and a metadata file into a temporary folder and runs pandoc in the container with techwright's Lua filters:

| Filter | Job | Formats |
|---|---|---|
| `listtable.lua` | The blocks of `[[LISTTABLE]]` cells move into their cells, without captions. Cell colours and alignment become a style (HTML), `\cellcolor` (PDF) or a hidden bookmark the Word finishing reads. In PDF a table in a cell becomes a `tabular`. In Word a hidden bookmark marks the table for the finishing | all, and site pages |
| `admonitions.lua` | Callouts in both spellings become a box of their kind | all |
| `pagebreak.lua` | Page break blocks become a page break, or a new slide | all |
| `markers.lua` | `[[CAPTION:]]`, `[[STYLE:]]` and orientation markers. On slides the caption also becomes the alt text pandoc prints under a picture | PowerPoint, HTML, PDF |
| `center-div.lua` | Centring divs become LaTeX centring | PDF |
| `site.lua` | Admonitions or asides, figures as picture and caption, no repeated title | site pages |

Word handles the markers itself after pandoc (`pandoc/docx_post.py`), because they become Word fields, sections and styles. `pandoc/docx_finish.py` merges the result into the template, fills the placeholders and applies the layout. It merges with docxcompose one list at a time, because docxcompose gives every list in one table the same numbering. Before the merge each table of the Markdown gets a hidden bookmark, so the template's own tables are left as they are. Tables get the template's table style, centred at full width, with the header row's colour set on its cells. An ordinary table with a header row is autofit, its header repeated and its rows kept whole. A `[[LISTTABLE]]` (found by its bookmark) or a table without a header keeps pandoc's column widths in a fixed layout. Its body rows may break across pages, and its pictures are made no wider than their cells. `pandoc/pptx_finish.py` keeps embedded fonts, fills the version token and the footer, and warns about crowded slides. The finished file is moved to its output path, and the build report records it with its checksum.

## Around the documents

`techwright build` runs the steps above for each document inside a pipeline of the whole project (`app.py`). A failed stage stops the stages after it, but every document is tried. Each stage is recorded in the build report as `ok`, `failed` or `skipped`.

```mermaid
flowchart LR
  load[Load techwright.yml] --> generate[Generators]
  generate --> lint[Lint]
  lint --> documents[Documents and bundles]
  documents --> posters[Posters]
  posters --> site[Site]
  site --> verify[Check outputs]
```

- **Generators** (`generators/`): each entry of `content.generators` returns Markdown, written only when it changes. The built-in types are in `generators/builtin.py`, and others are found through the `techwright.generators` entry point group, so the core depends on none of their tools. They run before anything reads the sources, because the files they write are sources.
- **Lint** (`lint/`): with `build.lint` or `--lint`, the sources of the documents being built are linted before anything is written, and the issues can go to a SARIF, JSON or CSV file for CI (`lint/formats.py`).
- **Documents and bundles**: a bundle is a document whose sources are those of its documents, so it takes the same path.
- **Posters** (`poster*.py`): every poster under `posters:`, one self-contained HTML page each, with its PDF when it asks for one. The settings come in layers (`poster_settings.py`): `poster:`, the front matter, the poster's entry, then the command line. The page is built in Python, with diagrams through the same cache as the documents. A script in the page balances the columns by measured height and fits the poster to its paper. The PDF is that page printed by the container's Chromium (`diagrams/tools/poster_pdf.js`), from a copy with the web fonts inside, as the container has no network. `techwright poster --watch` (`watch.py`) runs the same build on every save and serves the page with a script that reloads it.
- **Site** (`site/`): with `build.site` or `--site`, the pages are written and the site tool runs. The posters `site.posters` names are built into it as pages of their own.
- **Check outputs**: every file the build wrote is there and not empty.

`techwright check`, `techwright stats` and `techwright diff` (`analysis/`) read the same configuration and the same document model, and build nothing. The diff splits each version into sections by its top-level headings. It matches them by heading path, then by text, so a renamed or moved section is not mistaken for one removed and another added.

## Live previews

A poster's native blocks (`cards`, `chart`, `steps` and the rest) are registered in `poster_blocks.BLOCKS`, each with its fence name, its function and a line of syntax with an example. A block function returns its HTML, or a `Fragment`. A `Fragment` also holds the block's picture alone when the block is all SVG. That picture can be written as a file of its own (`poster_svg.standalone`). The blocks draw with the pieces of `poster_svg`: linear, log and band scales, ticks, polar arcs and sectors, text wrapping, label spreading for callouts, and a tidy tree layout.

The blocks themselves are in modules by kind:

| Module | Blocks |
|---|---|
| `poster_blocks.py` | Cards, charts, steps, equations, terminals and the rest |
| `poster_scales.py` | Thresholds, gauges, spectra and the other scales |
| `poster_embedded.py` | Hex dumps, pinouts, instruments, annotated pictures |
| `poster_shapes.py` | Pyramids, cutaways, memory maps and the other shapes |
| `poster_space.py` | Orbits, Feynman diagrams, element tiles (from the table in `poster_elements.py`) |

 Each registers itself in `BLOCKS` when `poster_blocks` imports it. Maths (`$...$`) is compiled to MathML by `poster_math.py`, so a poster needs no script for it. A `plot` fence is not drawn by techwright. `poster_plot.py` expands it into a Vega-Lite or Vega spec, and the container draws that in the theme's Vega config.

Documents, decks and sites draw poster blocks too. `diagrams/render.py` finds block fences beside diagram fences, and `diagrams/blocks.py` draws each block with the poster code in the theme of `diagrams.theme`. It then gives the container one of two jobs. An all-SVG block is written as an SVG file, which Inkscape makes PNG where the output needs one. A block made of HTML is laid out with the poster's styles at the width of the page's text, and photographed by Chromium (`tools/block_png.js`). Both go through the diagram cache, captions and sizes as diagrams do.

Some fences are drawn by specialist libraries in the image: schemdraw, python-chess, abcjs and, in the optional science image, RDKit, CoolProp, matplotlib and others. No code in such a fence runs. A renderer of `diagrams/registry.py` has a `translate` step, from `diagrams/declarative.py`, that reads the fence's written form, such as one circuit element a line, and writes the JSON its runner script (`tools/*_render.py`) reads. A mistake is reported with the fence's file and line. A renderer with `image="science"` runs in the science image, built on first use.

`techwright diagram` (`diagram_cli.py`) uses the same pieces to write one diagram or block as a file of its own. It takes a diagram source, a block or plot with `--type`, or every fence of a Markdown file. Its engine is `diagram_api.py`, which is also the Python API: `render_diagram()` returns a `Picture` that is drawn in a format only when one is asked for. A block that is all SVG needs no container for SVG. PNG at a chosen density and PDF come from Chromium, through `tools/block_png.js`, which draws the HTML labels of Mermaid that Inkscape leaves out. A PNG-only tool's picture is scaled and put in a PDF by Pillow.

An HTML deck (`deck.py`) is the slides of a deck's Markdown as one page. It splits them at headings up to `split_level` and at page breaks, as pandoc's PowerPoint writer does, and keeps speaker notes and columns. Each slide is rendered by the poster engine (`poster.render`), so blocks are HTML, diagrams SVG and maths MathML. The page carries its own script: navigation, an overview, a presenter view kept in step through a `BroadcastChannel`, and a check that marks a slide whose content overflows. `diagrams/tools/deck_pdf.js` prints it, one slide a page, and reports the slides that overflow. An `html` output with `deck: true` goes to `deck.write_deck` instead of pandoc, and `techwright slides --watch` serves the deck as its preview.

Icons (`icons.py`) are the Iconify packs pinned in `runtime/definition/package.json`. The image installs them for Mermaid. The host downloads the same versions once, checks their SHA-256 and caches them for poster blocks. `Icons` of a poster resolves `icon=` names, gives each use its own ids, and keeps the list for the credits and the build report.

`--watch` on `techwright poster`, `techwright docx` and `techwright slides` runs one loop (`watch.py`). It builds, then serves the pages on 127.0.0.1 from a thread of its own. Every half second it looks at the modification times of the source files: the Markdown, includes, pictures, diagram sources and templates below the folders of the sources. The pages it wrote and hidden folders are not watched. A change builds again. Each page is served with a small script that asks `/__status` whether a newer build is there, and reloads when it is. The script is added as the page is served, so the files are the same as without `--watch`. A build that fails keeps the last good page and shows its error over it.

A poster is already a web page. A Word document or deck is not, so `docx` and `slides` (`_cli.py`) also write an *HTML twin* of each file (`convert.py`, `convert_twin`). The twin is the same Markdown through the same pipeline to pandoc's HTML. It adds `preview.css` after `html.css` to show page breaks and columns. The twin of a deck is its HTML deck (`deck.py`), split where pandoc's PowerPoint writer splits it: at headings up to the split level and at page breaks. The twins go to `.techwright/preview/` below the input's folder and are served by their path. No file of the user's is overwritten, and two `readme.md` in different folders stay apart. When Word or PowerPoint has the output open, the engine raises `OutputLocked`; the watch loop warns and still writes the twin.

The VS Code extension (`editors/vscode`) is outside the Python package. Its only preview is the live preview (`src/watch.js`), so no techwright block is drawn a second time in JavaScript. It runs `techwright <command> --watch --no-open` as a child process, with the output in an output channel. techwright picks a free port, and the extension reads the address from the `serving` line it prints, then opens it in VS Code's Simple Browser. Stopping the preview ends the whole process tree. It chooses the command with one function (`src/detect.js`), from the front matter and the blocks only a deck has. A line `Error: ...` printed after the page is served is a save that did not build, shown as a warning.

