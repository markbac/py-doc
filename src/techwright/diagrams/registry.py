"""The diagram renderers: for each fence name, the commands that run in the tool container.

Adding a renderer is adding an entry to ``RENDERERS``. A command is a list of words, in which a ``Path``
is translated for the container. Every tool writes ``diagram.<kind>`` in the work folder.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import declarative
from .declarative import translate_chess, translate_circuit, translate_music

TOOLS = Path(__file__).parent / "tools"
PUPPETEER = "/etc/techwright/puppeteer.json"  # in the image, next to the Chromium it configures
DPI = 192

# The widest a Mermaid diagram is drawn, in CSS pixels. A landscape page can show a wider diagram.
MERMAID_WIDTH = {"portrait": 1200, "landscape": 1800}
# The Iconify packs installed in the image (package.json), for Mermaid's architecture diagrams: logos:aws,
# tabler:server, mdi:router, wi:rain. Mermaid reads a pack only when a diagram uses one of its icons, from the
# file. Poster blocks draw the same packs (techwright.icons).
ICON_PACKS = ("logos", "tabler", "mdi", "wi")


@dataclass(frozen=True)
class Job:
    source: Path
    output: Path  # the picture, in the work folder
    kind: str  # "png" or "svg", what the document needs
    landscape: bool = False
    source_dir: Path | None = None  # the folder of the Markdown file, where PlantUML finds its includes


Command = list


# Inkscape draws the picture. It can finish without writing one (a quiet failure in a container), so librsvg,
# which is also in the tool image, draws it instead and says so.
_SVG_TO_PNG = (
    'inkscape "$1" --export-type=png --export-filename="$2" --export-dpi=' + str(DPI) + " --export-background=white"
    " --export-background-opacity=1 --export-area-drawing;"
    ' test -s "$2" || { echo "inkscape wrote no picture, so librsvg draws it" >&2;'
    " rsvg-convert --dpi-x=" + str(DPI) + " --dpi-y=" + str(DPI) + ' --background-color=white -o "$2" "$1"; }'
)


def _svg_to_png(job: Job) -> Command:
    return ["sh", "-c", _SVG_TO_PNG, "svg-to-png", job.output.with_suffix(".svg"), job.output]


@dataclass(frozen=True)
class Renderer:
    name: str
    fences: tuple[str, ...]
    suffix: str  # of the source file
    kinds: tuple[str, ...]  # what the tool writes directly, the first being the default
    steps: Callable[[Job], list[Command]]  # the tool, writing in the first of `kinds` that suits (see commands)
    needs_source_dir: bool = False
    environment: Callable[[str], dict[str, str]] | None = None  # from the container path of the source folder
    cacheable: Callable[[str], bool] = field(default=lambda text: True)
    env: dict[str, str] = field(default_factory=dict)  # environment variables the tool needs
    # The fence's written form turned into what the tool reads, for the fences of declarative.py; it raises
    # DeclarativeError for a mistake
    translate: Callable[[str], str] | None = None
    image: str = "tools"  # "science" for a fence drawn by the optional science image
    finish_png: bool = True  # shrink a PNG to the page and mark it 192 dpi; off for a picture drawn at a dpi asked

    def commands(self, job: Job) -> list[Command]:
        """The commands for ``job``. An SVG-only tool is followed by Inkscape when the document needs PNG."""
        native = job.kind if job.kind in self.kinds else self.kinds[0]
        commands = self.steps(
            Job(job.source, job.output.with_suffix(f".{native}"), native, job.landscape, job.source_dir)
        )
        if native == "svg" and job.kind == "png":
            commands.append(_svg_to_png(job))
        return commands


def _mermaid(job: Job) -> list[Command]:
    # mermaid-cli 12 replaced --width and --height with --size, the longest side of the picture. mermaid.json
    # turns useMaxWidth off, so a diagram keeps its natural size and only a larger one is shrunk to --size.
    size = MERMAID_WIDTH["landscape" if job.landscape else "portrait"]
    command = ["mmdc", "-i", job.source, "-o", job.output, "-p", PUPPETEER, "-c", TOOLS / "mermaid.json"]
    command += ["--backgroundColor", "white", "--size", str(size), "--iconPacksNamesAndUrls"]
    command += [f"{pack}#file:///opt/node/node_modules/@iconify-json/{pack}/icons.json" for pack in ICON_PACKS]
    if job.kind == "png":
        command += ["--scale", "2"]
    return [command]


def _plantuml(job: Job) -> list[Command]:
    # PlantUML writes next to its input, under the input's name
    return [["plantuml", "-charset", "UTF-8", f"-t{job.kind}", job.source]]


def _dot(job: Job) -> list[Command]:
    command = ["dot", f"-T{job.kind}", job.source, "-o", job.output]
    return [command + [f"-Gdpi={DPI}"] if job.kind == "png" else command]


def _bpmnt(job: Job) -> list[Command]:
    command = ["bpmn-text", "build", job.source, "-f", job.kind, "-o", job.output]
    return [command + ["--scale", str(DPI // 96)] if job.kind == "png" else command]


def _archt(job: Job) -> list[Command]:
    # arch-text compiles to an Excalidraw scene, then exports the scene; both pictures keep the scene inside them
    scene = job.output.with_suffix(".excalidraw")
    export = ["arch-text", "export", scene, "-f", job.kind, "-o", job.output]
    if job.kind == "png":
        export += ["--scale", str(DPI // 96)]
    return [["arch-text", "build", job.source, "-o", scene], export]


def _blockdiag(tool: str) -> Callable[[Job], list[Command]]:
    return lambda job: [[tool, "-T", "png", "-o", job.output, job.source]]


def _vega(tool: str) -> Callable[[Job], list[Command]]:
    return lambda job: [[tool, job.source, job.output]]


RENDERERS: tuple[Renderer, ...] = (
    Renderer("mermaid", ("mermaid",), ".mmd", ("png", "svg"), _mermaid),
    Renderer(
        "plantuml",
        ("plantuml", "puml"),
        ".puml",
        ("png", "svg"),
        _plantuml,
        needs_source_dir=True,
        environment=lambda folder: {"JAVA_TOOL_OPTIONS": f"-Dplantuml.include.path={folder}"},
        cacheable=lambda text: "!include" not in text,  # an included file can change without the diagram changing
    ),  # fmt: skip
    Renderer("dot", ("dot", "graphviz"), ".dot", ("png", "svg"), _dot),
    Renderer("ditaa", ("ditaa",), ".ditaa", ("png",), lambda job: [["ditaa", job.source, job.output]]),
    *(
        Renderer(tool, (tool,), ".diag", ("png",), _blockdiag(tool))
        for tool in ("blockdiag", "seqdiag", "actdiag", "nwdiag", "packetdiag", "rackdiag")
    ),
    Renderer(
        "wavedrom",
        ("wavedrom",),
        ".json",
        ("svg",),
        lambda j: [["wavedrom-cli", "--input", j.source, "--svg", j.output]],
    ),
    Renderer(
        "bytefield-svg",
        ("bytefield-svg",),
        ".edn",
        ("svg",),
        lambda j: [["bytefield-svg", "--source", j.source, "--output", j.output]],
    ),  # fmt: skip
    Renderer(
        "pikchr",
        ("pikchr",),
        ".pikchr",
        ("svg",),
        lambda j: [["python3", TOOLS / "pikchr_render.py", j.source, j.output]],
    ),
    Renderer(
        "railroad",
        ("railroad",),
        ".railroad",
        ("svg",),
        lambda j: [["python3", TOOLS / "railroad_render.py", j.source, j.output]],
    ),  # fmt: skip
    Renderer("bpmnt", ("bpmnt",), ".bpmnt", ("svg", "png"), _bpmnt),
    Renderer("archt", ("archt",), ".archt", ("svg", "png"), _archt),
    Renderer("wireviz", ("wireviz",), ".yml", ("svg",), lambda j: [["wireviz", "-f", "s", j.source]]),
    Renderer("vega-lite", ("vega-lite",), ".json", ("svg",), _vega("vl2svg")),
    Renderer("vega", ("vega",), ".json", ("svg",), _vega("vg2svg")),
    # Specialist libraries, from a written form that techwright reads (declarative.py); no code of the fence runs
    Renderer(
        "circuit", ("circuit",), ".json", ("svg",),
        lambda j: [["python3", TOOLS / "circuit_render.py", j.source, j.output]], translate=translate_circuit,
    ),
    Renderer(
        "chess", ("chess",), ".json", ("svg",),
        lambda j: [["python3", TOOLS / "chess_render.py", j.source, j.output]], translate=translate_chess,
    ),
    Renderer(
        "music", ("music", "abc"), ".abc", ("svg",),
        lambda j: [["node", TOOLS / "music_render.js", j.source, j.output, PUPPETEER]],
        env={"NODE_PATH": "/opt/node/node_modules"}, translate=translate_music,
    ),
)  # fmt: skip
# The fences of the optional science image: a written form techwright reads, drawn by science_render.py
SCIENCE_FENCES = (
    "molecule", "phylogeny", "ternary", "seq-logo", "upset", "smith", "plasmid", "gene-locus", "cie", "sun-path",
    "thermo-cycle",
)  # fmt: skip


def _science(fence: str) -> Renderer:
    return Renderer(
        fence, (fence,), ".json", ("svg",),
        lambda j: [["python3", TOOLS / "science_render.py", j.source, j.output]],
        translate=getattr(declarative, "translate_" + fence.replace("-", "_")), image="science",
    )  # fmt: skip


RENDERERS = RENDERERS + tuple(_science(fence) for fence in SCIENCE_FENCES)
BY_FENCE: dict[str, Renderer] = {fence: renderer for renderer in RENDERERS for fence in renderer.fences}
