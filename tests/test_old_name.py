"""techwright was called py-doc: what was made under the old name keeps working."""

import json
import logging
import os
import subprocess
import sys

import pytest

from techwright import app, wave
from techwright.config import find_config, load_config
from techwright.lint.vale_config import parse_vale
from techwright.site.engines import engine_for


def test_py_doc_yml_is_found_and_read_with_a_note(tmp_path, caplog):
    (tmp_path / "py-doc.yml").write_text("lint:\n  exclude: [old]\n", encoding="utf-8")
    found = find_config(tmp_path)
    assert found == tmp_path / "py-doc.yml"
    with caplog.at_level(logging.WARNING):
        load_config(found)
    assert "rename it to techwright.yml" in caplog.text


def test_techwright_yml_is_taken_over_py_doc_yml(tmp_path):
    (tmp_path / "py-doc.yml").write_text("{}\n", encoding="utf-8")
    (tmp_path / "techwright.yml").write_text("{}\n", encoding="utf-8")
    assert find_config(tmp_path) == tmp_path / "techwright.yml"


def test_a_project_ignoring_py_doc_also_ignores_techwright_once(tmp_path):
    (tmp_path / ".gitignore").write_text("build/\n.py-doc/\n", encoding="utf-8")
    (tmp_path / "techwright.yml").write_text("{}\n", encoding="utf-8")
    load_config(tmp_path / "techwright.yml")
    load_config(tmp_path / "techwright.yml")
    assert (tmp_path / ".gitignore").read_text(encoding="utf-8") == "build/\n.py-doc/\n\n.techwright/\n"


def test_a_gitignore_without_py_doc_is_left_alone(tmp_path):
    (tmp_path / ".gitignore").write_text("build/\n", encoding="utf-8")
    (tmp_path / "techwright.yml").write_text("{}\n", encoding="utf-8")
    load_config(tmp_path / "techwright.yml")
    assert (tmp_path / ".gitignore").read_text(encoding="utf-8") == "build/\n"


def _python(code, **env):
    run = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env={**os.environ, **env}, check=True
    )
    return run.stdout.strip()


def test_old_environment_variables_are_read_as_techwright_ones():
    code = "import os, techwright; print(os.environ['TECHWRIGHT_CACHE'], os.environ['TECHWRIGHT_WEB_PORT'])"
    assert _python(code, PY_DOC_CACHE="/c", PYDOC_WEB_PORT="9", TECHWRIGHT_WEB_PORT="7") == "/c 7"


def test_py_doc_imports_are_the_techwright_modules():
    code = (
        "import py_doc, py_doc.convert, techwright, techwright.convert\n"
        "from py_doc import render_diagram\n"
        "from py_doc.lint import DocLinter\n"
        "print(py_doc is techwright, py_doc.convert is techwright.convert, techwright.convert.__spec__.name)"
    )
    assert _python(code) == "True True techwright.convert"


def test_vale_rules_under_the_old_style_name_are_the_techwright_rules(tmp_path):
    settings = parse_vale({"rules": {"PyDoc.PassiveVoice": "off"}}, tmp_path)
    assert list(settings.rules) == ["Techwright.PassiveVoice"]


def test_a_mkdocs_site_made_by_py_doc_keeps_its_navigation_file(tmp_path):
    (tmp_path / "py-doc-nav.yml").write_text("nav: []\n", encoding="utf-8")
    (tmp_path / "mkdocs.yml").write_text("INHERIT: py-doc-nav.yml\nsite_name: Old\n", encoding="utf-8")
    engine = engine_for("mkdocs", tmp_path)
    assert engine.write_nav([]) == tmp_path / "py-doc-nav.yml"
    assert not (tmp_path / "techwright-nav.yml").exists()
    assert engine.check() == []


def test_a_starlight_site_made_by_py_doc_keeps_its_sidebar_file(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "py-doc-sidebar.json").write_text("[]\n", encoding="utf-8")
    (tmp_path / "astro.config.mjs").write_text("import sidebar from './src/py-doc-sidebar.json';\n", encoding="utf-8")
    engine = engine_for("starlight", tmp_path)
    assert engine.write_nav([]) == tmp_path / "src" / "py-doc-sidebar.json"
    assert engine.check() == []


def test_the_wave_widget_replaces_its_old_name(tmp_path):
    other = {"label": "mine"}
    (tmp_path / "widgets.json").write_text(json.dumps({"py-doc-preview": {"old": 1}, "mine": other}), encoding="utf-8")
    assert wave.install_widget(tmp_path, wave.widget())[0] == "updated"
    widgets = json.loads((tmp_path / "widgets.json").read_text(encoding="utf-8"))
    assert set(widgets) == {"mine", wave.WIDGET_NAME} and widgets["mine"] == other


def test_the_py_doc_command_notes_its_new_name_and_runs(monkeypatch, capsys):
    monkeypatch.setattr(app, "main", lambda: 3)
    with pytest.raises(SystemExit) as stopped:
        app.run_old_name()
    assert stopped.value.code == 3
    assert "py-doc is now called techwright" in capsys.readouterr().err
