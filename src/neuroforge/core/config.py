"""Configuration loading.

Secrets are never stored in configuration files. The optional LLM provider reads
its API key from an environment variable whose *name* is in the config.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..errors import ConfigError
from ..workspace import find_project_root

DEFAULT_STATE_DIR = ".neuroforge"


@dataclass
class ProviderConfig:
    kind: str = "openai_compatible"
    base_url: str = ""
    model: str = ""
    api_key_env: str = "NEUROFORGE_LLM_API_KEY"
    timeout_seconds: int = 60
    enabled: bool = False


@dataclass
class NeuroForgeConfig:
    project_root: Path
    state_dir: Path
    global_home: Path
    allow_network: bool = False
    allow_local_writes: bool = True
    test_command: list[str] = field(default_factory=list)
    lint_command: list[str] = field(default_factory=list)
    protected_paths: list[str] = field(default_factory=lambda: [".env", ".env.*", "**/*.pem", "**/*.key"])
    never_touch: list[str] = field(default_factory=list)
    max_index_files: int = 20000
    max_file_bytes: int = 800_000
    max_context_chars: int = 48000
    extra_ignore: list[str] = field(default_factory=list)
    provider: ProviderConfig = field(default_factory=ProviderConfig)
    research_feeds_file: str = ""

    # ------------------------------------------------------------------ helpers
    @property
    def memory_dir(self) -> Path:
        return self.state_dir / "memory"

    @property
    def evidence_dir(self) -> Path:
        return self.state_dir / "evidence"

    @property
    def traces_dir(self) -> Path:
        return self.state_dir / "traces"

    @property
    def index_path(self) -> Path:
        return self.state_dir / "index.sqlite"

    @property
    def research_dir(self) -> Path:
        return self.global_home / "research"

    def ensure_state_dirs(self) -> None:
        for path in (
            self.state_dir,
            self.memory_dir / "decisions",
            self.memory_dir / "failures",
            self.memory_dir / "sessions",
            self.memory_dir / "benchmarks",
            self.evidence_dir,
            self.traces_dir,
            self.research_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def to_public_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["project_root"] = str(self.project_root)
        data["state_dir"] = str(self.state_dir)
        data["global_home"] = str(self.global_home)
        return data


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"configuration in {path} must be a JSON object")
    return data


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_config(project_root: str | Path | None = None) -> NeuroForgeConfig:
    """Load configuration for a project from ``.neuroforge/config.json`` + env."""
    root = Path(project_root).expanduser().resolve() if project_root else find_project_root()
    if not root.exists() or not root.is_dir():
        raise ConfigError(f"project root does not exist: {root}")
    state_dir = root / DEFAULT_STATE_DIR
    data = _load_json(state_dir / "config.json")
    known = {f for f in NeuroForgeConfig.__dataclass_fields__ if f not in {"project_root", "state_dir", "global_home"}}
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"unknown configuration keys: {', '.join(sorted(unknown))}")
    global_home = Path(
        os.environ.get("NEUROFORGE_HOME") or data.get("global_home") or (Path.home() / ".neuroforge")
    ).expanduser().resolve()
    provider_data = data.pop("provider", {}) or {}
    if not isinstance(provider_data, dict):
        raise ConfigError("provider configuration must be an object")
    provider_fields = {f for f in ProviderConfig.__dataclass_fields__}
    provider = ProviderConfig(**{k: v for k, v in provider_data.items() if k in provider_fields})
    config_values: dict[str, Any] = {k: v for k, v in data.items() if k in known}
    config = NeuroForgeConfig(
        project_root=root,
        state_dir=state_dir,
        global_home=global_home,
        provider=provider,
        **config_values,
    )
    config.allow_network = _bool_env("NEUROFORGE_ALLOW_NETWORK", bool(config.allow_network))
    return config


def write_default_config(project_root: str | Path, force: bool = False) -> Path:
    """Create ``.neuroforge/config.json`` with safe defaults; never overwrites unless forced."""
    root = Path(project_root).expanduser().resolve()
    state_dir = root / DEFAULT_STATE_DIR
    state_dir.mkdir(parents=True, exist_ok=True)
    config_path = state_dir / "config.json"
    if config_path.exists() and not force:
        return config_path
    default = {
        "allow_network": False,
        "allow_local_writes": True,
        "test_command": [],
        "lint_command": [],
        "extra_ignore": [],
        "provider": {
            "kind": "openai_compatible",
            "base_url": "",
            "model": "",
            "api_key_env": "NEUROFORGE_LLM_API_KEY",
            "enabled": False,
        },
    }
    config_path.write_text(json.dumps(default, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return config_path
