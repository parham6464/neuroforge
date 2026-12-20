"""Extensible language specifications with conservative built-in coverage."""

from __future__ import annotations

from pathlib import Path

from .models import LanguageSpec


def _spec(id: str, name: str, exts: str = "", *, filenames: str = "", shebangs: str = "", category: str = "general", aliases: str = "") -> LanguageSpec:
    return LanguageSpec(
        id=id,
        display_name=name,
        extensions=tuple(exts.split()),
        filenames=tuple(x.lower() for x in filenames.split()),
        shebangs=tuple(shebangs.split()),
        category=category,
        aliases=tuple(aliases.split()),
    )


# This catalogue is a discovery registry, not a support claim. Adapters declare
# their independently validated capabilities in the adapter registry.
BUILTIN_LANGUAGES: tuple[LanguageSpec, ...] = (
    _spec("python", "Python", ".py .pyi .pyw", filenames="sconstruct", shebangs="python python3", aliases="py"),
    _spec("javascript", "JavaScript", ".js .jsx .mjs .cjs", shebangs="node", aliases="js jsx"),
    _spec("typescript", "TypeScript", ".ts .tsx .mts .cts", aliases="ts tsx"),
    _spec("java", "Java", ".java", filenames="jenkinsfile"),
    _spec("c", "C", ".c .h"),
    _spec("cpp", "C++", ".cpp .cc .cxx .hpp .hh .hxx .ipp", aliases="c++ cplusplus"),
    _spec("csharp", "C#", ".cs .csx", aliases="c#"),
    _spec("go", "Go", ".go", filenames="go.mod", shebangs="go", aliases="golang"),
    _spec("rust", "Rust", ".rs", shebangs="rust-script"),
    _spec("php", "PHP", ".php .phtml", shebangs="php"),
    _spec("ruby", "Ruby", ".rb .rake .gemspec .ru", filenames="gemfile rakefile", shebangs="ruby"),
    _spec("kotlin", "Kotlin", ".kt .kts", shebangs="kotlin"),
    _spec("swift", "Swift", ".swift", shebangs="swift"),
    _spec("objective-c", "Objective-C", ".m .mm", aliases="objc objectivec"),
    _spec("scala", "Scala", ".scala .sc", shebangs="scala"),
    _spec("dart", "Dart", ".dart", shebangs="dart"),
    _spec("elixir", "Elixir", ".ex .exs", shebangs="elixir"),
    _spec("erlang", "Erlang", ".erl .hrl"),
    _spec("haskell", "Haskell", ".hs .lhs", shebangs="runhaskell"),
    _spec("fsharp", "F#", ".fs .fsx .fsi", aliases="f#"),
    _spec("ocaml", "OCaml", ".ml .mli"),
    _spec("clojure", "Clojure", ".clj .cljs .cljc .edn", shebangs="clojure bb"),
    _spec("lisp", "Lisp", ".lisp .lsp .cl .el", shebangs="sbcl"),
    _spec("lua", "Lua", ".lua .rockspec", shebangs="lua"),
    _spec("perl", "Perl", ".pl .pm .t", shebangs="perl"),
    _spec("julia", "Julia", ".jl", shebangs="julia"),
    _spec("r", "R", ".r .rmd", shebangs="rscript"),
    _spec("matlab", "MATLAB", ".m", category="scientific"),
    _spec("zig", "Zig", ".zig", shebangs="zig"),
    _spec("nim", "Nim", ".nim .nims .nimble"),
    _spec("crystal", "Crystal", ".cr", shebangs="crystal"),
    _spec("d", "D", ".d"),
    _spec("fortran", "Fortran", ".f .for .f77 .f90 .f95 .f03 .f08"),
    _spec("cobol", "COBOL", ".cob .cbl .cobol .cpy"),
    _spec("assembly", "Assembly", ".asm .s .nasm", aliases="asm"),
    _spec("html", "HTML", ".html .htm .xhtml", category="web", aliases="htm"),
    _spec("css", "CSS", ".css", category="web"),
    _spec("scss", "SCSS", ".scss", category="web"),
    _spec("sass", "Sass", ".sass", category="web"),
    _spec("less", "Less", ".less", category="web"),
    _spec("vue", "Vue SFC", ".vue", category="web"),
    _spec("svelte", "Svelte", ".svelte", category="web"),
    _spec("astro", "Astro", ".astro", category="web"),
    _spec("graphql", "GraphQL", ".graphql .gql", category="web"),
    _spec("sql", "SQL", ".sql", category="data"),
    _spec("plsql", "PL/SQL", ".pls .plsql .pkb .pks .pck", category="data", aliases="pl/sql"),
    _spec("tsql", "T-SQL", ".tsql", category="data", aliases="t-sql"),
    _spec("plpgsql", "PL/pgSQL", ".pgsql .plpgsql", category="data", aliases="pl/pgsql"),
    _spec("protobuf", "Protobuf", ".proto", category="infra"),
    _spec("thrift", "Thrift", ".thrift", category="infra"),
    _spec("gdscript", "GDScript", ".gd", category="game"),
    _spec("hlsl", "HLSL", ".hlsl .fx .fxh .cginc", category="game"),
    _spec("glsl", "GLSL", ".glsl .vert .frag .geom .comp .tesc .tese", category="game"),
    _spec("wgsl", "WGSL", ".wgsl", category="game"),
    _spec("shaderlab", "ShaderLab", ".shader", category="game"),
    _spec("bash", "Bash", ".sh .bash .zsh", shebangs="bash sh zsh", category="infra", aliases="shell"),
    _spec("powershell", "PowerShell", ".ps1 .psm1 .psd1", shebangs="pwsh powershell", category="infra"),
    _spec("dockerfile", "Dockerfile", filenames="dockerfile containerfile", category="infra"),
    _spec("yaml", "YAML", ".yaml .yml", category="config"),
    _spec("toml", "TOML", ".toml", category="config"),
    _spec("json", "JSON", ".json .jsonc .json5", category="config"),
    _spec("hcl", "HCL", ".hcl", category="infra"),
    _spec("terraform", "Terraform", ".tf .tfvars .tfstate", category="infra"),
    _spec("nix", "Nix", ".nix", category="infra"),
    _spec("xml", "XML", ".xml .xsd .xsl .xslt .xaml", category="config"),
    _spec("ini", "INI", ".ini .cfg .conf .properties", category="config"),
    _spec("solidity", "Solidity", ".sol", category="smart-contract"),
    _spec("vyper", "Vyper", ".vy", category="smart-contract"),
    _spec("move", "Move", ".move", category="smart-contract"),
    _spec("cairo", "Cairo", ".cairo", category="smart-contract"),
    _spec("markdown", "Markdown", ".md .mdx .markdown", category="docs"),
    _spec("rst", "reStructuredText", ".rst", category="docs"),
    _spec("text", "Plain text", ".txt", category="docs"),
)


