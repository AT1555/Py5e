"""Dependency-file contract: the pins live in exactly one place each.

requirements.txt is the runtime truth; requirements-dev.txt layers the dev tools
on top of it (-r include): pytest, ruff, pyinstaller, and pyyaml - the tools CI,
the build, and the workflow guard need - are pinned there. The names are asserted,
not the versions: a version bump edits the file only; the pin FORMAT (every
dependency line carries ==) is what the test guards.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def _dep_lines(name):
    # the file's dependency lines: comments and blanks stripped, order kept
    lines = (ROOT / name).read_text(encoding='utf-8').splitlines()
    return [line.strip() for line in lines if line.strip() and not line.strip().startswith('#')]

def _names(deps):
    return {line.split('==')[0] for line in deps}

def test_requirements_is_runtime_only_and_fully_pinned():
    deps = _dep_lines('requirements.txt')
    assert _names(deps) == {'PySide6', 'requests', 'tomli_w'}  # no dev tools in the runtime file
    assert all('==' in line for line in deps)

def test_requirements_dev_layers_runtime_and_pins_the_tools():
    deps = _dep_lines('requirements-dev.txt')
    assert '-r requirements.txt' in deps  # the dev file includes the runtime pins, never duplicates them
    tools = [line for line in deps if line != '-r requirements.txt']
    assert _names(tools) == {'pytest', 'ruff', 'pyinstaller', 'pyyaml'}
    assert all('==' in line for line in tools)  # every dev dep pinned: no unpinned install anywhere