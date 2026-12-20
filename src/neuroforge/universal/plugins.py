"""Formal adapter registry with explicit capability declarations and error isolation.

Third-party adapters are Python code and therefore run with the host's privileges.
NeuroForge never imports adapters declared inside the inspected project and never
loads installed entry points unless the caller explicitly opts in. A future
subprocess sandbox can implement the same interface without changing the core.
"""

from __future__ import annotations

from collections.abc import Callable
from importlib import metadata as importlib_metadata
from typing import Any

from .adapters.base import LanguageAdapter
from .adapters.builtins import get_builtin_adapters
from .models import AdapterMetadata, SupportLevel

ENTRY_POINT_GROUP = "neuroforge.adapters"


class AdapterRegistry:
    def __init__(self, *, builtins: bool = True, load_entry_points: bool = False) -> None:
        self._adapters: dict[str, LanguageAdapter] = {}
        self.load_errors: list[dict[str, str]] = []
        self.source: dict[str, str] = {}
        if builtins:
            for adapter in get_builtin_adapters().values():
                self.register(adapter)
        if load_entry_points:
            self.load_entry_points()

    @staticmethod
    def validate(adapter: LanguageAdapter) -> AdapterMetadata:
        if not isinstance(adapter, LanguageAdapter):
            raise TypeError("adapter must implement the LanguageAdapter interface")
        meta = adapter.metadata
        if not isinstance(meta, AdapterMetadata):
            raise TypeError("adapter.metadata must be AdapterMetadata")
        if not meta.id or not meta.version or not meta.display_name:
            raise ValueError("adapter metadata requires id, version and display_name")
        parts = meta.version.split(".")
        if len(parts) < 2 or not all(part.isdigit() for part in parts[:2]):
            raise ValueError("adapter metadata.version must look like MAJOR.MINOR[.PATCH]")
        if not meta.languages:
            raise ValueError("adapter must declare at least one language")
        caps = adapter.capabilities
        if caps.repair_categories and not (caps.parse and caps.semantic):
            raise ValueError("repair capability requires declared parse and semantic capabilities")
        if caps.index and not caps.parse:
            raise ValueError("index capability requires parse capability")
        if caps.runtime_inspection and not caps.native_tests:
            raise ValueError("runtime inspection requires native test capability")
        return meta

    def register(self, adapter: LanguageAdapter, *, replace: bool = False) -> None:
        meta = self.validate(adapter)
        if meta.id in self._adapters and not replace:
            raise ValueError(f"adapter already registered: {meta.id}")
        self._adapters[meta.id] = adapter
        self.source[meta.id] = meta.source

    def unregister(self, adapter_id: str) -> bool:
        self.source.pop(adapter_id, None)
        return self._adapters.pop(adapter_id, None) is not None

    def load_entry_points(self) -> list[str]:
        """Load explicitly installed entry points; one broken plugin never hides the rest."""
        loaded: list[str] = []
        try:
            points = importlib_metadata.entry_points()
            selected = points.select(group=ENTRY_POINT_GROUP) if hasattr(points, "select") else points.get(ENTRY_POINT_GROUP, [])
        except Exception as exc:  # broken environment metadata must not sink discovery
            self.load_errors.append({"adapter": "<entry-points>", "error": f"{type(exc).__name__}: {exc}"})
            return loaded
        for point in selected:
            try:
                factory = point.load()
                if not callable(factory):
                    raise TypeError("entry point must resolve to an adapter factory")
                adapter = factory()
                if isinstance(adapter, LanguageAdapter):
                    adapter.metadata.source = f"entry_point:{point.name}"
                self.register(adapter)
                loaded.append(point.name)
            except Exception as exc:
                self.load_errors.append({"adapter": str(getattr(point, "name", "unknown")), "error": f"{type(exc).__name__}: {exc}"})
        return loaded

    def get(self, adapter_id: str) -> LanguageAdapter | None:
        return self._adapters.get(adapter_id)

    def for_language(self, language: str) -> list[LanguageAdapter]:
        return [adapter for adapter in self._adapters.values() if language in adapter.metadata.languages]

    def all(self) -> list[LanguageAdapter]:
        return list(self._adapters.values())

    def metadata(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for adapter in self._adapters.values():
            caps = adapter.capabilities
            rows.append(
                {
                    "id": adapter.metadata.id,
                    "version": adapter.metadata.version,
                    "display_name": adapter.metadata.display_name,
                    "languages": list(adapter.metadata.languages),
                    "frameworks": list(adapter.metadata.frameworks),
                    "capabilities": caps.to_dict(),
                    "support_level": int(adapter.support_level()),
                    "support_label": adapter.support_level().label,
                    "source": self.source.get(adapter.metadata.id, adapter.metadata.source),
                    "requires": list(adapter.metadata.requires),
                    "security_constraints": list(adapter.metadata.security_constraints),
                }
            )
        return rows

    def safe_call(self, adapter_id: str, operation: str, *args: Any, default: Any = None, **kwargs: Any) -> Any:
        """Invoke an optional adapter method; record failure and return ``default``."""
        adapter = self.get(adapter_id)
        if adapter is None:
            self.load_errors.append({"adapter": adapter_id, "operation": operation, "error": "adapter not registered"})
            return default
        method: Callable[..., Any] | None = getattr(adapter, operation, None)
        if method is None:
            self.load_errors.append({"adapter": adapter_id, "operation": operation, "error": "operation missing"})
            return default
        try:
            return method(*args, **kwargs)
        except NotImplementedError:
            return default
        except Exception as exc:
            self.load_errors.append({"adapter": adapter_id, "operation": operation, "error": f"{type(exc).__name__}: {exc}"})
            return default

    def support_matrix(self) -> list[dict[str, Any]]:
        return [
            {
                "adapter": row["id"],
                "languages": row["languages"],
                "level": row["support_level"],
                "support_label": row["support_label"],
                "semantic": row["capabilities"]["semantic"],
                "native_build": row["capabilities"]["native_build"],
                "native_tests": row["capabilities"]["native_tests"],
                "runtime": row["capabilities"]["runtime_inspection"],
                "repairs": row["capabilities"]["repair_categories"],
            }
            for row in self.metadata()
        ]


def build_adapter_registry(*, load_entry_points: bool = False) -> AdapterRegistry:
    return AdapterRegistry(builtins=True, load_entry_points=load_entry_points)


__all__ = ["AdapterRegistry", "ENTRY_POINT_GROUP", "SupportLevel", "build_adapter_registry"]
