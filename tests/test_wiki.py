"""Wiki links: the directive-or-link rule, finding pages, every output, and lint."""

from __future__ import annotations

from techwright import wiki
from techwright.config import parse_config
from techwright.hub.index import Index
from techwright.lint.linter import DocLinter
from techwright.pandoc.source import join_sources


def project(tmp_path, files: dict[str, str], config: str = "{}\n"):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "techwright.yml").write_text(config, encoding="utf-8")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def found(text):
    return [(link.page, link.heading, link.space, link.label) for link in wiki.links(text)]


def test_a_directive_is_a_keyword_in_capitals_and_anything_else_is_a_link():
    assert found("[[LANDSCAPE]]\n[[INCLUDE: a.md]]\n[[IF: draft]]") == []
    assert found("See [[Install]], [[Install#Windows|on Windows]] and [[design:Building blocks]].") == [
        ("Install", None, None, None), ("Install", "Windows", None, "on Windows"), ("Building blocks", None, "design", None),
    ]  # fmt: skip
    assert found("[[Landscape]]") == [("Landscape", None, None, None)]  # not in capitals: a page
    assert found("`[[In code]]`\n```\n[[Fenced]]\n```\n") == []


def test_a_misspelt_directive_is_a_link_with_a_hint():
    link = next(wiki.links("[[LANDSCAPEE]]"))
    assert wiki.misspelt_directive(link) == "LANDSCAPE"
    assert wiki.misspelt_directive(next(wiki.links("[[Install]]"))) is None


def test_a_page_is_found_by_file_name_title_or_path_in_its_space(tmp_path):
    root = project(tmp_path, {
        "home.md": "# Home\n",
        "guide/install-guide.md": "---\ntitle: Setting up\n---\n# Install\n\n## Windows\n",
        "design/techwright.yml": "{}\n",
        "design/blocks.md": "# Building blocks\n",
        "notes/home.md": "# Notes home\n",
    }, "spaces:\n  guides:\n    path: guide\n")  # fmt: skip
    resolver = wiki.Resolver(root)
    home = root / "home.md"

    def names(text, source=home):
        return [p.path.relative_to(root).as_posix() for p in resolver.resolve(next(wiki.links(text)), source)]

    assert names("[[Notes home]]") == ["notes/home.md"]  # by title
    assert names("[[HOME]]") == ["home.md", "notes/home.md"]  # by file name, in either folder: ambiguous
    assert names("[[notes/home]]") == ["notes/home.md"]  # by path
    assert names("[[Install guide]]") == []  # the guides space is a space of its own
    assert names("[[guides:Install guide]]") == ["guide/install-guide.md"]
    assert names("[[Setting up]]", root / "guide" / "other.md") == ["guide/install-guide.md"]
    assert names("[[design:Building blocks]]") == ["design/blocks.md"]  # a folder with a techwright.yml of its own


def test_a_document_links_to_headings_of_its_own_sources_and_names_the_others(tmp_path):
    root = project(tmp_path, {
        "a.md": "# Overview\n\nSee [[Install]], [[Install#On Windows|Windows]] and [[Roadmap]].\n\n## Intro\n",
        "b.md": "---\ntitle: Install\n---\n# Installing\n\n## Intro\n\n## On Windows\n",
        "roadmap.md": "# Roadmap\n",
    })  # fmt: skip
    config = parse_config({"documents": {"guide": {"sources": ["a.md", "b.md"]}}}, root)
    joined = join_sources(config.documents["guide"].sources, {}, {}, "guide").markdown
    assert "See [Install](#installing), [Windows](#on-windows) and Roadmap." in joined


def test_heading_identifiers_are_numbered_as_pandoc_numbers_them(tmp_path):
    root = project(tmp_path, {"a.md": "# Intro\n\nTo [[b#Intro]].\n", "b.md": "# B\n\n## Intro\n"})
    config = parse_config({"documents": {"d": {"sources": ["a.md", "b.md"]}}}, root)
    assert "[Intro](#intro-1)" in join_sources(config.documents["d"].sources, {}, {}, "d").markdown
    assert wiki.anchor("Install `on` Windows 10!") == "install-on-windows-10"


def test_lint_finds_broken_and_ambiguous_links_and_misspelt_directives(tmp_path):
    root = project(tmp_path, {
        "a.md": "# A\n\n[[B]] [[Nope]] [[B#Missing]] [[Same]] [[x/same]]\n\n[[LANDSCAPEE]]\n",
        "b.md": "# B\n\n## Here\n", "same.md": "# X\n", "x/same.md": "# Y\n",
    })  # fmt: skip
    issues = {(i.rule, i.message) for i in DocLinter().lint_text((root / "a.md").read_text(), root / "a.md")}
    assert ("DOC006", "[[Nope]]: no page is called 'Nope'") in issues
    assert ("DOC006", "[[B#Missing]]: 'B' has no heading 'Missing'") in issues
    assert ("DOC014", "[[Same]] could be any of same, x/same: write the path, such as [[same]]") in issues
    assert ("DOC014", "[[LANDSCAPEE]] is a link: did you mean the directive [[LANDSCAPE]]?") in issues
    assert len(issues) == 4


def test_the_index_finds_sections_backlinks_tags_and_tasks(tmp_path):
    workspace = tmp_path / "ws"
    root = workspace / "demo"
    root.mkdir(parents=True)
    (root / "install.md").write_text(
        "---\ntitle: Install guide\ntags: [setup]\n---\n# Install\n\n## Windows\n\nUse the MSI package.\n\n"
        "- [ ] Sign the MSI due:2027-01-10\n- [x] Test it\n", encoding="utf-8")  # fmt: skip
    (root / "home.md").write_text(
        "# Home\n\n[[Install guide]] or [[install#Windows]]; [[Elsewhere]].\n", encoding="utf-8"
    )
    (root / "code.md").write_text("# Code\n\n```\n- [ ] not a task\n```\n", encoding="utf-8")
    index = Index(workspace)
    assert index.refresh() == 3 and index.refresh() == 0  # the second time, nothing changed
    hit = index.search("msi pack")[0]
    assert (hit["path"], hit["heading"], hit["line"]) == ("demo/install.md", "Install > Windows", 7)
    assert {b["link"] for b in index.backlinks(root / "install.md", wiki.Resolver(root))} == {
        "[[Install guide]]", "[[install#Windows]]"}  # fmt: skip
    assert [(t["text"], t["due"]) for t in index.tasks("demo/")] == [("Sign the MSI due:2027-01-10", "2027-01-10")]
    assert [p["tags"] for p in index.pages() if p["path"] == "demo/install.md"] == ["setup"]
    (root / "install.md").unlink()
    index.refresh()
    assert index.search("msi") == [] and index.tasks("demo/") == []


def test_a_page_indexed_from_several_threads_at_once_is_indexed_once(tmp_path):
    import threading

    workspace = tmp_path / "ws"
    (workspace / "demo").mkdir(parents=True)
    page = workspace / "demo" / "a.md"
    page.write_text("# A\n\nWords.\n", encoding="utf-8")
    index = Index(workspace)
    errors = []

    def again():
        try:
            for _ in range(30):
                index.update(page)
        except Exception as exc:  # what used to happen: UNIQUE constraint failed
            errors.append(exc)

    threads = [threading.Thread(target=again) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == [] and [p["path"] for p in index.pages()] == ["demo/a.md"]
    assert len(index.search("words")) == 1
