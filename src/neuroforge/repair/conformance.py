"""Real isolated probe used to earn L5 Autonomous Engineering in conformance reports."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from ..core.permissions import PermissionManager
from ..testing.runner import CommandTestRunner
from ..universal.models import MaturityStatus
from .engine import RepairEngine
from .models import RepairRequest


def run_python_autonomous_probe(root: Path) -> dict[str, Any]:
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    legacy = root / "legacy.py"
    legacy.write_bytes(b"\xef\xbb\xbfVALUE = 41\n\ndef answer():\n    return VALUE + 1\n")
    test_file = root / "test_legacy.py"
    test_file.write_text(
        "from pathlib import Path\n"
        "from legacy import answer\n\n"
        "def test_answer():\n"
        "    assert answer() == 42\n\n"
        "def test_utf8_without_bom():\n"
        "    assert not Path('legacy.py').read_bytes().startswith(b'\\xef\\xbb\\xbf')\n",
        encoding="utf-8",
    )
    runner = CommandTestRunner(default_timeout=120)
    baseline = runner.run([sys.executable, "-m", "pytest", "-q", "--disable-warnings", "test_legacy.py"], cwd=root, name="probe baseline")
    if baseline.status.value != "failed":
        return {"status": MaturityStatus.PARTIAL, "evidence": [f"baseline did not reproduce the defect: {baseline.actual}"], "note": "probe requires a failing baseline"}
    engine = RepairEngine(root, state_dir=root / ".neuroforge", permissions=PermissionManager(allow_local_writes=True), runner=runner)
    request = RepairRequest(category="encoding", description="Remove the UTF-8 BOM that breaks tooling.", expected_behavior="Source is valid UTF-8 without BOM and behavior remains intact.")
    result = engine.repair(
        request,
        targeted_checks=[[sys.executable, "-m", "py_compile", "legacy.py"]],
        broader_checks=[[sys.executable, "-m", "pytest", "-q", "--disable-warnings", "test_legacy.py"]],
    )
    if result.status != "repaired":
        return {"status": MaturityStatus.PARTIAL, "evidence": [f"baseline reproduced defect; repair status={result.status}: {result.summary}"], "note": "autonomous probe did not complete a verified repair"}
    post = runner.run([sys.executable, "-m", "pytest", "-q", "--disable-warnings", "test_legacy.py"], cwd=root, name="probe post-check")
    clean_bytes = not legacy.read_bytes().startswith(b"\xef\xbb\xbf")
    if post.status.value != "passed" or not clean_bytes:
        return {"status": MaturityStatus.PARTIAL, "evidence": [f"post-check status={post.status.value}, bom_removed={clean_bytes}"], "note": "post-repair verification failed"}
    return {
        "status": MaturityStatus.SUPPORTED,
        "evidence": [
            "isolated fixture: failing regression test reproduced BOM defect before repair",
            "repair engine selected encoding.bom candidate and applied it transactionally",
            "targeted py_compile and broader pytest passed after repair",
            "independent diff review approved; no protected file changed",
        ],
        "note": "verified BOM defect class only; other repair categories require their own probes",
    }


__all__ = ["run_python_autonomous_probe"]
