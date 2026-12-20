"""Run real test/lint commands and convert output into evidence."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any

from ..core.models import Evidence, TestStatus

_PYTEST_COUNTS = ("passed", "failed", "errors", "skipped", "xfailed", "xpassed", "deselected")


def parse_pytest_summary(output: str) -> dict[str, int]:
    """Parse pytest's final summary line into numeric counts."""
    counts: dict[str, int] = {}
    tail = "\n".join(output.strip().splitlines()[-6:])
    for match in re.finditer(r"(\d+)\s+(passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b", tail):
        number, label = int(match.group(1)), match.group(2)
        key = "errors" if label.startswith("error") else label
        counts[key] = counts.get(key, 0) + number
    return counts


class CommandTestRunner:
    def __init__(self, default_timeout: int = 300) -> None:
        self.default_timeout = default_timeout

    def run(
        self,
        command: list[str] | tuple[str, ...] | str,
        *,
        cwd: str | Path,
        name: str | None = None,
        timeout: int | None = None,
        env: dict[str, str] | None = None,
    ) -> Evidence:
        cwd_path = Path(cwd).expanduser().resolve()
        if isinstance(command, str):
            args = shlex.split(command, posix=False)
            args = [a.strip('"') for a in args]
        else:
            args = [str(a) for a in command]
        if not args:
            raise ValueError("command is empty")
        timeout = timeout or self.default_timeout
        label = name or f"command: {' '.join(args[:4])}"
        merged_env = os.environ.copy()
        merged_env.setdefault("PYTHONIOENCODING", "utf-8")
        if env:
            merged_env.update(env)
        started = time.perf_counter()
        timed_out = False
        try:
            completed = subprocess.run(
                args,
                cwd=str(cwd_path),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=merged_env,
                shell=False,
            )
            exit_code = completed.returncode
            stdout, stderr = completed.stdout or "", completed.stderr or ""
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = -1
            stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", "replace")
            stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else (exc.stderr or b"").decode("utf-8", "replace")
        except FileNotFoundError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            return Evidence(
                kind="command",
                name=label,
                status=TestStatus.BLOCKED,
                expected="command executes successfully",
                actual=f"executable not found: {args[0]}",
                details={"command": args, "cwd": str(cwd_path), "error": str(exc)},
                duration_ms=duration_ms,
            )
        duration_ms = int((time.perf_counter() - started) * 1000)
        combined = stdout + "\n" + stderr
        is_pytest = "pytest" in args[0].lower() or any("pytest" in a.lower() for a in args[:3])
        counts = parse_pytest_summary(combined) if is_pytest else {}
        no_tests = "no tests ran" in combined.lower() or "collected 0 items" in combined.lower()
        if timed_out:
            status = TestStatus.FAILED
            actual = f"timed out after {timeout}s"
        elif exit_code == 0 and not (is_pytest and no_tests):
            status = TestStatus.PASSED
            actual = f"exit=0; {', '.join(f'{k}={v}' for k, v in counts.items())}" if counts else "exit=0"
        elif is_pytest and no_tests:
            status = TestStatus.FAILED
            actual = f"exit={exit_code}; no tests were collected"
        else:
            status = TestStatus.FAILED
            actual = f"exit={exit_code}; {', '.join(f'{k}={v}' for k, v in counts.items())}" if counts else f"exit={exit_code}"
        details: dict[str, Any] = {
            "command": args,
            "cwd": str(cwd_path),
            "exit_code": exit_code,
            "timed_out": timed_out,
            "counts": counts,
            "stdout_tail": stdout[-4000:],
            "stderr_tail": stderr[-2000:],
            "duration_ms": duration_ms,
        }
        return Evidence(
            kind="command",
            name=label,
            status=status,
            expected="exit code 0" + (" and at least one executed test" if is_pytest else ""),
            actual=actual,
            input_data={"command": args, "cwd": str(cwd_path)},
            details=details,
            duration_ms=duration_ms,
        )