class LanguageRegistry:
    """Registry keyed by extension, filenames and shebang; safe to extend at runtime."""

    def __init__(self, specs: tuple[LanguageSpec, ...] | list[LanguageSpec] = BUILTIN_LANGUAGES) -> None:
        self._specs: dict[str, LanguageSpec] = {}
        self._extensions: dict[str, str] = {}
        self._filenames: dict[str, str] = {}
        self._shebangs: list[tuple[str, str]] = []
        self._aliases: dict[str, str] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: LanguageSpec) -> None:
        if not spec.id or not spec.display_name:
            raise ValueError("language spec requires id and display_name")
        self._specs[spec.id] = spec
        for ext in spec.extensions:
            self._extensions[ext.lower()] = spec.id
        for name in spec.filenames:
            self._filenames[name.lower()] = spec.id
        for shebang in spec.shebangs:
            self._shebangs.append((shebang.lower(), spec.id))
        self._aliases[spec.id] = spec.id
        for alias in spec.aliases:
            self._aliases[alias.lower()] = spec.id

    def get(self, language: str) -> LanguageSpec | None:
        return self._specs.get(self._aliases.get(language.lower(), language.lower()))

    def all(self) -> list[LanguageSpec]:
        return list(self._specs.values())

    def detect(self, path: str | Path, text: str | None = None) -> str:
        """Return a language id or ``unknown``; content resolves ambiguous extensions."""
        p = Path(path)
        name = p.name.lower()
        compound = "".join(p.suffixes[-2:]).lower() if name.endswith(".d.ts") else ""
        if name in self._filenames:
            return self._filenames[name]
        if name.startswith("dockerfile."):
            return "dockerfile"
        if compound and compound in self._extensions:
            return self._extensions[compound]
        suffix = p.suffix.lower()
        if suffix in {".yaml", ".yml"} and text:
            head = text[:4000].lower()
            if "apiVersion:" in text and ("kind: Deployment" in text or "kind: Service" in text or "kind: Pod" in text or "kind: CronJob" in text or "kind: StatefulSet" in text):
                return "kubernetes"
            if "---" in text and "hosts:" in head and ("tasks:" in head or "become:" in head):
                return "ansible"
            if "apiVersion:" in text and "name:" in head and ("{{" in text or "chart" in head):
                return "helm"
        if suffix == ".m" and text:
            # Objective-C uses @interface/#import; MATLAB uses function/%%/end.
            if any(token in text for token in ("#import", "@interface", "@implementation", "@autoreleasepool", "NSString")):
                return "objective-c"
            if any(token in text[:3000] for token in ("\n%", "\nfunction ", "\nend\n", "disp(", "zeros(")):
                return "matlab"
            return "objective-c"
        if suffix in self._extensions:
            return self._extensions[suffix]
        if text:
            first = text.splitlines()[0].strip().lower() if text.splitlines() else ""
            if first.startswith("#!"):
                for marker, language in self._shebangs:
                    if marker in first:
                        return language
        return "unknown"

    def extension_map(self) -> dict[str, str]:
        return dict(self._extensions)


DEFAULT_LANGUAGE_REGISTRY = LanguageRegistry()
