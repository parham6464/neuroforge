"""Shared pytest fixtures. All fixtures are offline and write only under tmp_path or .neuroforge."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture()
def sample_django(repo_root: Path) -> Path:
    return repo_root / "examples" / "sample_django"


@pytest.fixture()
def demo_store(repo_root: Path) -> Path:
    return repo_root / "examples" / "demo_store"


@pytest.fixture()
def copy_sample_django(tmp_path: Path, sample_django: Path) -> Path:
    target = tmp_path / "sample_django"
    shutil.copytree(sample_django, target, ignore=shutil.ignore_patterns(".neuroforge", "__pycache__", "*.pyc", "*.sqlite*"))
    return target
