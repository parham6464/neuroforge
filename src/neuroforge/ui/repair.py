"""Transactional UI overflow repair with before/after real-browser evidence."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..core.models import new_id
from ..repair import RepairEngine, RepairRequest
from ..testing.browser import DEFAULT_VIEWPORTS
from .browser_engine import BrowserEngineeringEngine, UIAuditResult

_VIEWPORT_MAP = {name: (name, width, height) for name, width, height in DEFAULT_VIEWPORTS}


@dataclass
class UIRepairResult:
    url: str
    verified: bool
    repair: dict[str, Any]
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    before_screenshots: list[str] = field(default_factory=list)
    after_screenshots: list[str] = field(default_factory=list)
    viewport_comparison: dict[str, dict[str, Any]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "verified": self.verified,
            "repair": self.repair,
            "before": self.before,
            "after": self.after,
            "before_screenshots": self.before_screenshots,
            "after_screenshots": self.after_screenshots,
            "viewport_comparison": self.viewport_comparison,
            "notes": self.notes,
        }


class UIRepairService:
    def __init__(self, project_root: str | Path, *, state_dir: str | Path | None = None, browser: BrowserEngineeringEngine | None = None) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.state_dir = Path(state_dir) if state_dir else self.root / ".neuroforge"
        self.browser = browser or BrowserEngineeringEngine()

    def repair_overflow(
        self,
        url: str,
        *,
        viewports: tuple[tuple[str, int, int], ...] | list[tuple[str, int, int]] | None = None,
        css_files: list[str] | None = None,
        max_attempts: int = 2,
    ) -> UIRepairResult:
        vps = list(viewports or (("mobile-390", 390, 844), ("small-320", 320, 640), ("desktop-1440", 1440, 900)))
        run_id = new_id("uirepair")
        evidence_dir = self.state_dir / "ui_evidence" / run_id
        before_dir = evidence_dir / "before"
        after_dir = evidence_dir / "after"
        before = self.browser.audit(url, viewports=vps, screenshot_dir=before_dir, screenshot_prefix="before-")
        overflow_vps = [vp for vp in before.viewports if vp.get("overflow")]
        offenders: list[str] = []
        for vp in overflow_vps:
            for item in vp.get("overflow_elements", []):
                if item not in offenders:
                    offenders.append(item)
        if not overflow_vps or not offenders:
            return UIRepairResult(
                url=url,
                verified=before.status == "passed",
                repair={"status": "no_defect", "summary": "No reproducible horizontal overflow was found; nothing was changed.", "changed_files": []},
                before=before.to_dict(),
                after=before.to_dict(),
                before_screenshots=list(before.screenshots),
                notes=["UI repair only runs after real browser overflow evidence is observed."],
            )
        if css_files is None:
            css_files = []
            for current, dirs, names in os.walk(self.root):
                dirs[:] = sorted(d for d in dirs if d not in {".git", ".neuroforge", "node_modules", ".venv", "venv", "dist", "build"})
                for name in sorted(names):
                    if name.lower().endswith(".css"):
                        css_files.append((Path(current) / name).relative_to(self.root).as_posix())
            css_files = css_files[:60]
        viewport_tokens = ",".join(f"{name}:{width}x{height}" for name, width, height in vps)
        verify_cmd = [sys.executable, "-m", "neuroforge.ui.verify_browser", "--url", url, "--viewports", viewport_tokens, "--json"]
        min_failing_width = min(int(vp.get("width") or 390) for vp in overflow_vps)
        output_summary = "; ".join(f"{vp['name']}: {vp.get('overflow_elements', [])[:3]}" for vp in overflow_vps)
        request = RepairRequest(
            category="ui_overflow",
            description=f"Fix the reproducible horizontal overflow at {url} without hiding content or redesigning the page.",
            defect_id=f"ui-overflow-{run_id}",
            target_files=css_files,
            output_excerpt=output_summary,
            metadata={
                "overflow_elements": offenders,
                "viewport_width": min_failing_width,
                "reproduction_command": verify_cmd,
                "ui_evidence": {"before_screenshots": before.screenshots, "viewports": [vp["name"] for vp in overflow_vps]},
            },
        )
        engine = RepairEngine(self.root, state_dir=self.state_dir, max_attempts=max_attempts)
        repair = engine.repair(request, targeted_checks=[verify_cmd], max_attempts=max_attempts)
        after = self.browser.audit(url, viewports=vps, screenshot_dir=after_dir, screenshot_prefix="after-")
        comparison: dict[str, dict[str, Any]] = {}
        for before_vp in before.viewports:
            name = before_vp["name"]
            after_vp = next((vp for vp in after.viewports if vp["name"] == name), {})
            comparison[name] = {
                "width": before_vp.get("width"),
                "overflow_before": bool(before_vp.get("overflow")),
                "overflow_after": bool(after_vp.get("overflow")),
                "scroll_width_before": before_vp.get("scroll_width"),
                "scroll_width_after": after_vp.get("scroll_width"),
                "client_width_before": before_vp.get("client_width"),
                "client_width_after": after_vp.get("client_width"),
                "status_before": before_vp.get("status"),
                "status_after": after_vp.get("status"),
            }
        verified = bool(repair.status == "repaired" and before.status == "failed" and after.status == "passed" and all(not row["overflow_after"] for row in comparison.values()))
        notes = [
            "Repair passed through transactional snapshot/validation/independent diff review.",
            "Before and after screenshots were captured from the same viewports and URL.",
            "Verification is limited to this browser engine, URL and viewport set.",
        ]
        if repair.status != "repaired":
            notes.append(f"Repair status is {repair.status}; any partial edit was rolled back by RepairEngine.")
        return UIRepairResult(
            url=url,
            verified=verified,
            repair=repair.to_dict(),
            before=before.to_dict(),
            after=after.to_dict(),
            before_screenshots=list(before.screenshots),
            after_screenshots=list(after.screenshots),
            viewport_comparison=comparison,
            notes=notes,
        )


__all__ = ["UIRepairResult", "UIRepairService"]
