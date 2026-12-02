"""``techwright poster``: Markdown to one self-contained HTML poster."""

from __future__ import annotations

import base64
import json
import os
import re
import types
import urllib.error
import textwrap
from pathlib import Path

import jsonschema
import pytest
import yaml

import techwright

from techwright import poster_blocks
from techwright.app import main
from techwright.config import ConfigError, parse_config
from techwright.errors import ConversionError, ToolFailed
from techwright.poster import PosterError, build, print_pdf, write_poster
from techwright.poster_themes import ThemeError

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'

POSTER = textwrap.dedent(
    """\
    ---
    title: Smart Gas Meter
    subtitle: How the valve decides
    byline: A. Author
    footer-left: G460
    footer-right: October 2026
    paper: a2
    ---

    ## Key figures {.stats}

    | Value | Label |
    |---|---|
    | 12 | Months |
    | 3 | Windows |

    ## Introduction {.abstract}

    The meter closes its **valve** on credit.

    ## 1. Valve: when it closes

    Text with `code`.

    ```mermaid
    graph LR; A-->B
    ```

    Fig. 1 The valve states.

    ```cards cols=2 style=top
    Credit | Supply on | green
    Debt | Supply off | red
    ```

    > Never open the valve remotely.

    ## 2. Screens

    ```lcd
    C 0012.340m3
    Gas ON
    -- Credit, supply on
    ```

    ```figure
    @segments
    title: Day
    5 | Unavailable | | blue
    3 | Available | detail | navy
    +++
    @flow
    [OPEN|navy] -closure-> [CLOSED|red]
    +++
    @lanes
    Window 1 | *Scheduled wake-up | Consumer wake-up
    A note under the lanes.
    ```

    ## In short {.summary}

    The valve is safe.

    ### Safe

    It fails closed.
    """
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test downloads the web fonts that a PDF gets: those that print one see them as unavailable."""
    monkeypatch.setattr("techwright.poster.web_faces", lambda *args, **kwargs: None)


@pytest.fixture
def drawn(tmp_path, monkeypatch):
    """Diagrams drawn without the tool container: each one is a small PNG, and the text it got is kept."""
    texts = []

    def draw(runtime, renderer, text, kind, landscape, source_dir):
        texts.append((renderer.name, text, kind))
        picture = tmp_path / f"diagram{len(texts)}.{kind}"
        picture.write_bytes(PNG if kind == "png" else SVG)
        return picture

    monkeypatch.setattr(poster_blocks, "draw_cached", draw)
    return texts


def write(tmp_path, text=POSTER):
    path = tmp_path / "poster.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_page_has_every_part_of_the_poster(tmp_path, drawn):
    page, ctx = build(write(tmp_path), lambda: object())
    assert "<title>Smart Gas Meter</title>" in page
    assert '<div class="subtitle">How the valve decides</div>' in page
    assert '<div class="stat"><b>12</b><span>Months</span></div>' in page
    assert '<div class="abstract s-box"><p>The meter closes its <strong>valve</strong> on credit.</p>' in page
    assert "1. Valve: <span>when it closes</span>" in page
    assert '<p class="caption">Fig. 1 The valve states.</p>' in page
    assert 'class="cards" style="grid-template-columns:repeat(2,minmax(0,1fr))"' in page
    assert "border-top:4px solid #2e6b3a" in page
    assert "<blockquote>" in page
    assert (
        '<div class="lcd"><div class="scr"><div>C 0012.340m3</div><div>Gas ON</div></div><div class="cap">Credit, supply on</div>'
        in page
    )
    assert '<div class="fig-title">Day</div>' in page and 'class="bar" style="min-height:64px"' in page
    assert 'rx="5" fill="#a3322b"/>' in page and 'font-weight="700">CLOSED</text>' in page
    assert '<div class="cell fill">Scheduled wake‑up</div>' in page
    assert '<div class="fig-notes"><p>A note under the lanes.</p>' in page
    assert '<div class="banner">The valve is safe.</div>' in page and "<h3>Safe</h3>" in page
    assert '<b class="fl">G460</b><span class="fc"></span><span class="fr">October 2026</span>' in page
    assert "size:420mm 594mm" in page
    assert (ctx.n, ctx.failed) == (1, 0)


def test_a_heading_line_inside_a_code_fence_is_not_a_heading(tmp_path, drawn):
    text = textwrap.dedent(
        """\
        ---
        title: Fences
        ---

        ## 1. Status

        ```terminal title="git"
        $ git status -sb
        ## main
        ```

        ````text
        ### not a block
        # not a title
        ````

        ## In short {.summary}

        Banner.

        ```text
        ### still not a block
        ```

        ### Real block

        Text.
        """
    )
    page, _ = build(write(tmp_path, text), lambda: object())
    assert page.count("<h2>") == 1 and "## main" in page  # one section, with the output line inside it
    assert "### not a block" in page and "# not a title" in page
    assert "<h3>Real block</h3>" in page and "<h3>still not a block</h3>" not in page
    assert "### still not a block" in page
    assert "<title>Fences</title>" in page


def test_a_diagram_is_drawn_as_svg_with_the_poster_theme_and_embedded(tmp_path, drawn):
    page, _ = build(write(tmp_path), lambda: object())
    [(name, text, kind)] = drawn
    assert (name, kind) == ("mermaid", "svg")  # vector, so it prints sharp like the rest of the poster
    assert text.startswith("---\nconfig: {") and text.endswith("---\ngraph LR; A-->B")
    config = yaml.safe_load(text.split("---\n")[1])["config"]  # front matter, not %%{init}%%, which drops a quoted font
    assert config["theme"] == "base" and config["themeVariables"]["fontFamily"].startswith("'Source Serif 4'")
    assert f'src="data:image/svg+xml;base64,{base64.b64encode(SVG).decode()}"' in page


def test_a_tool_that_draws_only_png_gives_a_png(tmp_path, drawn):
    page, _ = build(write(tmp_path, "## A\n\n```ditaa\n+--+\n```\n"), lambda: object())
    assert drawn[0][2] == "png" and 'src="data:image/png;base64,' in page


def test_a_mermaid_diagram_with_its_own_theme_keeps_it(tmp_path, drawn):
    build(
        write(
            tmp_path,
            "## A\n\n```mermaid\n%%{init: {}}%%\ngraph LR; A-->B\n```\n\n```mermaid\n---\nconfig: {look: classic}\n---\ngraph LR; C-->D\n```\n",
        ),
        lambda: object(),
    )
    assert drawn[0][1] == "%%{init: {}}%%\ngraph LR; A-->B"
    assert drawn[1][1] == "---\nconfig: {look: classic}\n---\ngraph LR; C-->D"


def test_a_poster_without_diagrams_does_not_start_the_container(tmp_path, drawn):
    def connect():
        raise AssertionError("the container was started")

    page, ctx = build(write(tmp_path, "## A\n\nNo diagrams.\n"), connect)
    assert "No diagrams." in page and ctx.n == 0


def test_a_broken_diagram_is_shown_as_code_and_the_poster_is_still_built(tmp_path, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise ToolFailed("mmdc", 1, "Parse error on line 1\nmore detail")

    monkeypatch.setattr(poster_blocks, "draw_cached", fail)
    page, ctx = build(write(tmp_path), lambda: object())
    assert ctx.failed == 1
    assert "<pre><code>graph LR; A--&gt;B</code></pre>" in page
    assert "mermaid diagram could not be rendered: Parse error on line 1" in page
    assert "mermaid diagram not rendered: Parse error on line 1" in caplog.text


def test_a_local_picture_is_embedded(tmp_path, drawn):
    (tmp_path / "logo.png").write_bytes(PNG)
    page, _ = build(write(tmp_path, "## A\n\n![Logo](logo.png)\n"), lambda: object())
    assert 'src="data:image/png;base64,' in page and "logo.png" not in page


def test_an_svg_picture_is_embedded_and_a_script_link_is_not(tmp_path, drawn):
    (tmp_path / "board.svg").write_bytes(SVG)
    page, _ = build(write(tmp_path, "## A\n\n![Board](board.svg)\n\n[Run](javascript:alert(1))\n"), lambda: object())
    assert '<img src="data:image/svg+xml;base64,' in page and "board.svg" not in page
    assert 'href="javascript:' not in page


@pytest.mark.parametrize(
    "text, message",
    [("No sections here.\n", "no sections found"), ("---\npaper: b5\n---\n## A\n\nText.\n", "paper must be one of")],
)
def test_a_poster_that_cannot_be_built_is_an_error(tmp_path, text, message):
    with pytest.raises(PosterError, match=message):
        build(write(tmp_path, text), lambda: object())


def test_the_command_writes_the_page_next_to_the_markdown(tmp_path, drawn, monkeypatch, capsys):
    monkeypatch.setattr("techwright.poster_cli.connect", lambda settings: object())
    source = write(tmp_path)
    assert main(["poster", str(source)]) == 0
    assert (tmp_path / "poster.html").read_text(encoding="utf-8").startswith("<!doctype html>")
    assert "(1 diagrams, 0 failed)" in capsys.readouterr().out
    assert main(["poster", str(source), "-o", str(tmp_path / "out.html")]) == 0
    assert (tmp_path / "out.html").is_file()


@pytest.mark.parametrize(
    "spelling", ["./poster.md", "sub/../poster.md"] + ([".\\poster.md"] if os.name == "nt" else [])
)
def test_a_file_is_found_however_its_path_is_written(tmp_path, drawn, monkeypatch, spelling):
    monkeypatch.setattr("techwright.poster_cli.connect", lambda settings: object())
    write(tmp_path)
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path)
    assert main(["poster", spelling]) == 0
    assert (tmp_path / "poster.html").is_file()


def test_help_as_a_word(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for words in (["poster", "help"], ["help", "poster"]):
        with pytest.raises(SystemExit) as stop:
            main(words)
        assert stop.value.code == 0 and "usage: techwright poster" in capsys.readouterr().out


def test_the_command_reports_a_missing_file(tmp_path, capsys):
    assert main(["poster", str(tmp_path / "missing.md")]) == 1
    assert "not found" in capsys.readouterr().err


EXAMPLES = Path(__file__).parent.parent / "examples" / "poster"


@pytest.mark.parametrize(
    "name, title",
    [
        ("poster", "SN-100 Sensor Node"),
        ("landscape", "Commissioning an SN-100 network"),
        ("release", "SN-100 firmware 2.1"),
        ("reliability", "SN-100 field reliability review, Q3 2026"),
    ],
)
def test_the_example_posters_build(drawn, monkeypatch, name, title):
    monkeypatch.setattr("techwright.poster.git_version", lambda folder: "v1.0-3-gabc1234")
    page, ctx = build(EXAMPLES / f"{name}.md", lambda: object())
    assert f"<title>{title}</title>" in page
    assert ctx.failed == 0
    assert "image not found" not in page and "](" not in page.split("</style>", 1)[1], (
        "every picture and link is embedded or rendered"
    )


def test_an_example_poster_built_on_its_own_has_the_layout_it_was_written_for(drawn):
    page, _ = build(EXAMPLES / "landscape.md", lambda: object())  # as techwright poster poster/landscape.md does
    assert 'class="poster landscape"' in page and "size:841mm 594mm" in page


def test_the_reliability_example_uses_its_includes_and_conditions(drawn, monkeypatch):
    monkeypatch.setattr("techwright.poster.git_version", lambda folder: "v1.0-3-gabc1234")
    page, _ = build(EXAMPLES / "reliability.md", lambda: object(), {"conditions": {"internal": True}})
    assert "Cost: <span>what the returns cost us</span>" in page and "Customers:" not in page
    assert "rma@example.com" in page and "median-rank regression" in page
    assert [kind for kind, _, _ in drawn] == ["vega-lite", "dot", "plantuml", "ditaa"]
    page, _ = build(EXAMPLES / "reliability.md", lambda: object(), {"conditions": {"internal": False}})
    assert "Customers: <span>what changes for you</span>" in page and "Harbour Cold Chain" not in page


# --- orientation and columns ---------------------------------------------------------------------

SECTIONS = "".join(f"## {n}. Part\n\n{'Words. ' * size}\n\n" for n, size in enumerate((10, 10, 10, 10, 10, 10), 1))


def columns(page):
    return [column.count("<section ") for column in page.split('<div class="col">')[1:]]


def test_a_portrait_poster_is_two_columns_on_a_portrait_page(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\npaper: a3\n---\n" + SECTIONS), lambda: object())
    assert columns(page) == [3, 3]
    assert "size:297mm 420mm" in page and "R=1.4141" in page and 'class="poster portrait"' in page


def test_a_landscape_poster_is_three_columns_on_a_landscape_page(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\norientation: landscape\npaper: a3\n---\n" + SECTIONS), lambda: object())
    assert columns(page) == [2, 2, 2]
    assert "size:420mm 297mm" in page and "R=0.7071" in page and "MIN=1800" in page
    assert f"PAPER={420 / 25.4 * 96}" in page


def test_columns_and_split_choose_the_sections_of_each_column(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\ncolumns: 3\nsplit: 1, 4\n---\n" + SECTIONS), lambda: object())
    assert columns(page) == [1, 4, 1]
    page, _ = build(write(tmp_path, "---\nsplit: 2\n---\n" + SECTIONS), lambda: object())
    assert columns(page) == [2, 4]


def test_fill_spread_makes_every_column_end_level(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\nfill: spread\n---\n" + SECTIONS), lambda: object())
    assert 'class="poster portrait fill-spread"' in page
    assert ".fill-spread .col{justify-content:space-between}" in page
    plain, _ = build(write(tmp_path, SECTIONS), lambda: object())
    assert 'class="poster portrait"' in plain  # the default leaves the layout as it was


def test_there_are_never_more_columns_than_sections(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\ncolumns: 4\n---\n## A\n\nOne.\n\n## B\n\nTwo.\n"), lambda: object())
    assert columns(page) == [1, 1]


@pytest.mark.parametrize(
    "front, message",
    [
        ("orientation: sideways", "orientation must be portrait or landscape"),
        ("columns: two", "columns must be a whole number"),
        ("columns: 0", "columns must be at least 1"),
        ("split: 1, 2", "split needs 1 number"),
        ("split: 6", "leaving at least one"),
        ("width: 100", "width must be at least 400"),
        ("fill: stretch", "fill must be none or spread"),
    ],
)
def test_a_layout_mistake_is_an_error(tmp_path, front, message):
    with pytest.raises(PosterError, match=message):
        build(write(tmp_path, f"---\n{front}\n---\n" + SECTIONS), lambda: object())


# --- themes --------------------------------------------------------------------------------------

BRAND = """\
extends: dark
colours:
  primary: "#0f5e5e"
palette:
  teal: "#0f5e5e"
fonts:
  body: "'Brand Sans', Arial, sans-serif"
  stylesheet: null
logo: logo.svg
"""


def brand(tmp_path, text=BRAND):
    (tmp_path / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (tmp_path / "brand.yml").write_text(text, encoding="utf-8")
    return tmp_path / "brand.yml"


def test_the_default_theme_sets_every_colour_and_loads_the_fonts(tmp_path, drawn):
    page, _ = build(write(tmp_path), lambda: object())
    assert "--primary:#2a3150;" in page and "--font-body:'Source Serif 4'" in page
    assert '<link rel="stylesheet" href="https://fonts.googleapis.com/' in page
    assert "#2a3150}" not in page.split(":root{")[1].split("}", 1)[1]  # the CSS itself has no fixed colours


def test_a_built_in_theme_is_named_in_the_front_matter(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\ntheme: dark\n---\n## A\n\nText.\n"), lambda: object())
    assert "--page:#141923;" in page and "--strong:#f2f4f8;" in page


def test_the_print_theme_uses_installed_fonts(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\ntheme: print\n---\n## A\n\nText.\n"), lambda: object())
    assert "--page:#ffffff;" in page and "fonts.googleapis.com" not in page


def test_a_theme_file_extends_a_built_in_theme_and_brings_a_logo_palette_and_fonts(tmp_path, drawn):
    brand(tmp_path)
    text = "---\ntheme: brand.yml\n---\n## A\n\n```flow\n[Start|teal] -> [End|primary]\n```\n\n```mermaid\ngraph LR; A-->B\n```\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    assert "--primary:#0f5e5e;" in page and "--page:#141923;" in page  # its own colour, and the dark theme's
    assert "--font-body:'Brand Sans', Arial, sans-serif" in page and "fonts.googleapis.com" not in page
    assert '<header class="align-centre logo-left"><img alt="Logo" src="data:image/svg+xml;base64,' in page
    assert page.count('rx="5" fill="#0f5e5e"/>') == 2
    assert '"primaryBorderColor": "#0f5e5e"' in drawn[0][1] and "Brand Sans" in drawn[0][1]


def test_the_front_matter_logo_wins_over_the_themes(tmp_path, drawn):
    brand(tmp_path)
    (tmp_path / "other.png").write_bytes(PNG)
    page, _ = build(write(tmp_path, "---\ntheme: brand.yml\nlogo: other.png\n---\n## A\n\nText.\n"), lambda: object())
    assert 'src="data:image/png;base64,' in page


def test_settings_win_over_the_front_matter_and_the_defaults_come_last(tmp_path, drawn):
    text = "---\ntheme: dark\n---\n## A\n\nText.\n"
    assert "--page:#ffffff;" in build(write(tmp_path, text), lambda: object(), settings={"theme": "print"})[0]
    assert "--page:#141923;" in build(write(tmp_path, text), lambda: object(), defaults={"theme": "print"})[0]
    assert (
        "--page:#ffffff;" in build(write(tmp_path, "## A\n\nText.\n"), lambda: object(), defaults={"theme": "print"})[0]
    )


@pytest.mark.parametrize(
    "text, message",
    [
        ("colours:\n  primery: red\n", "unknown colour 'primery'"),
        ("colours:\n  primary: 'red; x: y'\n", "is not a colour"),
        ("extends: neon\n", "extends 'neon' is not one of"),
        ("fonts:\n  body: '</style>'\n", "a character a font name cannot have"),
        ("fonts:\n  stylesheet: 'javascript:alert(1)'\n", "must be an http or https address"),
        ("logo: missing.png\n", "logo not found"),
        ("colour:\n  primary: red\n", "unknown key 'colour'"),
    ],
)
def test_a_theme_mistake_is_an_error(tmp_path, text, message):
    brand(tmp_path, text)
    with pytest.raises(ThemeError, match=message):
        build(write(tmp_path, "---\ntheme: brand.yml\n---\n## A\n\nText.\n"), lambda: object())


def test_an_unknown_theme_is_an_error(tmp_path):
    with pytest.raises(ThemeError, match="not one of default, dark, print"):
        build(write(tmp_path, "---\ntheme: neon\n---\n## A\n\nText.\n"), lambda: object())


def test_an_unknown_block_colour_is_an_error(tmp_path):
    with pytest.raises(ThemeError, match="'not a colour!' is not a colour"):
        build(write(tmp_path, "## A\n\n```flow\n[Start|not a colour!] -> [End]\n```\n"), lambda: object())


def test_a_section_heading_renders_its_inline_markdown(tmp_path, drawn):
    page, _ = build(write(tmp_path, "## 1. The `gauge` block: **live**\n\nText.\n"), lambda: object())
    assert "<h2>1. The <code>gauge</code> block: <span><strong>live</strong></span></h2>" in page


def test_a_colour_word_the_theme_does_not_have_falls_back_with_a_warning(caplog):
    from techwright.poster_themes import Theme

    theme = Theme()
    assert theme.colour("teal") == "teal" and theme.colour("blue") == theme.palette["blue"]
    # a palette name of another theme would be drawn as no colour at all, so the default is drawn instead
    assert theme.colour("sea", "accent") == theme.colours["accent"]
    assert "'sea' is not a colour of this theme" in caplog.text


def test_the_project_sets_the_default_theme_and_the_command_line_wins(tmp_path, drawn, monkeypatch):
    monkeypatch.setattr("techwright.poster_cli.connect", lambda settings: object())
    brand(tmp_path)
    (tmp_path / "techwright.yml").write_text("poster:\n  theme: brand.yml\n", encoding="utf-8")
    source = write(tmp_path, "## A\n\nText.\n")
    assert main(["poster", str(source)]) == 0
    assert "--primary:#0f5e5e;" in (tmp_path / "poster.html").read_text(encoding="utf-8")
    assert main(["poster", str(source), "--theme", "print"]) == 0
    assert "--page:#ffffff;" in (tmp_path / "poster.html").read_text(encoding="utf-8")


def test_the_poster_section_takes_every_poster_setting(tmp_path):
    with pytest.raises(ConfigError, match="unknown key 'colors' in poster"):
        parse_config({"poster": {"colors": {}}}, tmp_path)
    with pytest.raises(ConfigError, match="poster.colours must be a mapping"):
        parse_config({"poster": {"colours": "red"}}, tmp_path)
    with pytest.raises(ConfigError, match="poster.columns must be a whole number"):
        parse_config({"poster": {"columns": 2.5}}, tmp_path)
    with pytest.raises(ConfigError, match="unknown key 'middle' in poster.footer"):
        parse_config({"poster": {"footer": {"middle": "x"}}}, tmp_path)
    config = parse_config(
        {"poster": {"theme": "brand.yml", "logo": "logo.svg", "footer": {"logos": ["a.png"]}}}, tmp_path
    )
    assert config.poster["theme"] == tmp_path / "brand.yml" and config.poster["logo"] == tmp_path / "logo.svg"
    assert config.poster["footer"]["logos"] == [tmp_path / "a.png"]
    assert parse_config({"poster": {"theme": "dark"}}, tmp_path).poster["theme"] == "dark"


# --- techwright.yml posters ---------------------------------------------------------------------------


def project(tmp_path, posters, defaults=None):
    data = {"posters": posters}
    if defaults:
        data["poster"] = defaults
    (tmp_path / "techwright.yml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_a_poster_of_techwright_yml_has_its_source_output_and_settings(tmp_path):
    config = parse_config(
        {"posters": {"sn100": {"source": "p.md", "orientation": "landscape", "colours": {"primary": "#123456"}}}},
        tmp_path,
    )
    poster = config.posters["sn100"]
    assert (poster.source, poster.output) == (tmp_path / "p.md", tmp_path / "build" / "sn100.html")
    assert poster.settings == {"orientation": "landscape", "colours": {"primary": "#123456"}}
    with pytest.raises(ConfigError, match="posters.x needs a source"):
        parse_config({"posters": {"x": {"orientation": "landscape"}}}, tmp_path)
    with pytest.raises(ConfigError, match="unknown key 'orientaton' in posters.x"):
        parse_config({"posters": {"x": {"source": "p.md", "orientaton": "landscape"}}}, tmp_path)


def test_every_poster_of_techwright_yml_is_built_with_its_entry_over_the_front_matter(
    tmp_path, drawn, monkeypatch, capsys
):
    monkeypatch.setattr("techwright.poster_cli.connect", lambda settings: object())
    monkeypatch.chdir(tmp_path)
    write(
        tmp_path, "---\norientation: portrait\ncolours: {primary: '#111111', accent: '#222222'}\n---\n## A\n\nText.\n"
    )
    project(
        tmp_path,
        {"wall": {"source": "poster.md", "output": "out/wall.html", "orientation": "landscape", "colours": {"primary": "#333333"}},
         "desk": {"source": "poster.md"}},
        defaults={"colours": {"secondary": "#444444", "accent": "#555555"}},
    )  # fmt: skip
    assert main(["poster"]) == 0
    wall = (tmp_path / "out" / "wall.html").read_text(encoding="utf-8")
    desk = (tmp_path / "build" / "desk.html").read_text(encoding="utf-8")
    assert 'class="poster landscape"' in wall and "--primary:#333333;" in wall
    assert "--accent:#222222;" in wall and "--secondary:#444444;" in wall  # front matter over defaults, defaults kept
    assert 'class="poster portrait"' in desk and "--primary:#111111;" in desk
    assert main(["poster", "desk"]) == 0
    assert main(["poster", "nothing"]) == 1
    assert (
        "is not a Markdown file or a poster of techwright.yml. The posters of techwright.yml are: wall, desk"
        in capsys.readouterr().err
    )
    assert main(["poster", "-o", "x.html"]) == 1


def test_without_posters_the_command_asks_for_one(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["poster"]) == 1
    assert "no poster given" in capsys.readouterr().err


def test_the_command_line_sets_variables_and_conditions(tmp_path, drawn, monkeypatch):
    monkeypatch.setattr("techwright.poster_cli.connect", lambda settings: object())
    source = write(tmp_path, "## A\n\nVersion {{version}}.\n\n[[IF: internal]]\nSecret.\n[[ENDIF]]\n")
    assert main(["poster", str(source), "--var", "version=2.1", "--condition", "internal=false"]) == 0
    page = (tmp_path / "poster.html").read_text(encoding="utf-8")
    assert "Version 2.1." in page and "Secret." not in page


# --- techwright syntax --------------------------------------------------------------------------------


def test_includes_conditions_and_variables_from_the_settings(tmp_path, drawn):
    (tmp_path / "part.md").write_text("Included {{name}}.\n", encoding="utf-8")
    (tmp_path / "code.py").write_text("print('hi')\n", encoding="utf-8")
    text = "---\nvariables: {name: text}\nconditions: {internal: true}\n---\n## A\n\n[[INCLUDE: part.md]]\n\n[[INCLUDE-CODE: code.py]]\n\n[[NOT: internal]]\nPublic.\n[[ENDIF]]\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    assert "Included text." in page and "Public." not in page
    assert "<pre><code class=\"language-python\">print('hi')" in page


def test_a_missing_include_is_an_error_with_the_file(tmp_path):
    with pytest.raises(ConversionError, match="included file not found"):
        build(write(tmp_path, "## A\n\n[[INCLUDE: missing.md]]\n"), lambda: object())


def test_captions_callouts_and_word_markers(tmp_path, drawn):
    text = textwrap.dedent(
        """\
        ## A

        [[CAPTION:Figure]] The valve.

        ```dot
        digraph { a -> b }
        ```

        > [!WARNING]
        > Disconnect the battery first.

        > **Tip:** use the app.

        > A plain quote.

        [[LANDSCAPE]]
        [[STYLE:Lead Paragraph]] Lead text.

        [[PAGEBREAK]]

        ```markdown
        [[CAPTION:Figure]] shown as code
        ```
        """
    )
    page, _ = build(write(tmp_path, text), lambda: object())
    assert '<p class="caption"><strong>Figure 1:</strong> The valve.</p>' in page
    assert (
        '<blockquote class="callout warning"><p class="callout-title">Warning</p><p>Disconnect the battery first.</p>'
        in page
    )
    assert '<blockquote class="callout tip">\n<p><strong>Tip:</strong> use the app.</p>' in page
    assert "<blockquote>\n<p>A plain quote.</p>" in page
    assert "<p>Lead text.</p>" in page
    assert "LANDSCAPE" not in page and "pagebreak" not in page and ":::" not in page
    assert "[[CAPTION:Figure]] shown as code" in page


def test_a_front_matter_key_that_is_not_a_setting_is_ignored_with_a_warning(tmp_path, drawn, caplog):
    build(write(tmp_path, "---\nauthor: A. Writer\n---\n## A\n\nText.\n"), lambda: object())
    assert "'author' is not a poster setting, so it is ignored" in caplog.text


def test_front_matter_that_is_not_yaml_is_an_error(tmp_path):
    with pytest.raises(PosterError, match="front matter is not valid YAML"):
        build(write(tmp_path, "---\ntitle: [unclosed\n---\n## A\n\nText.\n"), lambda: object())


# --- layout ---------------------------------------------------------------------------------------


def test_a_wide_section_spans_the_columns_and_splits_them_into_groups(tmp_path, drawn):
    text = "## 1. A\n\nOne.\n\n## 2. B\n\nTwo.\n\n## 3. Wide {.wide colour=red}\n\nAll across.\n\n## 4. C\n\nThree.\n\n## 5. D\n\nFour.\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    assert page.count('<div class="cols"') == 2
    assert '<section class="wide s-bar" style="--c:#a3322b"><h2>3. Wide</h2>' in page
    assert page.index("2. B") < page.index("3. Wide") < page.index("4. C")
    with pytest.raises(PosterError, match="split chooses the columns of one band of sections, and this poster has 2"):
        build(write(tmp_path, "---\nsplit: 1\n---\n" + text), lambda: object())


def test_every_part_is_where_it_is_in_the_file_and_braces_say_what_it_is(tmp_path, drawn):
    text = (
        "## Opening {.abstract colour=navy}\n\nWhy.\n\n## 1. A {.wide}\n\nAll across.\n\n"
        "## Mid-poster figures {.stats}\n\n| Value | Label |\n|---|---|\n| 4 s | Join |\n\n"
        "## 2. B {cols=3}\n\nOne.\n\n## 3. C\n\nTwo.\n\n## 4. D\n\nThree.\n\n"
        "## Bottom line {.summary}\n\nThe point.\n\n## Sources {.references}\n\n1. A paper.\n\n## 5. After {.wide}\n\nLast.\n"
    )
    page = build(write(tmp_path, text), lambda: object())[0].split("<main>", 1)[1]
    order = ['<div class="abstract s-box" style="--c:#2a3150"><p>Why.', "1. A", '<div class="stats s-strip">', '<div class="cols"',
             '<div class="banner">The point.', "<b>Sources</b>", "5. After"]  # fmt: skip
    assert [page.index(part) for part in order] == sorted(page.index(part) for part in order)
    assert page.count('<div class="col">') == 3, "the band takes cols=3 from one of its sections"
    assert "Opening" not in page and "Mid-poster figures" not in page and "Bottom line" not in page


def test_every_kind_of_section_takes_a_style_and_a_colour(tmp_path, drawn):
    text = (
        "## Figures {.stats style=tiles colour=teal}\n\n| Value | Label |\n|---|---|\n| 4 s | Join |\n\n"
        "## Why {.abstract style=quote colour=coral}\n\nBecause.\n\n"
        "## 1. A {style=card colour=amber}\n\nOne.\n\n## 2. B {style=line}\n\nTwo.\n\n"
        "## In short {.summary style=line colour=navy}\n\nThe point.\n\n### Then\n\nMore.\n\n"
        "## Sources {.references style=list colour=grey}\n\n1. A paper.\n"
    )
    page = build(write(tmp_path, "---\npalette: {teal: '#0f5e5e', coral: '#e8684a'}\n---\n" + text), lambda: object())[
        0
    ]
    body = page.split("<main>", 1)[1]
    assert '<div class="stats s-tiles" style="--c:#0f5e5e">' in body
    assert '<div class="abstract s-quote" style="--c:#e8684a"><p>Because.' in body
    assert (
        '<section class="s-card" style="--c:#b4540a"><h2>1. A</h2>' in body
        and '<section class="s-line"><h2>2. B</h2>' in body
    )
    assert '<div class="summary s-line" style="--c:#2a3150"><div class="banner">The point.</div>' in body
    assert '<div class="refs s-list" style="--c:#4a4f5c"><b>Sources</b>' in body
    css = page.split("<style>", 1)[1]
    for rule in (
        "section.s-card{",
        ".stats.s-tiles .stat{background:var(--c,var(--primary))",
        ".abstract.s-quote{",
        ".summary.s-line .block{",
        ".refs.s-list ol",
    ):
        assert rule in css, rule


def test_a_style_a_kind_of_section_does_not_have_is_an_error_that_lists_its_own(tmp_path, drawn):
    with pytest.raises(PosterError, match=r"style=tiles; a section takes style= bar, line, card, plain"):
        build(write(tmp_path, "## A {style=tiles}\n\nText.\n"), lambda: object())
    with pytest.raises(PosterError, match=r"style=card; a .abstract section takes style= box, quote, outline, plain"):
        build(write(tmp_path, "## Why {.abstract style=card}\n\nText.\n\n## A\n\nOne.\n"), lambda: object())


def test_the_old_names_are_ordinary_sections_now(tmp_path, drawn):
    page, _ = build(write(tmp_path, "## Stats\n\nNot a strip.\n\n## Summary\n\nNot a banner.\n"), lambda: object())
    assert "<h2>Stats</h2>" in page and "<h2>Summary</h2>" in page and 'class="stats"' not in page.split("<main>")[1]


@pytest.mark.parametrize(
    "heading, message",
    [
        ("## A {.stats .summary}", "has two roles, .stats and .summary"),
        ("## A {cols=0}", "has cols=0; it must be a whole number of at least 1"),
    ],
)
def test_a_heading_attribute_mistake_is_an_error(tmp_path, drawn, heading, message):
    with pytest.raises(PosterError, match=message):
        build(write(tmp_path, f"{heading}\n\nText.\n"), lambda: object())


def test_a_band_asks_for_one_number_of_columns_and_roles_take_no_layout(tmp_path, drawn, caplog):
    with pytest.raises(PosterError, match="asks for 2 and 3 columns. Give cols= once"):
        build(write(tmp_path, "## A {cols=2}\n\nOne.\n\n## B {cols=3}\n\nTwo.\n"), lambda: object())
    build(write(tmp_path, "## Intro {.abstract .wide cols=2}\n\nWhy.\n\n## A\n\nOne.\n"), lambda: object())
    assert "is .abstract, which is always full width, so wide is ignored" in caplog.text


def test_an_unknown_heading_attribute_is_a_warning(tmp_path, drawn, caplog):
    page, _ = build(write(tmp_path, "## A {.narrow}\n\nText.\n"), lambda: object())
    assert "<h2>A</h2>" in page and "has '.narrow', which a poster does not use" in caplog.text


def test_the_header_aligns_and_puts_the_logo_on_either_side_or_none(tmp_path, drawn):
    (tmp_path / "logo.png").write_bytes(PNG)
    base = "logo: logo.png\n"
    page, _ = build(
        write(tmp_path, f"---\n{base}header: {{align: left, logo: right}}\n---\n## A\n\nText.\n"), lambda: object()
    )
    assert '<header class="align-left logo-right"><img alt="Logo"' in page
    page, _ = build(write(tmp_path, f"---\n{base}header: {{logo: none}}\n---\n## A\n\nText.\n"), lambda: object())
    assert '<header class="align-centre"><h1>' in page
    with pytest.raises(PosterError, match="align must be centre or left, not 'middle'"):
        build(write(tmp_path, "---\nheader: {align: middle}\n---\n## A\n\nText.\n"), lambda: object())


def test_the_footer_has_three_texts_logos_and_a_qr_code(tmp_path, drawn):
    (tmp_path / "a.png").write_bytes(PNG)
    text = "---\nfooter: {left: '**SN-100**', centre: Middle, right: Right, logos: [a.png], qr: 'https://example.com/sn100', qr-label: Scan me}\n---\n## A\n\nText.\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    assert (
        '<b class="fl"><strong>SN-100</strong></b><span class="fc">Middle</span><span class="fr">Right</span>' in page
    )
    assert '<div class="logos"><img alt="Logo" src="data:image/png;base64,' in page
    assert '<div class="fqr"><svg' in page and "<span>Scan me</span>" in page
    with pytest.raises(PosterError, match="footer logo not found"):
        build(write(tmp_path, "---\nfooter: {logos: [missing.png]}\n---\n## A\n\nText.\n"), lambda: object())


def test_the_old_footer_keys_still_work(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\nfooter-left: L\nfooter-right: R\n---\n## A\n\nText.\n"), lambda: object())
    assert '<b class="fl">L</b>' in page and '<span class="fr">R</span>' in page


# --- blocks ---------------------------------------------------------------------------------------


def test_stats_show_a_trend_whose_colour_follows_its_direction_or_verdict(tmp_path, drawn):
    text = "## Figures {.stats}\n\n| Value | Label | Change | Verdict |\n|---|---|---|---|\n| 5 y | Life | +14 % | |\n| 4 s | Join | -7 s | good |\n| 3 | Faults | +1 | bad |\n| 2 | Same | 0 | |\n\n## A\n\nText.\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    assert '<em class="trend good">▲ +14 %</em>' in page
    assert '<em class="trend good">▼ -7 s</em>' in page
    assert '<em class="trend bad">▲ +1</em>' in page
    assert '<em class="trend good">▶ 0</em>' in page


def test_a_timeline_is_a_row_or_a_column_of_milestones(tmp_path, drawn):
    code = "Jan 2026 | Design | frozen | coral\nMar 2026 | Pilot"
    page, _ = build(
        write(tmp_path, f"## A\n\n```timeline\n{code}\n```\n\n```timeline vertical\n{code}\n```\n"), lambda: object()
    )
    assert '<i style="background:coral"></i><b>Jan 2026</b><span>Design</span><small>frozen</small>' in page
    assert '<i style="background:#4a7fc1"></i><b>Mar 2026</b><span>Pilot</span></div>' in page  # the accent by default
    assert '<div class="timeline vertical">' in page


@pytest.mark.parametrize("kind", ["column", "bar", "line"])
def test_a_chart_is_svg_in_the_theme_colours(tmp_path, drawn, kind):
    code = f'```chart type={kind} title="Messages a day" unit=" msg"\nseries: 2.0, 2.1\nMon | 1440 | 900\nTue | 1440 | -50\n```'
    page, _ = build(write(tmp_path, f"## A\n\n{code}\n"), lambda: object())
    svg = page.split('<svg class="chart"', 1)[1].split("</svg>", 1)[0]
    assert '<div class="fig-title">Messages a day</div>' in page
    assert "#3f74b8" in svg and "#2a3150" in svg  # secondary, then primary (accent is too like secondary)
    assert ">2.0</text>" in svg and ">2.1</text>" in svg and ">Mon</text>" in svg


def chart_svg(tmp_path, options, rows="series: Measured, Target\nQ1 | 2.9 | 2.5\nQ2 | 2.7 | 2.5\nQ3 | 2.6 | 2.5"):
    page, _ = build(write(tmp_path, f"## A\n\n```chart {options}\n{rows}\n```\n"), lambda: object())
    return page.split('<svg class="chart"', 1)[1].split("</svg>", 1)[0]


def test_a_line_chart_takes_min_step_values_markers_area_dashed_and_an_axis_title(tmp_path, drawn):
    svg = chart_svg(
        tmp_path,
        'type=line min=2 max=3 step=0.25 values=last unit=" V" area=yes markers=no dashed=Target axis="Cell (V)"',
    )
    assert [label for label in re.findall(r'text-anchor="end"[^>]*>([\d.]+)</text>', svg)] == [
        "2",
        "2.25",
        "2.5",
        "2.75",
        "3",
    ]
    assert re.findall(r">([\d.]+ V)</text>", svg) == ["2.6 V", "2.5 V"], "only the last value of each series"
    assert "<circle" not in svg and svg.count("<polygon") == 2 and svg.count('stroke-dasharray="10 6"') == 1
    assert "rotate(-90" in svg and ">Cell (V)</text>" in svg
    labels = re.findall(r'y="([\d.]+)" text-anchor="middle"[^>]*>(2\.\d) V</text>', svg)
    assert float(labels[1][0]) - float(labels[0][0]) >= 16, "two labels at one point do not overlap"
    svg = chart_svg(tmp_path, "type=line")
    assert svg.count("<circle") == 6 and "<polygon" not in svg and " V</text>" not in svg, "markers, no area, no values"


def test_column_and_bar_values_can_be_left_out_and_their_axis_named(tmp_path, drawn):
    assert re.findall(r">([\d.]+)</text>", chart_svg(tmp_path, "type=column values=none step=1")) == [
        "0",
        "1",
        "2",
        "3",
        "4",
        "5",
    ]
    svg = chart_svg(tmp_path, 'type=bar values=last axis="Charge (uC)"')
    assert re.findall(r">([\d.]+)</text>", svg) == ["2.6", "2.5"] and ">Charge (uC)</text>" in svg


@pytest.mark.parametrize(
    "options, message",
    [
        ("type=column min=1", "chart min is only for a line chart \\(a bar that does not start at zero misleads\\)"),
        ("type=bar area=yes", "chart area is only for a line chart"),
        ("type=line min=3 max=2", r"max \(2\) must be above min \(3\)"),
        ("type=line step=0.01", "no more than 20 steps"),
        ("type=line values=some", "chart values must be one of all, last, none"),
        ("type=line min=low", "chart min must be a number"),
    ],
)
def test_a_chart_option_mistake_is_an_error(tmp_path, options, message):
    with pytest.raises(PosterError, match=message):
        chart_svg(tmp_path, options)


@pytest.mark.parametrize(
    "code, message",
    [
        ("```chart type=pie\nA | 1\n```", "chart type must be one of column, bar, line"),
        ("```chart\nA | lots\n```", "needs numbers after the label"),
        ("```chart\nA\n```", "has no value"),
        ("```chart\n```", "at least one"),
        ("```qr\n```", "needs the text or address"),
        ("```lcd cols=0\nA\n```", "cols must be a whole number of at least 1"),
    ],
)
def test_a_block_mistake_is_an_error(tmp_path, code, message):
    with pytest.raises(PosterError, match=message):
        build(write(tmp_path, f"## A\n\n{code}\n"), lambda: object())


def test_steps_are_numbered_from_start_in_columns_with_their_colours(tmp_path, drawn):
    code = "```steps cols=2 start=3\nFit the gateway | Before any node\nJoin | | coral\n```"
    page, _ = build(write(tmp_path, f"## A\n\n{code}\n"), lambda: object())
    assert '<ol class="steps" start="3" style="grid-template-columns:repeat(2,minmax(0,1fr))">' in page
    assert (
        '<b class="num" style="background:#2a3150">3</b><div><div class="ch">Fit the gateway</div><div class="ct">Before any node</div>'
        in page
    )
    assert '<b class="num" style="background:coral">4</b><div><div class="ch">Join</div></div>' in page


def test_a_gallery_embeds_its_pictures_with_captions_cropped_to_one_height(tmp_path, drawn):
    (tmp_path / "a.png").write_bytes(PNG)
    (tmp_path / "b.svg").write_bytes(SVG)
    page, _ = build(
        write(tmp_path, "## A\n\n```gallery height=160\na.png | The *gateway*\nb.svg\n```\n"), lambda: object()
    )
    assert '<div class="gallery" style="grid-template-columns:repeat(2,minmax(0,1fr))">' in page
    assert (
        '<img alt="The gateway" src="data:image/png;base64,' in page
        and "<figcaption>The <em>gateway</em></figcaption>" in page
    )
    assert 'src="data:image/svg+xml;base64,' in page and 'alt="b"' in page
    assert page.count('style="height:160px;object-fit:cover"') == 2


@pytest.mark.parametrize(
    "code, message",
    [
        ("```steps\n```", "a steps block needs at least one"),
        ("```steps cols=two\nA\n```", "cols must be a whole number of at least 1, not 'two'"),
        ("```gallery\nmissing.png | Gone\n```", "the gallery picture missing.png is not there"),
        ("```gallery height=0\nmissing.png\n```", "height must be a whole number of at least 1"),
    ],
)
def test_a_steps_or_gallery_mistake_is_an_error(tmp_path, code, message):
    with pytest.raises(PosterError, match=message):
        build(write(tmp_path, f"## A\n\n{code}\n"), lambda: object())


def block(tmp_path, code):
    page, _ = build(write(tmp_path, f"## A\n\n{code}\n"), lambda: object())
    return page.split("<main>", 1)[1]


def test_progress_bars_fill_towards_their_targets_and_say_when_they_are_met(tmp_path, drawn):
    html = block(tmp_path, '```progress unit=" nodes"\nJoined | 48 | 50\nLabelled | 1,200 | 1,000\n```')
    assert "<span>Joined</span><b>48 nodes of 50 nodes</b>" in html and "width:96.0%;background:#4a7fc1" in html
    assert "<b>1,200 nodes of 1,000 nodes &#10003;</b>" in html and "width:100.0%;background:#2e6b3a" in html, (
        "capped, and met"
    )
    html = block(
        tmp_path, "```progress better=lower show=percent\nReturn rate | 0.51 | 0.50\nDead on arrival | 0.1 | 0.5\n```"
    )
    assert "<b>102 %</b>" in html and "background:#a3322b" in html, "over a ceiling is bad news"
    assert "<b>20 % &#10003;</b>" in html


def test_a_checklist_has_done_open_and_failed_items(tmp_path, drawn):
    html = block(
        tmp_path,
        "```checklist cols=2\n[x] Signal -95 dBm or better\n[ ] Label photo\n[!] First reading within *2 min*\n```",
    )
    assert '<ul class="checklist" style="grid-template-columns:repeat(2,minmax(0,1fr))">' in html
    assert '<li class="done"><span class="box">&#10003;</span><span>Signal -95 dBm or better</span></li>' in html
    assert '<li class="open"><span class="box"></span><span>Label photo</span></li>' in html
    assert (
        '<li class="failed"><span class="box">&#10007;</span><span>First reading within <em>2 min</em></span></li>'
        in html
    )


def test_compare_puts_a_header_over_matched_rows_and_stresses_the_last_column(tmp_path, drawn):
    html = block(
        tmp_path, "```compare\n| Firmware 2.0 | Firmware 2.1\nJoin | 11 s | 4 s\nMessages a day | 1,440 | 610\n```"
    )
    assert "grid-template-columns:minmax(0,1.2fr) repeat(2,minmax(0,1fr))" in html
    assert '<div class="cmp-h">Firmware 2.0</div><div class="cmp-h last">Firmware 2.1</div>' in html
    assert '<div class="cmp-l">Join</div><div class="cmp-v">11 s</div><div class="cmp-v last">4 s</div>' in html


def test_people_have_their_photo_or_their_initials(tmp_path, drawn):
    (tmp_path / "jp.png").write_bytes(PNG)
    html = block(
        tmp_path,
        "```people\nJaya Patel | Product engineering | jp@example.com | jp.png\nRuth Osei-Mensah | Field support\n```",
    )
    assert '<div class="person"><img alt="Jaya Patel" src="data:image/png;base64,' in html
    assert '<div class="ch">Jaya Patel</div><div>Product engineering</div><div>jp@example.com</div>' in html
    assert (
        '<b style="background:#2a3150">RO</b><div><div class="ch">Ruth Osei-Mensah</div><div>Field support</div></div>'
        in html
    )
    assert 'style="grid-template-columns:repeat(2,minmax(0,1fr))"' in html


def test_highlights_show_figures_in_large_type_in_their_colours(tmp_path, drawn):
    html = block(tmp_path, "```highlight\n0 | Failed updates | in 200 pilot nodes | good\n4 s | Typical join\n```")
    assert (
        '<div class="hl" style="border-color:#2e6b3a"><b style="color:#2e6b3a">0</b><span>Failed updates</span><small>in 200 pilot nodes</small></div>'
        in html
    )
    assert (
        '<div class="hl" style="border-color:#4a7fc1"><b style="color:#4a7fc1">4 s</b><span>Typical join</span></div>'
        in html
    )


@pytest.mark.parametrize(
    "code, message",
    [
        ("```progress\nJoined | 48\n```", "each line of a progress block is 'Label | value | target'"),
        ("```progress\nJoined | many | 50\n```", "a progress value 'many' is not a number"),
        ("```progress\nJoined | 4 | 0\n```", "target of 'Joined' must be above zero"),
        ("```checklist\n- Signal\n```", r"starts \[x\], \[ \] or \[!\], not '- Signal'"),
        ("```compare\nJoin | 11 s | 4 s\n```", "starts with a header such as"),
        ("```compare\n| A | B\nJoin | 11 s\n```", "needs 3 cells, as its header has"),
        ("```people\nJaya | Eng | | gone.jpg\n```", "the photo gone.jpg of Jaya is not there"),
        ("```highlight\n```", "a highlight block needs at least one"),
    ],
)
def test_a_new_block_mistake_is_an_error(tmp_path, code, message):
    with pytest.raises(PosterError, match=message):
        build(write(tmp_path, f"## A\n\n{code}\n"), lambda: object())


@pytest.mark.parametrize("info, columns", [("lcd", 3), ("lcd cols=2", 2), ("lcd cols=6", 6)])
def test_lcd_screens_in_columns_and_rows(tmp_path, drawn, info, columns):
    screens = "\n\n".join(f"SCREEN {n}\n-- Caption {n}" for n in range(1, 7))  # six screens
    page, _ = build(write(tmp_path, f"## A\n\n```{info}\n{screens}\n```\n"), lambda: object())
    # at most that many a row; "SCREEN 1" is 8 letters, so no screen is narrower than 8 * 8.8 + 28 px
    track = f"minmax(min(100%,max(98px,calc((100% - {(columns - 1) * 10}px) / {columns}))),1fr)"
    assert f'<div class="lcds" style="grid-template-columns:repeat(auto-fill,{track})">' in page
    assert page.count('<div class="lcd">') == 6 and '<div class="cap">Caption 6</div>' in page


def test_two_lcd_screens_sit_side_by_side_as_before(tmp_path, drawn):
    page, _ = build(
        write(tmp_path, "## A\n\n```lcd\nJOINED GW-2\n-- Good signal\n\nT 21.4 C\n-- First reading\n```\n"),
        lambda: object(),
    )
    assert "repeat(auto-fill,minmax(min(100%,max(125px,calc((100% - 10px) / 2))),1fr))" in page


def test_a_qr_block_draws_the_code_with_its_label(tmp_path, drawn):
    page, _ = build(
        write(tmp_path, '## A\n\n```qr size=200 label="The manual"\nhttps://example.com/manual\n```\n'),
        lambda: object(),
    )
    assert '<div class="qr"><svg' in page and '<div class="cap">The manual</div>' in page
    assert 'stroke="#2a3150"' in page


def test_references_are_a_list_above_the_footer(tmp_path, drawn):
    page, _ = build(
        write(
            tmp_path,
            "## A\n\nText [1].\n\n## References {.references}\n\n1. SN-100 datasheet, SN-DS-001.\n1. MQTT 5.0, OASIS.\n",
        ),
        lambda: object(),
    )
    refs = page.split('<div class="refs s-columns">', 1)[1]
    assert refs.startswith("<b>References</b><ol>") and "<li>MQTT 5.0, OASIS.</li>" in refs
    assert refs.index("</ol>") < refs.index("<footer>")


def test_a_directive_mistake_names_the_line_of_the_file(tmp_path):
    with pytest.raises(ConversionError, match=r"poster.md:7: included file not found"):
        build(write(tmp_path, "---\ntitle: T\n---\n## A\n\nText.\n[[INCLUDE: missing.md]]\n"), lambda: object())


def test_text_too_long_for_a_qr_code_is_an_error(tmp_path):
    with pytest.raises(PosterError, match="too long for a QR code"):
        build(write(tmp_path, "## A\n\n```qr\n" + "x" * 8000 + "\n```\n"), lambda: object())


def test_the_old_and_new_footer_keys_combine(tmp_path, drawn):
    page, _ = build(write(tmp_path, "---\nfooter-left: L\nfooter: {right: R}\n---\n## A\n\nText.\n"), lambda: object())
    assert '<b class="fl">L</b>' in page and '<span class="fr">R</span>' in page


@pytest.mark.parametrize("paper", ["a0", "a1", "a2", "a3", "a4"])
@pytest.mark.parametrize("orientation", ["portrait", "landscape"])
def test_the_poster_is_never_taller_than_its_page(tmp_path, drawn, paper, orientation):
    """A poster even a fraction of a millimetre taller than the page prints a second, empty page."""
    page, _ = build(
        write(tmp_path, f"---\npaper: {paper}\norientation: {orientation}\n---\n## A\n\nText.\n"), lambda: object()
    )
    ratio = float(re.search(r"R=([\d.]+)", page)[1])
    width, height = (int(x) for x in re.search(r"size:(\d+)mm (\d+)mm", page).groups())
    assert width * ratio <= height and height - width * ratio < 0.1  # under a tenth of a millimetre short


# --- PDF ------------------------------------------------------------------------------------------


class PrintingRuntime:
    """Stands in for the tool container: records the command and writes what Chromium would."""

    def __init__(self, output=b"%PDF-1.7\n%fake\n"):
        self.calls, self.output = [], output

    def run(self, argv, *, mounts=(), workdir=None, env=None, timeout=None, **_):
        self.calls.append(
            {"argv": argv, "mounts": mounts, "env": env, "page": Path(argv[2]).read_text(encoding="utf-8")}
        )
        Path(argv[3]).write_bytes(self.output)


def test_a_poster_prints_to_pdf_with_chromium_in_the_container(tmp_path):
    runtime = PrintingRuntime()
    print_pdf(runtime, "<!doctype html><title>T</title>", tmp_path / "out" / "poster.pdf")
    assert (tmp_path / "out" / "poster.pdf").read_bytes().startswith(b"%PDF")
    (call,) = runtime.calls
    assert call["argv"][0] == "node" and Path(call["argv"][1]).name == "poster_pdf.js"
    assert call["page"].startswith("<!doctype html>")
    assert call["argv"][4] == "/etc/techwright/puppeteer.json" and call["env"] == {
        "NODE_PATH": "/opt/node/node_modules"
    }
    assert any(m.writable for m in call["mounts"]) and any(Path(m.source).name == "tools" for m in call["mounts"])


def test_a_pdf_that_is_not_a_pdf_is_an_error(tmp_path):
    with pytest.raises(PosterError, match="Chromium wrote no PDF"):
        print_pdf(PrintingRuntime(b"oops"), "<html>", tmp_path / "poster.pdf")


def test_the_pdf_setting_and_the_pdf_option(tmp_path, drawn, monkeypatch, capsys):
    printed = []
    monkeypatch.setattr("techwright.poster_cli.connect", lambda settings: object())
    monkeypatch.setattr("techwright.poster.print_pdf", lambda runtime, page, pdf: printed.append(pdf))
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "## A\n\nText.\n")
    project(tmp_path, {"wall": {"source": "poster.md", "pdf": True}, "desk": {"source": "poster.md", "pdf": "print/desk.pdf"},
                       "screen": {"source": "poster.md"}})  # fmt: skip
    assert main(["poster"]) == 0
    assert printed == [tmp_path / "build" / "wall.pdf", tmp_path / "print" / "desk.pdf"]
    assert "wrote " + str(tmp_path / "build" / "wall.pdf") in capsys.readouterr().out
    printed.clear()
    assert main(["poster", "screen", "--pdf"]) == 0
    assert printed == [tmp_path / "build" / "screen.pdf"]
    printed.clear()
    assert main(["poster", "wall", "--no-pdf"]) == 0
    assert printed == []


def test_the_pdf_gets_the_web_fonts_the_page_only_links(tmp_path, drawn, monkeypatch):
    pages, asked = [], []
    monkeypatch.setattr("techwright.poster.print_pdf", lambda runtime, page, pdf: pages.append(page))
    monkeypatch.setattr(
        "techwright.poster.web_faces", lambda sheet, where, **kw: asked.append(kw) or "@font-face{font-family:X}"
    )
    source = write(tmp_path, "## A\n\nText.\n")
    write_poster(source, tmp_path / "p.html", lambda: object(), pdf=True)
    page = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="https://fonts.googleapis.com' in page, "the page itself still links them"
    assert "fonts.googleapis.com" not in pages[0] and "<style>@font-face{font-family:X}" in pages[0]
    assert asked == [{"instead": "so the PDF has the fallback fonts"}]
    asked.clear()
    write_poster(source, tmp_path / "p.html", lambda: object(), {"embed_fonts": True}, pdf=True)
    assert asked == [] and pages[1] == (tmp_path / "p.html").read_text(encoding="utf-8"), "already inside the page"


def test_offline_the_pdf_is_printed_with_the_fallback_fonts(tmp_path, drawn, monkeypatch):
    pages = []
    monkeypatch.setattr("techwright.poster.print_pdf", lambda runtime, page, pdf: pages.append(page))
    write_poster(write(tmp_path, "## A\n\nText.\n"), tmp_path / "p.html", lambda: object(), pdf=True)
    assert pages == [(tmp_path / "p.html").read_text(encoding="utf-8")]


def test_the_pdf_setting_is_true_false_or_a_path(tmp_path):
    with pytest.raises(ConfigError, match="posters.x.pdf must be true, false or a path"):
        parse_config({"posters": {"x": {"source": "p.md", "pdf": 3}}}, tmp_path)
    assert parse_config({"poster": {"pdf": "a.pdf"}}, tmp_path).poster["pdf"] == tmp_path / "a.pdf"
    assert parse_config({"poster": {"pdf": False}}, tmp_path).poster["pdf"] is False


def test_the_footer_shows_the_document_and_version_in_small_type(tmp_path, drawn):
    text = "---\nfooter: {left: SN-100, document: SN-PO-003, version: '{{v}}'}\nvariables: {v: '2.1'}\n---\n## A\n\nText.\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    assert '<div class="docinfo"><span>SN-PO-003</span><span>Version 2.1</span></div>' in page
    assert page.index("</footer>") < page.index('<div class="docinfo">')
    assert ".docinfo{" in page and "font-size:12px" in page.split(".docinfo{", 1)[1].split("}", 1)[0]


def test_the_document_number_and_version_of_the_front_matter_are_the_defaults(tmp_path, drawn):
    page, _ = build(
        write(tmp_path, "---\ndocument_number: SN-PO-004\nversion: '3.0'\n---\n## A\n\nText.\n"), lambda: object()
    )
    assert '<div class="docinfo"><span>SN-PO-004</span><span>Version 3.0</span></div>' in page
    page, _ = build(
        write(tmp_path, "---\nversion: '3.0'\nfooter: {version: 3.1}\n---\n## A\n\nText.\n"), lambda: object()
    )
    assert '<div class="docinfo"><span>Version 3.1</span></div>' in page  # the footer's own wins
    page, _ = build(write(tmp_path, "## A\n\nText.\n"), lambda: object())
    assert 'class="docinfo"' not in page


def test_version_git_is_the_git_describe_of_the_poster_folder(tmp_path, drawn, monkeypatch):
    asked = []
    monkeypatch.setattr("techwright.poster.git_version", lambda folder: asked.append(folder) or "v2.1-3-g1a2b3c4")
    page, _ = build(write(tmp_path, "---\nversion: git\n---\n## A\n\nText.\n"), lambda: object())
    assert '<div class="docinfo"><span>Version v2.1-3-g1a2b3c4</span></div>' in page
    page, _ = build(write(tmp_path, "---\nfooter: {version: git}\n---\n## A\n\nText.\n"), lambda: object())
    assert "Version v2.1-3-g1a2b3c4" in page
    assert asked == [tmp_path.resolve()] * 2


def test_version_git_outside_a_repository_is_an_error(tmp_path, drawn, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(ConversionError, match="version: git needs a git repository"):
        build(write(tmp_path, "---\nversion: git\n---\n## A\n\nText.\n"), lambda: object())


def test_the_project_mermaid_settings_go_under_the_theme_colours(tmp_path, drawn):
    build(
        write(tmp_path, "## A\n\n```mermaid\ngraph LR\n```\n"),
        lambda: object(),
        mermaid={"look": "classic", "theme": "neutral"},
    )
    config = json.loads(drawn[0][1].split("\n")[1])["config"]
    assert config["look"] == "classic" and config["theme"] == "base"  # the poster theme's colours win
    assert config["themeVariables"]["primaryColor"]


# --- techwright build ---------------------------------------------------------------------------------


@pytest.fixture
def documents(monkeypatch):
    """techwright build without pandoc: each document 'builds' and the names are recorded."""
    built = []

    def build_document(config, doc, formats, *args, **kwargs):
        built.append((doc.id, formats))
        return []

    monkeypatch.setattr("techwright.app.build_document", build_document)
    monkeypatch.setattr(
        "techwright.app.connect", lambda settings: types.SimpleNamespace(image="tools:test", engine=None)
    )
    monkeypatch.setattr("techwright.poster.print_pdf", lambda runtime, page, pdf: pdf.write_bytes(b"%PDF-1.7\n"))
    return built


def build_project(tmp_path, documents=True):
    write(tmp_path, "## A\n\nText.\n")
    (tmp_path / "guide.md").write_text("# Guide\n\nText.\n", encoding="utf-8")
    data = {
        "posters": {"wall": {"source": "poster.md"}, "desk": {"source": "poster.md", "pdf": True}},
        "reports": {"path": "build/report.json"},
    }
    if documents:
        data["documents"] = {"guide": {"sources": ["guide.md"]}}
    (tmp_path / "techwright.yml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_build_makes_the_documents_then_every_poster(tmp_path, drawn, documents, monkeypatch):
    monkeypatch.chdir(tmp_path)
    build_project(tmp_path)
    assert main(["build"]) == 0
    assert [name for name, _ in documents] == ["guide"]
    assert (tmp_path / "build" / "wall.html").is_file() and (tmp_path / "build" / "desk.html").is_file()
    assert (tmp_path / "build" / "desk.pdf").is_file() and not (tmp_path / "build" / "wall.pdf").exists()
    report = json.loads((tmp_path / "build" / "report.json").read_text(encoding="utf-8"))
    assert [s["step"] for s in report["steps"]][-3:] == ["documents", "posters", "verify"]
    assert {"step": "posters", "status": "ok", "detail": "2 of 2 built"} in report["steps"]
    outputs = {o["path"]: o["format"] for d in report["documents"] for o in d["outputs"]}
    assert outputs == {"build/wall.html": "html", "build/desk.html": "html", "build/desk.pdf": "pdf"}
    jsonschema.validate(
        report, json.loads((Path(techwright.__file__).parent / "report.schema.json").read_text(encoding="utf-8"))
    )


def test_build_names_documents_or_posters(tmp_path, drawn, documents, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    build_project(tmp_path)
    assert main(["build", "wall"]) == 0
    assert (
        documents == []
        and (tmp_path / "build" / "wall.html").is_file()
        and not (tmp_path / "build" / "desk.html").exists()
    )
    assert main(["build", "guide"]) == 0
    assert [name for name, _ in documents] == ["guide"] and not (tmp_path / "build" / "desk.html").exists()
    assert main(["build", "nothing"]) == 1
    assert "Unknown document(s) or poster(s): nothing. Defined: guide; posters: wall, desk" in capsys.readouterr().err


def test_build_format_poster_builds_only_the_posters_and_another_format_none(tmp_path, drawn, documents, monkeypatch):
    monkeypatch.chdir(tmp_path)
    build_project(tmp_path)
    assert main(["build", "-f", "poster"]) == 0
    assert documents == [] and (tmp_path / "build" / "wall.html").is_file()
    (tmp_path / "build" / "wall.html").unlink()
    assert main(["build", "-f", "docx"]) == 0
    assert documents == [("guide", ["docx"])] and not (tmp_path / "build" / "wall.html").exists()


def test_build_of_a_project_with_only_posters(tmp_path, drawn, documents, monkeypatch):
    monkeypatch.chdir(tmp_path)
    build_project(tmp_path, documents=False)
    assert main(["build"]) == 0
    assert (tmp_path / "build" / "wall.html").is_file()


def test_build_reports_a_poster_that_fails_and_still_builds_the_others(tmp_path, drawn, documents, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    build_project(tmp_path)
    (tmp_path / "bad.md").write_text("No sections.\n", encoding="utf-8")
    config = yaml.safe_load((tmp_path / "techwright.yml").read_text(encoding="utf-8"))
    config["posters"]["wall"]["source"] = "bad.md"
    (tmp_path / "techwright.yml").write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    assert main(["build"]) == 1
    assert "wall: " in capsys.readouterr().err and (tmp_path / "build" / "desk.html").is_file()
    report = json.loads((tmp_path / "build" / "report.json").read_text(encoding="utf-8"))
    assert {"step": "posters", "status": "failed", "detail": "1 of 2 built"} in report["steps"]


def test_build_passes_variables_and_conditions_to_posters(tmp_path, drawn, documents, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "## A\n\nVersion {{version}}.\n\n[[IF: internal]]\nSecret.\n[[ENDIF]]\n")
    (tmp_path / "techwright.yml").write_text("posters:\n  wall: {source: poster.md}\n", encoding="utf-8")
    assert main(["build", "--var", "version=3", "--condition", "internal=false"]) == 0
    page = (tmp_path / "build" / "wall.html").read_text(encoding="utf-8")
    assert "Version 3." in page and "Secret." not in page


# --- fonts ----------------------------------------------------------------------------------------

WOFF2 = b"wOF2" + b"\0" * 32
FONT_CSS = """/* latin */
@font-face {
  font-family: 'Brand Sans';
  font-style: normal;
  font-weight: 400;
  src: url(https://fonts.example.com/brand-400.woff2) format('woff2');
}
@font-face {
  font-family: 'Brand Sans';
  font-weight: 700;
  src: url(https://fonts.example.com/brand-700.woff2) format('woff2');
}
"""


@pytest.fixture
def web(tmp_path, monkeypatch):
    """A stand-in for the web: answers from a dict, and records what was asked."""
    monkeypatch.setenv("TECHWRIGHT_CACHE", str(tmp_path / "cache"))
    pages = {"https://fonts.example.com/css?family=Brand": FONT_CSS.encode(),
             "https://fonts.example.com/brand-400.woff2": WOFF2, "https://fonts.example.com/brand-700.woff2": WOFF2 + b"7"}  # fmt: skip
    asked = []

    class Response:
        def __init__(self, data):
            self.data = data

        def read(self):
            return self.data

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(request, timeout=None):
        asked.append(request.full_url)
        assert "Chrome" in request.get_header("User-agent")
        if request.full_url not in pages:
            raise urllib.error.URLError("no route to host")
        return Response(pages[request.full_url])

    monkeypatch.setattr("techwright.poster_fonts.urllib.request.urlopen", urlopen)
    return pages, asked


def font_theme(tmp_path, extra=""):
    (tmp_path / "theme.yml").write_text(
        "fonts:\n  body: \"'Brand Sans', Arial, sans-serif\"\n  stylesheet: https://fonts.example.com/css?family=Brand\n"
        + extra,
        encoding="utf-8",
    )


def test_a_theme_s_font_files_are_embedded(tmp_path, drawn):
    (tmp_path / "fonts").mkdir()
    (tmp_path / "fonts" / "Brand-Bold.woff2").write_bytes(WOFF2)
    (tmp_path / "theme.yml").write_text(
        "fonts:\n  heading: \"'Brand', Arial, sans-serif\"\n  files:\n    - {family: Brand, file: fonts/Brand-Bold.woff2, weight: 700}\n",
        encoding="utf-8",
    )
    page, _ = build(write(tmp_path, "---\ntheme: theme.yml\n---\n## A\n\nText.\n"), lambda: object())
    data = base64.b64encode(WOFF2).decode()
    assert (
        f"@font-face{{font-family:'Brand';font-weight:700;font-style:normal;font-display:swap;src:url(data:font/woff2;base64,{data}) format('woff2')}}"
        in page
    )
    assert (
        '<link rel="stylesheet" href="https://fonts.googleapis.com/' in page
    )  # the default stylesheet is still linked


def test_font_files_named_in_techwright_yml_are_from_techwright_yml(tmp_path):
    (tmp_path / "brand").mkdir()
    (tmp_path / "brand" / "a.ttf").write_bytes(b"\0")
    config = parse_config({"poster": {"fonts": {"files": [{"family": "A", "file": "brand/a.ttf"}]}}}, tmp_path)
    assert config.poster["fonts"]["files"][0]["file"] == str(tmp_path / "brand" / "a.ttf")


@pytest.mark.parametrize(
    "files, message",
    [
        ("files: x", "fonts.files must be a list"),
        ("files:\n    - {file: a.woff2}", r"fonts.files\[1\] needs a family and a file"),
        ('files:\n    - {family: "A\'; }", file: a.woff2}', "has a character a font name cannot have"),
        ("files:\n    - {family: A, file: a.woff2, weight: bold}", "weight must be 100 to 900"),
        ("files:\n    - {family: A, file: a.woff2, style: oblique}", "style must be normal or italic"),
        ("files:\n    - {family: A, file: a.png}", "is not a font file"),
        ("files:\n    - {family: A, file: missing.woff2}", "font file not found"),
        ("files:\n    - {family: A, file: a.woff2, size: 3}", "unknown key 'size'"),
    ],
)
def test_a_font_file_mistake_is_an_error(tmp_path, files, message):
    (tmp_path / "a.woff2").write_bytes(WOFF2)
    (tmp_path / "a.png").write_bytes(PNG)
    (tmp_path / "theme.yml").write_text("fonts:\n  " + files + "\n", encoding="utf-8")
    with pytest.raises(ThemeError, match=message):
        build(write(tmp_path, "---\ntheme: theme.yml\n---\n## A\n\nText.\n"), lambda: object())


def test_embed_fonts_puts_the_web_fonts_in_the_page_and_keeps_them(tmp_path, drawn, web):
    pages, asked = web
    font_theme(tmp_path)
    text = "---\ntheme: theme.yml\nembed_fonts: true\n---\n## A\n\nText.\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    assert "<link" not in page and "fonts.example.com" not in page
    assert f"url(data:font/woff2;base64,{base64.b64encode(WOFF2).decode()}) format('woff2')" in page
    assert f"url(data:font/woff2;base64,{base64.b64encode(WOFF2 + b'7').decode()})" in page
    assert len(asked) == 3
    build(write(tmp_path, text), lambda: object())
    assert len(asked) == 3  # the second build is from the cache, with no network
    assert len(list((tmp_path / "cache" / "fonts").iterdir())) == 3


def test_a_font_download_that_fails_leaves_the_link_and_warns(tmp_path, drawn, web, caplog):
    pages, _ = web
    del pages["https://fonts.example.com/brand-700.woff2"]
    font_theme(tmp_path)
    page, _ = build(write(tmp_path, "---\ntheme: theme.yml\nembed_fonts: true\n---\n## A\n\nText.\n"), lambda: object())
    assert '<link rel="stylesheet" href="https://fonts.example.com/css?family=Brand">' in page
    assert "could not be embedded, so the page links them instead" in caplog.text


def test_a_stylesheet_that_is_not_font_faces_is_not_put_in_the_page(tmp_path, drawn, web, caplog):
    pages, _ = web
    pages["https://fonts.example.com/css?family=Brand"] = b"</style><script>alert(1)</script>"
    font_theme(tmp_path)
    page, _ = build(write(tmp_path, "---\ntheme: theme.yml\nembed_fonts: true\n---\n## A\n\nText.\n"), lambda: object())
    assert "alert(1)" not in page and "is not a plain list of @font-face rules" in caplog.text


def test_embedded_fonts_over_the_limit_are_a_warning(tmp_path, drawn, web, caplog, monkeypatch):
    monkeypatch.setattr("techwright.poster_fonts.MAX_BYTES", 10)
    font_theme(tmp_path)
    build(write(tmp_path, "---\ntheme: theme.yml\nembed_fonts: true\n---\n## A\n\nText.\n"), lambda: object())
    assert "the page is slow to send and open" in caplog.text


def test_without_embed_fonts_nothing_is_downloaded(tmp_path, drawn, web):
    _, asked = web
    font_theme(tmp_path)
    page, _ = build(write(tmp_path, "---\ntheme: theme.yml\n---\n## A\n\nText.\n"), lambda: object())
    assert asked == [] and '<link rel="stylesheet" href="https://fonts.example.com/css?family=Brand">' in page


def test_the_embed_fonts_option_wins_over_the_setting(tmp_path, drawn, web, monkeypatch):
    _, asked = web
    monkeypatch.setattr("techwright.poster_cli.connect", lambda settings: object())
    font_theme(tmp_path)
    source = write(tmp_path, "---\ntheme: theme.yml\nembed_fonts: true\n---\n## A\n\nText.\n")
    assert main(["poster", str(source), "--no-embed-fonts"]) == 0
    assert asked == []
    assert main(["poster", str(write(tmp_path, "---\ntheme: theme.yml\n---\n## A\n\nText.\n")), "--embed-fonts"]) == 0
    assert "<link" not in (tmp_path / "poster.html").read_text(encoding="utf-8")


def test_embed_fonts_is_true_false_or_a_list_of_subsets(tmp_path):
    for bad in ("yes", [], ["Latin!"], [3]):
        with pytest.raises(ConfigError, match="poster.embed_fonts must be true, false or a list of subsets"):
            parse_config({"poster": {"embed_fonts": bad}}, tmp_path)
    assert parse_config({"poster": {"embed_fonts": ["latin", "latin-ext"]}}, tmp_path).poster["embed_fonts"] == [
        "latin",
        "latin-ext",
    ]


SUBSET_CSS = """/* cyrillic */
@font-face {
  font-family: 'Brand Sans';
  src: url(https://fonts.example.com/brand-cyrillic.woff2) format('woff2');
}
/* latin */
@font-face {
  font-family: 'Brand Sans';
  src: url(https://fonts.example.com/brand-400.woff2) format('woff2');
}
@font-face {
  font-family: 'Brand Sans';
  font-weight: 700;
  src: url(https://fonts.example.com/brand-700.woff2) format('woff2');
}
"""


def test_embed_fonts_with_subsets_keeps_and_downloads_only_those(tmp_path, drawn, web):
    pages, asked = web
    pages["https://fonts.example.com/css?family=Brand"] = SUBSET_CSS.encode()
    pages["https://fonts.example.com/brand-cyrillic.woff2"] = b"cyrillic"
    font_theme(tmp_path)
    page, _ = build(
        write(tmp_path, "---\ntheme: theme.yml\nembed_fonts: [latin]\n---\n## A\n\nText.\n"), lambda: object()
    )
    assert "brand-cyrillic" not in " ".join(asked) and base64.b64encode(b"cyrillic").decode() not in page
    assert page.count("@font-face") == 2  # the latin face, and the one with no subset named
    assert "<link" not in page


def test_figures_and_tables_are_numbered_down_the_poster_includes_too(tmp_path, drawn):
    (tmp_path / "part.md").write_text(
        "[[CAPTION:Table]] Pins\n\n| Pin | Use |\n|---|---|\n| 1 | Power |\n", encoding="utf-8"
    )
    text = "## A\n\n[[CAPTION:Figure]] One\n\n[[CAPTION:Table]] First\n\n## B\n\n[[INCLUDE: part.md]]\n\n[[CAPTION:figure]] Two\n"
    page, _ = build(write(tmp_path, text), lambda: object())
    captions = re.findall(r'<p class="caption"><strong>(\w+ \d+):</strong> (\w+)</p>', page)
    assert captions == [("Figure 1", "One"), ("Table 1", "First"), ("Table 2", "Pins"), ("Figure 2", "Two")]


def test_a_flow_section_may_go_on_in_the_next_column(tmp_path, drawn, caplog):
    page, _ = build(
        write(tmp_path, "## A {.flow}\n\nOne.\n\n## B {.wide .flow}\n\nTwo.\n\n## C\n\nThree.\n"), lambda: object()
    )
    assert '<section class="breakable s-bar"><h2>A</h2>' in page and '<section class="wide s-bar"><h2>B</h2>' in page
    assert "is wide, so .flow and cols= are ignored" in caplog.text
    assert 'section.continued h2::after{content:" (continued)"' in page and "classList.add('continued')" in page


def test_the_page_balances_the_columns_by_height_unless_split_chooses(tmp_path, drawn):
    page, _ = build(write(tmp_path, SECTIONS), lambda: object())
    assert '<div class="cols" data-balance>' in page
    assert "function balance()" in page and "balance();return p.scrollHeight" in page  # on every width it tries
    page, _ = build(write(tmp_path, "---\nsplit: 2\n---\n" + SECTIONS), lambda: object())
    assert '<div class="cols">' in page and "data-balance>" not in page


# --- lint -----------------------------------------------------------------------------------------

EXAMPLE_POSTERS = Path(__file__).parent.parent / "examples" / "poster"


def test_the_example_posters_lint_clean_without_the_document_structure_rules(monkeypatch, capsys):
    monkeypatch.chdir(EXAMPLE_POSTERS.parent)
    assert main(["lint", "poster", "--engine", "builtin", "--strict"]) == 0
    assert "structure/" not in capsys.readouterr().out


def test_the_same_markdown_as_a_document_gets_the_structure_rules(tmp_path, monkeypatch, capsys):
    """A poster has no [[CAPTION:]] markers, which the example project's structure rules ask of a document."""
    import shutil

    copy = tmp_path / "not-a-poster.md"
    shutil.copy(EXAMPLE_POSTERS / "poster.md", copy)
    monkeypatch.chdir(EXAMPLE_POSTERS.parent)
    main(["lint", str(copy), "--engine", "builtin", "--config", "techwright.yml"])
    assert "structure/diagram-missing-caption" in capsys.readouterr().out


def test_a_poster_is_not_asked_to_spell_out_acronyms_but_a_document_is(tmp_path, monkeypatch, capsys):
    text = "## A\n\nThe MCU sleeps. The XYZ radio is kept off.\n"
    write(tmp_path, text)
    (tmp_path / "doc.md").write_text("# Doc\n\n" + text, encoding="utf-8")
    (tmp_path / "techwright.yml").write_text("posters:\n  wall: {source: poster.md}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    main(["lint", ".", "--engine", "builtin"])
    out = capsys.readouterr().out
    assert "doc.md" in out and "DOC003" in out
    assert not [line for line in out.splitlines() if "poster.md" in line and "DOC003" in line]


def test_build_lint_reads_the_posters_too(tmp_path, drawn, documents, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    write(tmp_path, "## A\n\nWe do this in order to save power.\n")
    (tmp_path / "techwright.yml").write_text("posters:\n  wall: {source: poster.md}\n", encoding="utf-8")
    assert main(["build", "--strict"]) == 1
    out = capsys.readouterr()
    assert "poster.md" in out.out and "DOC002" in out.out  # 'in order to' is a wordy phrase
    assert not (tmp_path / "build" / "wall.html").exists()


def test_one_font_file_for_several_weights_is_embedded_once():
    from techwright.poster_fonts import merge_weights

    rule = "/* latin */\n@font-face {{\n  font-family: 'Mono';\n  font-weight: {w};\n  src: url(https://f.example/mono.woff2) format('woff2');\n}}\n"
    css = merge_weights(
        rule.format(w=500) + rule.format(w=600) + rule.format(w=700).replace("mono.woff2", "mono-bold.woff2")
    )
    assert css.count("@font-face") == 2 and css.count("mono.woff2") == 1
    assert "font-weight:500 600;" in css and "font-weight:700;" in css
    assert (
        merge_weights("@font-face { font-weight: bold; src: url(https://f.example/a.woff2); }").count("bold") == 1
    )  # left alone


# --- techwright poster --watch ------------------------------------------------------------------------


def test_watch_serves_the_page_and_builds_again_on_a_save(tmp_path, monkeypatch, capsys):
    import json as json_module
    import os
    import threading
    import time
    import urllib.request

    from techwright import watch as watcher

    source = write(tmp_path, "## A\n\nFirst.\n")
    (tmp_path / "page.html").write_text("<html><body>First</body></html>", encoding="utf-8")
    builds = []

    def build():
        builds.append(source.read_text(encoding="utf-8"))
        if "Broken" in builds[-1]:
            raise ConfigError("the poster is broken")
        (tmp_path / "page.html").write_text(f"<html><body>{builds[-1]}</body></html>", encoding="utf-8")
        return {"wall": tmp_path / "page.html"}, {source}

    servers = []
    serve = watcher.serve
    monkeypatch.setattr(watcher, "serve", lambda state, port: servers.append(serve(state, port)) or servers[-1])
    stop = threading.Event()
    thread = threading.Thread(target=watcher.watch, args=(build, (ConfigError,)),
                              kwargs={"open_browser": False, "stop": stop, "interval": 0.05})  # fmt: skip
    thread.start()
    try:
        while not servers:
            time.sleep(0.01)
        address = f"http://127.0.0.1:{servers[0].server_address[1]}"

        def status():
            return json_module.loads(urllib.request.urlopen(address + "/__status").read())

        def until(check):
            for _ in range(200):
                if check(status()):
                    return status()
                time.sleep(0.02)
            raise AssertionError(f"never: {status()}")

        def save(text):  # as an editor does: all at once, never a half-written file
            new = tmp_path.parent / f"{tmp_path.name}-new.md"  # outside the folder being watched
            new.write_text(text, encoding="utf-8")
            os.replace(new, source)

        page = urllib.request.urlopen(address + "/").read().decode()
        assert "First" in page and "var seen=1;" in page and "fetch('/__status')" in page, "one poster is served at /"
        assert "fetch" not in (tmp_path / "page.html").read_text(encoding="utf-8"), "the file written has no script"
        time.sleep(0.02)
        save("## A\n\nBroken.\n")
        assert until(lambda s: s["error"])["error"] == "the poster is broken"
        assert status()["version"] == 1, "the last good page stays"
        save("## A\n\nSecond.\n")
        assert until(lambda s: s["version"] == 2)["error"] is None
        assert "Second" in urllib.request.urlopen(address + "/wall.html").read().decode()
        with pytest.raises(urllib.error.HTTPError, match="404"):
            urllib.request.urlopen(address + "/other.html")
    finally:
        stop.set()
        thread.join(5)
    assert not thread.is_alive()
    out = capsys.readouterr().out
    assert "serving http://127.0.0.1:" in out and "Error: the poster is broken" in out and "changed: " in out


def test_watch_stops_at_once_when_the_first_build_fails(capsys):
    from techwright.watch import watch

    def build():
        raise ConfigError("no posters")

    assert watch(build, (ConfigError,), open_browser=False) == 1
    assert "Error: no posters" in capsys.readouterr().out


def test_watch_takes_no_pdf_and_output_needs_one_poster(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["poster", "--watch", "--pdf"]) == 1
    assert "--watch builds the pages only" in capsys.readouterr().err
    project(tmp_path, {"wall": {"source": "poster.md"}, "desk": {"source": "poster.md"}})
    write(tmp_path, "## A\n\nText.\n")
    assert main(["poster", "-o", "x.html"]) == 1
    assert "--output needs exactly one poster" in capsys.readouterr().err


def test_watch_watches_the_folder_of_the_markdown_and_the_files_its_settings_name(tmp_path):
    from techwright.watch import watched_files

    (tmp_path / "shared").mkdir()
    (tmp_path / ".git").mkdir()
    for name in ("poster.md", "shared/part.md", ".git/HEAD", "out.html", "watch.log", "board.svg"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    theme = tmp_path.parent / f"{tmp_path.name}-theme.yml"
    theme.write_text("x", encoding="utf-8")
    found = watched_files({tmp_path}, {theme}, {tmp_path / "out.html"})
    assert set(found) == {tmp_path / "poster.md", tmp_path / "shared" / "part.md", tmp_path / "board.svg", theme}


def test_a_flow_draws_each_box_once_with_branches_under_and_loops_over():
    from techwright.poster_blocks import Ctx, flow_part

    code = (
        "[Asleep|navy] -timer-> [Measure|blue] -changed-> [Send|amber] -acknowledged-> [Asleep|navy]\n"
        "[Measure|blue] -unchanged-> [Count the skip]\nA note."
    )
    _, picture, notes = flow_part(code, Ctx(Path("."), lambda: None))
    assert picture.count(">Asleep</text>") == 1 and picture.count(">Measure</text>") == 1
    assert notes == "A note."
    boxes = {
        m[3]: (float(m[1]), float(m[2]))
        for m in re.finditer(r'<rect x="([\d.]+)" y="([\d.]+)"[^>]*/>.*?>([^<]+)</text>', picture)
    }
    assert boxes["Measure"][1] < boxes["Count the skip"][1]  # the branch goes under the box it leaves
    assert boxes["Asleep"][1] == boxes["Measure"][1] == boxes["Send"][1]  # the first line along the top
    assert re.search(r'<path d="M[\d.]+,[\d.]+ C', picture)  # the arrow back to Asleep is a curve over the top


@pytest.mark.parametrize(
    ("width", "style"),
    [("100%", ' style="width:100%;max-width:100%"'), ("900", ' style="width:900px;max-width:100%"'),
     ("640px", ' style="width:640px;max-width:100%"'), ("", ""), ("wide", "")],
)  # fmt: skip
def test_a_diagram_can_be_drawn_at_a_width(width, style):
    """width= on a diagram fence of a poster, as in a document: a full-width section's diagram spans the page."""
    from types import SimpleNamespace

    from techwright.poster_blocks import _width_style

    assert _width_style({"width": width} if width else {}, SimpleNamespace(where="p.md:3")) == style
