"""Blueprints: the format, its lint rules, the coverage page, techwright init --blueprint and the shipped ones."""

from __future__ import annotations

import datetime

import pytest

from techwright import blueprint
from techwright.config import ConfigError, load_config, parse_config
from techwright.generators.builtin import coverage
from techwright.init import Choices, make_project
from techwright.lint.linter import DocLinter
from techwright.lint.structure import StructureRuleError, check_file, parse_rules


def issues(root, name):
    config = load_config(root / "techwright.yml")
    found = DocLinter(config=config.lint).lint_text((root / name).read_text(encoding="utf-8"), root / name)
    return sorted((i.rule, i.line, i.message) for i in found if i.category == "Structure")


def test_front_matter_and_required_headings_rules(tmp_path):
    rules = parse_rules([
        {"id": "fm", "type": "front-matter", "fields": {"status": {"required": True, "values": ["draft", "done"]},
                                                         "due": {"pattern": r"^\d{4}-\d{2}-\d{2}$"}}},
        {"id": "hd", "type": "required-headings", "headings": ["Before you start", "Steps"], "page_types": ["how-to"]},
    ])  # fmt: skip
    page = tmp_path / "a.md"
    text = "---\ntype: how-to\nstatus: drafty\ndue: soon\n---\n# A\n\n## Steps\n\n## Before *you* start\n"
    found = [(i.rule, i.line, i.message) for i in check_file(page, text, rules)]
    assert found == [
        ("fm", 3, "status is 'drafty': it may be draft, done"),
        ("fm", 4, r"due is 'soon', which does not match ^\d{4}-\d{2}-\d{2}$"),
        ("hd", 8, "'Steps' should come after 'Before you start'"),
    ]
    other = "---\ntype: tutorial\n---\n# A\n"  # not a how-to: only the front matter rule
    assert [i.message for i in check_file(page, other, rules)] == [
        "the front matter needs 'status': one of draft, done"
    ]
    with pytest.raises(StructureRuleError, match="headings must be a list"):
        parse_rules([{"id": "x", "type": "required-headings", "headings": "Steps"}])


def test_a_blueprint_checks_the_pages_of_its_space_only(tmp_path):
    root = tmp_path / "proj"
    (root / "guide" / "how-to").mkdir(parents=True)
    (root / "techwright.yml").write_text("spaces:\n  guide:\n    path: guide\n    blueprint: diataxis\n")
    (root / "guide" / "how-to" / "install.md").write_text("---\ntype: tutorial\nstatus: done\n---\n# Install\n")
    (root / "notes.md").write_text("---\ntype: anything\n---\n# Notes\n")
    assert issues(root, "guide/how-to/install.md") == [
        ("diataxis/how-to/folder", 2, "type is 'tutorial': it may be how-to"),
        ("diataxis/schema", 3, "status is 'done': it may be draft, stub, review, published"),
        ("diataxis/tutorial/headings", 1, "the page needs a heading 'Steps'"),
        ("diataxis/tutorial/headings", 1, "the page needs a heading 'What you will build'"),
    ]
    assert issues(root, "notes.md") == []  # outside the space
    with pytest.raises(ConfigError, match="no blueprint 'nope'"):
        parse_config({"blueprint": "nope"}, root)


def test_a_page_of_a_type_comes_from_its_template_without_its_notes(tmp_path):
    used = blueprint.load("diataxis", tmp_path)
    path, text = used.new_page("how-to", "Install on Windows", "Ann", datetime.date(2027, 1, 2))
    assert path == "how-to/install-on-windows.md"
    assert text.startswith("---\ntitle: Install on Windows\ntype: how-to\n") and "owner: Ann" in text
    assert "Diátaxis" not in text and "<!--" not in text  # the guidance and attribution stay in the template
    assert blueprint.render("{{date}} {{nope}}", {}, datetime.date(2027, 1, 2)) == "2027-01-02 {{nope}}"
    with pytest.raises(blueprint.BlueprintError, match="no page type 'faq'"):
        used.new_page("faq", "X")


def test_a_blueprint_of_ones_own_is_checked(tmp_path):
    folder = tmp_path / "ours"
    folder.mkdir()
    (folder / "blueprint.yml").write_text("types:\n  note:\n    templat: x.md\n")
    with pytest.raises(blueprint.BlueprintError, match="unknown key 'templat'"):
        blueprint.load("./ours", tmp_path)
    (folder / "blueprint.yml").write_text("types:\n  note:\n    headings: [Summary]\nviews:\n  coverage: {by: type}\n")
    used = blueprint.load("./ours", tmp_path)
    assert list(used.types) == ["note"] and used.coverage == {"output": "coverage.md", "by": "type"}


def test_the_coverage_page_shows_topics_by_type_and_chapters(tmp_path):
    root = tmp_path / "proj"
    (root / "how-to").mkdir(parents=True)
    (root / "techwright.yml").write_text("blueprint: diataxis\n")
    words = " ".join(["word"] * 40)
    (root / "how-to" / "install.md").write_text(
        f"---\ntitle: Install\ntype: how-to\ntopic: Setup\n---\n# I\n\n{words}\n"
    )
    (root / "tutorial.md").write_text("---\ntype: tutorial\ntopic: Setup\n---\n# First steps\n\nA few words.\n")
    (root / "ref.md").write_text("---\ntype: reference\ntopic: Pumps\n---\n# Pump settings\n\n<!-- todo -->\n")
    config = load_config(root / "techwright.yml")
    spec = next(s for s in config.generators if s.type == "coverage")  # from the blueprint's views
    assert spec.output == (root / "coverage.md").resolve()
    page = coverage(spec, config)
    assert "2 topics by 4 page types, with 5 gaps (—)." in page
    assert "| Setup | [First steps](tutorial.md) (stub) | [Install](how-to/install.md) | — | — |" in page
    assert "| Pumps | — | — | [Pump settings](ref.md) (empty) | — |" in page
    chapters = spec.__class__("c", "coverage", root / "c.md",
                              {"by": "chapters", "chapters": ["tutorial.md", "gone.md"]})  # fmt: skip
    assert "2 chapters: 1 stub, 1 missing." in coverage(chapters, config)


def test_init_with_a_blueprint(tmp_path):
    folder = tmp_path / "notes"
    folder.mkdir()
    written = make_project(folder, Choices("My notes", blueprint="para"))
    assert (folder / "projects").is_dir() and (folder / "archive").is_dir()
    assert (folder / "index.md").read_text().startswith("# My notes\n")
    assert "\nblueprint: para\n" in (folder / "techwright.yml").read_text()
    assert folder / "techwright.yml" in written
    assert load_config(folder / "techwright.yml").blueprints[folder.resolve()].name == "para"


def test_the_shipped_blueprints_load_and_carry_their_licences():
    assert blueprint.shipped() == ["diataxis", "para"]
    for name in blueprint.shipped():
        used = blueprint.load(name, blueprint.SHIPPED)
        assert (used.folder / "LICENSE").is_file() and used.licence
    assert "CC BY-SA 4.0" in (blueprint.SHIPPED / "diataxis" / "LICENSE").read_text(encoding="utf-8")
    assert "Daniele Procida" in (blueprint.SHIPPED / "diataxis" / "LICENSE").read_text(encoding="utf-8")
