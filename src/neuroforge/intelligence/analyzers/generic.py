"""Lightweight generic analyzer for other languages and configuration files."""

from __future__ import annotations

import re

from .base import FileAnalysis, ImportRef, SymbolInfo

_CODE_LANGUAGES = {"go", "rust", "java", "kotlin", "c", "cpp", "csharp", "php", "ruby", "swift", "scala"}


class GenericAnalyzer:
    def analyze(self, text: str, path: str, language: str = "generic") -> FileAnalysis:
        analysis = FileAnalysis(path=path, language=language if language in _CODE_LANGUAGES else "text", size=len(text.encode("utf-8")))
        if language not in _CODE_LANGUAGES:
            return analysis
        for index, line in enumerate(text.splitlines(), start=1):
            m = re.match(r"^\s*(?:import|#include|using|require|use)\s*[\(<\"]?([^;\"\)>]+)", line)
            if m:
                analysis.imports.append(ImportRef(raw=m.group(1).strip(), line=index))
            cm = re.match(r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|abstract\s+|final\s+|sealed\s+|export\s+)*(class|interface|struct|enum|trait|protocol|object)\s+(\w+)", line)
            if cm:
                analysis.symbols.append(SymbolInfo(name=cm.group(2), kind=cm.group(1), line=index, signature=line.strip()[:160]))
            fm = re.match(r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|async\s+|export\s+)*(?:func|fn|fun|void|int|String|boolean|bool|def)\s+(\w+)\s*\(", line)
            if fm and not line.rstrip().endswith(";"):
                analysis.symbols.append(SymbolInfo(name=fm.group(1), kind="function", line=index, signature=line.strip()[:160]))
        return analysis
