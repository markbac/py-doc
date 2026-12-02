"""The VS Code extension highlights every fence techwright draws: its grammar lists them all."""

from __future__ import annotations

import json
import re
from pathlib import Path

from techwright.diagrams.registry import RENDERERS
from techwright.poster_blocks import BLOCKS

SYNTAXES = Path(__file__).parent.parent / "editors" / "vscode" / "syntaxes"


def fences_in_grammar() -> set[str]:
    grammar = json.loads((SYNTAXES / "techwright-fences.markdown.tmLanguage.json").read_text(encoding="utf-8"))
    names: set[str] = set()
    for key, rule in grammar["repository"].items():
        if key.endswith("-fence"):
            names |= set(re.search(r"\(\?i:\((.*?)\)\(", rule["begin"])[1].replace("\\-", "-").split("|"))
    return names | {"bpmnt", "archt"}  # bpmn-text and arch-text have grammars of their own, <fence>.markdown.*


def test_every_diagram_fence_and_poster_block_is_highlighted():
    drawn = {fence for renderer in RENDERERS for fence in renderer.fences} | set(BLOCKS) | {"plot"}
    assert drawn - fences_in_grammar() == set()


def test_the_grammar_names_no_fence_techwright_does_not_draw():
    drawn = {fence for renderer in RENDERERS for fence in renderer.fences} | set(BLOCKS) | {"plot"}
    assert fences_in_grammar() - drawn == set()


def test_every_diagram_language_has_its_div_form_too():
    """techwright draws :::mermaid ... ::: (the Azure DevOps form) for each diagram language, not the poster blocks."""
    grammar = json.loads((SYNTAXES / "techwright-fences.markdown.tmLanguage.json").read_text(encoding="utf-8"))
    divs: set[str] = set()
    for key, rule in grammar["repository"].items():
        if key.endswith("-div"):
            divs |= set(re.search(r"\(\?i:\((.*?)\)\)", rule["begin"])[1].replace("\\-", "-").split("|"))
    assert divs == {fence for renderer in RENDERERS for fence in renderer.fences}
