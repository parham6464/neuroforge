"""Lightweight generic analyzer for other languages and configuration files."""

from __future__ import annotations

import re

from .base import FileAnalysis, ImportRef, SymbolInfo

_CODE_LANGUAGES = {
    "go", "rust", "java", "kotlin", "c", "cpp", "csharp", "php", "ruby", "swift", "scala",
    "solidity", "vyper", "move", "cairo", "gdscript", "objective-c", "dart", "elixir", "erlang",
    "haskell", "fsharp", "ocaml", "clojure", "lisp", "lua", "perl", "julia", "r", "matlab",
    "zig", "nim", "crystal", "d", "fortran", "cobol", "assembly", "bash", "powershell",
    "sql", "plsql", "tsql", "plpgsql", "graphql", "protobuf", "thrift", "terraform", "hcl",
}


class GenericAnalyzer:
    def analyze(self, text: str, path: str, language: str = "generic") -> FileAnalysis:
        analysis = FileAnalysis(path=path, language=language if language in _CODE_LANGUAGES else "text", size=len(text.encode("utf-8")))
        if language not in _CODE_LANGUAGES:
            return analysis
        for index, line in enumerate(text.splitlines(), start=1):
            m = re.match(r"^\s*(?:import|#include|using|require|use)\s*[\(<\"]?([^;\"\)>]+)", line)
            if m:
                analysis.imports.append(ImportRef(raw=m.group(1).strip(), line=index))
            cm = re.match(r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|abstract\s+|final\s+|sealed\s+|export\s+|pub(?:\([^)]*\))?\s+|open\s+|data\s+|partial\s+|template\s+)?(class|interface|struct|enum|trait|protocol|object|contract|library|record|type)\s+(\w+)", line)
            if cm:
                analysis.symbols.append(SymbolInfo(name=cm.group(2), kind=cm.group(1), line=index, signature=line.strip()[:160]))
            elif (objc := re.match(r"^\s*@(interface|implementation|protocol)\s+(\w+)", line)):
                analysis.symbols.append(SymbolInfo(name=objc.group(2), kind=objc.group(1), line=index, signature=line.strip()[:160]))
            elif (module := re.match(r"^\s*module\s+[\w:]+::(\w+)", line)):
                analysis.symbols.append(SymbolInfo(name=module.group(1), kind="module", line=index, signature=line.strip()[:160]))
            fm = re.match(r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|async\s+|export\s+|override\s+|suspend\s+|inline\s+|external\s+|pub(?:\([^)]*\))?\s+)*(?:function|func|fn|fun|void|int|String|boolean|bool|def)\s+(\w+)\s*\(", line)
            if fm and not line.rstrip().endswith(";"):
                analysis.symbols.append(SymbolInfo(name=fm.group(1), kind="function", line=index, signature=line.strip()[:160]))
        return analysis
