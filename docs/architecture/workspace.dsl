workspace "techwright" "The C4 model of techwright, the Markdown technical documentation toolset." {

    !identifiers hierarchical

    model {
        author = person "Author" "Writes technical documentation in Markdown and builds it into Word, PowerPoint, PDF, HTML and web sites."
        reader = person "Reader" "Reads the documents and sites that techwright builds."

        ci = softwareSystem "CI pipeline" "Runs the same build and lint commands on every change, such as GitHub Actions." "External"
        registries = softwareSystem "Package registries" "Docker Hub, GitHub releases, PyPI and npm: where the tool image and site builds download their tools." "External"
        office = softwareSystem "Word and PowerPoint" "Open the built documents and decks, and are where documents start before techwright imports them." "External"

        techwright = softwareSystem "techwright" "Turns Markdown into Word, PowerPoint, PDF, HTML and web sites, checks the writing, and documents C4 models." {
            cli = container "techwright command" "The techwright command and Python package. Reads techwright.yml, prepares the Markdown and starts every tool in the tool image." "Python 3.10+" {
                commands = component "Commands" "Parses the command line and hands each command to its module: build, docx, slides, poster, lint, check, generate, stats, diff, c4, site, import, init, new, template, tools, doctor, setup, migrate. Runs the build pipeline around the documents." "argparse"
                configuration = component "Configuration" "Loads techwright.yml and checks every key, so a mistake is an error that names its place." "PyYAML"
                pipeline = component "Build pipeline" "Joins a document's sources, expands includes, conditions and variables, and picks the template and the output name." "Python"
                diagrams = component "Diagram renderer" "Turns diagram fences, poster blocks, plots and the written forms of specialist fences into pictures with the right tool, and keeps them in a cache." "Python"
                posters = component "Poster builder" "Makes a self-contained HTML poster from Markdown: its layout, themes, fonts, maths and native blocks, drawn as SVG and HTML." "Python, segno, latex2mathml"
                deck = component "HTML deck" "Makes a self-contained HTML deck of a deck's slides, drawn by the poster engine, with navigation, a presenter view and a PDF of one slide a page." "Python, JavaScript"
                icons = component "Icons" "The icon packs of poster blocks: downloaded once, checked and cached, with a project's own icons, credits and a licence list." "Python, Iconify JSON"
                diagramCli = component "Image command" "techwright diagram and render_diagram(): draw one diagram, poster block or plot as an SVG, PNG, WebP or PDF file, or every one of a Markdown file." "Python"
                pandocEngine = component "Pandoc engine" "Runs pandoc with techwright's Lua filters, then finishes Word and PowerPoint files: templates, placeholders, captions, footers." "pandoc, Lua, python-docx, python-pptx"
                c4 = component "C4 integration" "Reads Structurizr workspaces, writes chapters from the model, draws the views and runs the live editor." "structurizr-cli, Structurizr Local"
                linter = component "Linter" "Checks the writing with the built-in rules, structure rules, markdownlint and Vale, and reports one list." "markdown-it-py, Vale"
                importers = component "Importers" "Turn Word documents and PowerPoint decks into Markdown that builds again." "python-docx, python-pptx"
                site = component "Site generator" "Writes a page per source file and the navigation for MkDocs or Astro + Starlight, then builds the site." "pandoc, MkDocs, Astro"
                scaffold = component "Project scaffold" "Starts a new project: techwright.yml, a first document, a C4 model, templates and a site." "Python"
                runner = component "Tool runner" "Starts a program in a fresh container as the calling user, with only the folders it needs, and reports its whole output when it fails." "Docker CLI, WSL"
                generators = component "Content generators" "Write Markdown from other sources before the build: glossaries, indexes, traceability, API references, diagram files, commands." "Python, entry points"
                analysis = component "Analysis" "Counts what documents hold, checks a project without building it, and compares versions by section." "Python, Git"
                report = component "Build report" "Records the tools, sources, outputs, diagrams and warnings of a build as JSON." "JSON schema"
                watch = component "Live preview" "With --watch, builds documents, decks and posters again on every save, writes an HTML twin of each document and deck, and serves the pages on 127.0.0.1 with a script that reloads them." "Python, http.server"
            }
            toolImage = container "Tool image" "Every program that is not Python: pandoc, XeLaTeX, PlantUML, Mermaid, Graphviz, the diagram tools, Chromium, structurizr-cli, Vale, markdownlint, MkDocs and Node." "Docker image on Debian 12"
            scienceImage = container "Science image" "Optional: the tool image with the scientific libraries some fences need, such as RDKit, matplotlib and CoolProp. Built the first time a fence needs it." "Docker image on the tool image"
            vscode = container "VS Code extension" "Starts the live preview (--watch) of the open file with the right command and shows it beside the editor. It draws no block itself." "JavaScript, js-yaml"
            local = container "Structurizr Local" "Shows a workspace in a browser to view it and arrange its views, and draws the pictures for documents." "Docker image structurizr/structurizr"
            cache = container "Caches" "Diagram pictures (user cache folder), Structurizr exports, generated chapters and live preview pages (.techwright in the project)." "Files" "Store"
        }

        author -> techwright.cli.commands "Runs techwright commands" "Terminal"
        author -> techwright.local "Views the model and arranges its views" "Browser, HTTP"
        reader -> office "Opens the documents in"
        author -> techwright.vscode "Writes and previews documents in" "VS Code"
        techwright.vscode -> techwright.cli.commands "Starts techwright docx, slides or poster --watch for the open file" "Child process"
        techwright.vscode -> techwright.cli.watch "Shows the served preview from" "HTTP on 127.0.0.1"
        techwright.cli.commands -> techwright.cli.watch "Runs --watch with"
        techwright.cli.watch -> techwright.cli.pipeline "Builds each document and its HTML twin with"
        techwright.cli.watch -> techwright.cache "Keeps the HTML twins in" "Files"
        ci -> techwright.cli.commands "Runs builds and lint checks" "Shell"
        techwright.cli.commands -> techwright.cli.configuration "Loads the project from"
        techwright.cli.commands -> techwright.cli.pipeline "Builds documents with"
        techwright.cli.commands -> techwright.cli.linter "Checks the writing with"
        techwright.cli.commands -> techwright.cli.importers "Imports files with"
        techwright.cli.commands -> techwright.cli.site "Makes sites with"
        techwright.cli.commands -> techwright.cli.scaffold "Starts projects with"
        techwright.cli.commands -> techwright.cli.c4 "Checks, exports and edits models with"
        techwright.cli.commands -> techwright.cli.generators "Runs the content generators with"
        techwright.cli.commands -> techwright.cli.analysis "Counts, checks and compares documents with"
        techwright.cli.analysis -> techwright.cli.linter "Lints the sources with"
        techwright.cli.site -> techwright.cli.generators "Runs the content generators first with"
        techwright.cli.pipeline -> techwright.cli.c4 "Asks for the chapters of a structurizr source"
        techwright.cli.pipeline -> techwright.cli.diagrams "Has the diagrams drawn by"
        techwright.cli.pipeline -> techwright.cli.pandocEngine "Has each output written by"
        techwright.cli.pipeline -> techwright.cli.report "Records what it built in"
        techwright.cli.site -> techwright.cli.pipeline "Prepares each page with"
        techwright.cli.site -> techwright.cli.diagrams "Has the diagrams drawn as SVG by"
        techwright.cli.site -> techwright.cli.runner "Runs pandoc, MkDocs and Astro through"
        techwright.cli.scaffold -> techwright.cli.site "Makes the site project with"
        techwright.cli.diagrams -> techwright.cli.runner "Runs the diagram tools through"
        techwright.cli.diagrams -> techwright.cache "Keeps pictures in" "Files"
        techwright.cli.pandocEngine -> techwright.cli.runner "Runs pandoc and XeLaTeX through"
        techwright.cli.c4 -> techwright.cli.runner "Runs structurizr-cli and Chromium through"
        techwright.cli.c4 -> techwright.local "Starts, and has the views drawn by" "Docker, HTTP"
        techwright.cli.c4 -> techwright.cache "Keeps exports and chapters in" "Files"
        techwright.cli.linter -> techwright.cli.runner "Runs markdownlint and Vale through"
        techwright.cli.importers -> techwright.cli.runner "Converts EMF and WMF pictures through"
        techwright.cli.runner -> techwright.toolImage "Starts a container of" "Docker Engine, WSL 2 on Windows"
        techwright.cli.runner -> techwright.scienceImage "Starts a container of, for a scientific fence, building it first" "Docker Engine, WSL 2 on Windows"
        techwright.scienceImage -> techwright.toolImage "Is built on"
        techwright.cli.commands -> techwright.cli.posters "Builds posters with"
        techwright.cli.commands -> techwright.cli.diagramCli "Draws image files with"
        techwright.cli.posters -> techwright.cli.diagrams "Has its diagram fences and plots drawn by"
        techwright.cli.posters -> techwright.cli.runner "Prints its PDF with Chromium through"
        techwright.cli.diagrams -> techwright.cli.posters "Draws poster blocks in documents with"
        techwright.cli.diagramCli -> techwright.cli.diagrams "Draws with"
        techwright.cli.watch -> techwright.cli.posters "Builds each poster with"
        techwright.cli.commands -> techwright.cli.deck "Builds HTML decks with"
        techwright.cli.watch -> techwright.cli.deck "Shows a deck's slides with"
        techwright.cli.deck -> techwright.cli.posters "Draws each slide with"
        techwright.cli.deck -> techwright.cli.runner "Prints its PDF with Chromium through"
        techwright.cli.posters -> techwright.cli.icons "Draws the icons of blocks with"
        techwright.cli.icons -> registries "Downloads the icon packs from" "HTTPS"
        techwright.toolImage -> techwright.local "Opens the diagrams in headless Chromium" "HTTP on the shared network"
        techwright.toolImage -> registries "Is built from, and site builds download from" "HTTPS"
        techwright.cli.pandocEngine -> office "Writes files for" ".docx, .pptx"

        live = deploymentEnvironment "Workstation" {
            deploymentNode "Windows 11 or Linux" "The author's computer." "Windows 11, Ubuntu, Debian" {
                deploymentNode "Python" "The techwright package, installed with pip." "Python 3.10+" {
                    containerInstance techwright.cli
                }
                deploymentNode "Visual Studio Code" "The author's editor, with the techwright extension installed from editors/vscode." "VS Code 1.75+" {
                    containerInstance techwright.vscode
                }
                deploymentNode "Cache folders" "The user cache folder and the project's .techwright folder." "File system" {
                    containerInstance techwright.cache
                }
                deploymentNode "WSL 2 distro" "On Windows only: Docker Engine runs in Ubuntu or Debian under WSL 2. On Linux this level is not there." "Ubuntu, Debian" {
                    deploymentNode "Docker Engine" "Runs every tool in a fresh container." "Docker Engine 27+" {
                        containerInstance techwright.toolImage
                        containerInstance techwright.scienceImage
                        containerInstance techwright.local
                    }
                }
            }
        }
    }

    views {
        systemContext techwright "SystemContext" "techwright, the people who use it and the systems around it." {
            include *
            autoLayout lr
        }
        container techwright "Containers" "What techwright is made of, and where its tools run." {
            include *
            autoLayout lr
        }
        component techwright.cli "Components" "The modules of the techwright command." {
            include *
            autoLayout tb
        }
        dynamic techwright.cli "Build" "How techwright build makes one Word document." {
            author -> techwright.cli.commands "techwright build guide"
            techwright.cli.commands -> techwright.cli.configuration "Loads techwright.yml"
            techwright.cli.commands -> techwright.cli.pipeline "Builds the guide"
            techwright.cli.pipeline -> techwright.cli.diagrams "Draws the diagram fences"
            techwright.cli.diagrams -> techwright.cli.runner "Runs PlantUML, Mermaid and the rest"
            techwright.cli.pipeline -> techwright.cli.pandocEngine "Writes the Word file"
            techwright.cli.pandocEngine -> techwright.cli.runner "Runs pandoc"
            techwright.cli.pipeline -> techwright.cli.report "Records the outputs"
            autoLayout lr
        }
        dynamic techwright.cli "LivePreview" "How the VS Code extension shows a live preview of a Word document." {
            author -> techwright.vscode "Clicks the eye button"
            techwright.vscode -> techwright.cli.commands "techwright docx guide.md --watch"
            techwright.cli.commands -> techwright.cli.watch "Watches guide.md"
            techwright.cli.watch -> techwright.cli.pipeline "Builds guide.docx and its HTML twin"
            techwright.cli.watch -> techwright.cache "Writes the twin to .techwright/preview"
            techwright.vscode -> techwright.cli.watch "Shows the twin, which reloads on every save"
            autoLayout lr
        }
        deployment techwright live "Deployment" "Where techwright runs on an author's computer." {
            include *
            autoLayout lr
        }
        styles {
            element "Person" {
                shape person
                background #0b4f8a
                color #ffffff
            }
            element "Software System" {
                background #1168bd
                color #ffffff
            }
            element "External" {
                background #8a8a8a
                color #ffffff
            }
            element "Container" {
                background #438dd5
                color #ffffff
            }
            element "Component" {
                background #85bbf0
                color #000000
            }
            element "Store" {
                shape cylinder
            }
        }
    }
}
