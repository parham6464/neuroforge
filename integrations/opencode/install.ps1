param(
    [string]$PythonExe = "",
    [string]$OpenCodeConfig = "",
    [switch]$Uninstall,
    [switch]$DryRun,
    [switch]$SkipValidation,
    [switch]$Json
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$pluginSource = Join-Path $PSScriptRoot "neuroforge-plugin"
$skillSource = Join-Path $PSScriptRoot "skills\neuroforge\SKILL.md"

function Find-OpenCode {
    $candidates = @()
    if ($env:OPENCODE_BIN) { $candidates += $env:OPENCODE_BIN }
    $cmd = Get-Command "opencode" -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    $candidates += (Join-Path $env:USERPROFILE ".opencode\bin\opencode.exe")
    $candidates += (Join-Path $env:LOCALAPPDATA "Programs\opencode\opencode.exe")
    $runtimeRoot = Join-Path $env:APPDATA "OpenBot\provider-runtimes\opencode"
    if (Test-Path $runtimeRoot) {
        $candidates += Get-ChildItem $runtimeRoot -Recurse -Filter "opencode.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | ForEach-Object { $_.FullName }
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate -PathType Leaf)) { return $candidate }
    }
    return ""
}

if ([string]::IsNullOrWhiteSpace($OpenCodeConfig)) {
    $OpenCodeConfig = Join-Path $env:USERPROFILE ".config\opencode"
}
$OpenCodeConfig = [System.IO.Path]::GetFullPath($OpenCodeConfig)

$targetPlugin = Join-Path $OpenCodeConfig "plugins\neuroforge"
$targetSkillDir = Join-Path $OpenCodeConfig "skills\neuroforge"
$targetSkill = Join-Path $targetSkillDir "SKILL.md"
$backupRoot = Join-Path $OpenCodeConfig "backups"
$opencodeBin = Find-OpenCode
$opencodeVersion = ""
if ($opencodeBin) {
    try { $opencodeVersion = (& $opencodeBin --version 2>$null | Select-Object -First 1).Trim() } catch { $opencodeVersion = "" }
}

function Write-Result($data, [string]$text) {
    if ($Json) {
        $data | ConvertTo-Json -Depth 6
    } else {
        Write-Host $text
    }
}

if ($Uninstall) {
    $result = [ordered]@{
        ok = $true; action = "uninstall"; config_dir = $OpenCodeConfig; plugin_removed = $false; skill_removed = $false;
        backup = ""; opencode_config_untouched = $true; dry_run = [bool]$DryRun; notes = @()
    }
    if (-not (Test-Path $targetPlugin) -and -not (Test-Path $targetSkill)) {
        $result.notes += "NeuroForge plugin/skill were not installed in this config directory; nothing to remove."
        Write-Result $result "NeuroForge is not installed in $OpenCodeConfig (nothing to remove)."
        exit 0
    }
    if ($DryRun) {
        $result.notes += "Dry run: would remove plugin and skill directories; backups and user config would remain."
        Write-Result $result "Dry run: would uninstall NeuroForge from $OpenCodeConfig"
        exit 0
    }
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $backupDir = Join-Path $backupRoot "neuroforge-$stamp-uninstall"
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    if (Test-Path $targetPlugin) {
        Copy-Item -Recurse -Force $targetPlugin (Join-Path $backupDir "plugins-neuroforge")
        Remove-Item -Recurse -Force $targetPlugin
        $result.plugin_removed = $true
    }
    if (Test-Path $targetSkillDir) {
        Copy-Item -Recurse -Force $targetSkillDir (Join-Path $backupDir "skills-neuroforge")
        Remove-Item -Recurse -Force $targetSkillDir
        $result.skill_removed = $true
    }
    $result.backup = $backupDir
    $result.notes += "Unrelated OpenCode configuration files were not modified."
    Write-Result $result "NeuroForge uninstalled from $OpenCodeConfig. Backup: $backupDir"
    exit 0
}

# ---- resolve and validate Python before touching the config directory
if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) { $PythonExe = $venvPython }
    else {
        $cmd = Get-Command "python" -ErrorAction SilentlyContinue
        if ($cmd) { $PythonExe = $cmd.Source } else { $PythonExe = "python" }
    }
}
try {
    & $PythonExe -c "import neuroforge" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "import neuroforge failed" }
    $resolvedPython = (& $PythonExe -c "import sys; print(sys.executable)").Trim()
    $neuroforgeVersion = (& $PythonExe -c "import neuroforge; print(getattr(neuroforge, '__version__', 'unknown'))").Trim()
} catch {
    Write-Error "Python '$PythonExe' cannot import neuroforge. Run: & '$PythonExe' -m pip install -e '$repoRoot'"
    exit 1
}
if (-not (Test-Path $pluginSource) -or -not (Test-Path $skillSource)) {
    Write-Error "Plugin or skill sources not found under $PSScriptRoot"
    exit 1
}
$pkg = Get-Content (Join-Path $pluginSource "package.json") -Raw | ConvertFrom-Json
$pluginVersion = [string]$pkg.version

$existingPlugin = Test-Path $targetPlugin
$existingSkill = Test-Path $targetSkill
$result = [ordered]@{
    ok = $true; action = "install"; config_dir = $OpenCodeConfig; plugin_dir = $targetPlugin; skill_file = $targetSkill;
    python = $resolvedPython; neuroforge_version = $neuroforgeVersion; plugin_version = $pluginVersion;
    opencode_bin = $opencodeBin; opencode_version = $opencodeVersion; opencode_config_untouched = $true;
    backup = ""; validation = @(); dry_run = [bool]$DryRun; notes = @()
}

if ($DryRun) {
    $result.validation += "dry run: no files written"
    $result.notes += "Plugin auto-discovers from <config>/plugins/<directory>; opencode.json(c) is not modified."
    Write-Result $result "Dry run: would install NeuroForge $pluginVersion plugin for Python $resolvedPython into $OpenCodeConfig"
    exit 0
}

New-Item -ItemType Directory -Force -Path (Split-Path $targetPlugin) | Out-Null
New-Item -ItemType Directory -Force -Path $targetSkillDir | Out-Null

if ($existingPlugin -or $existingSkill) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $backupDir = Join-Path $backupRoot "neuroforge-$stamp"
    if (Test-Path $backupDir) { $backupDir = "$backupDir-$(Get-Random -Minimum 1000 -Maximum 9999)" }
    New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
    if ($existingPlugin) { Copy-Item -Recurse -Force $targetPlugin (Join-Path $backupDir "plugins-neuroforge") }
    if ($existingSkill) { Copy-Item -Recurse -Force $targetSkillDir (Join-Path $backupDir "skills-neuroforge") }
    $result.backup = $backupDir
} else {
    # Back up an unrelated existing skill directory only if it is not ours? Never delete unrelated work.
    if (Test-Path $targetSkillDir) {
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $backupDir = Join-Path $backupRoot "neuroforge-$stamp-skill"
        New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
        Copy-Item -Recurse -Force $targetSkillDir (Join-Path $backupDir "skills-neuroforge")
        $result.backup = $backupDir
    }
}

if (Test-Path $targetPlugin) { Remove-Item -Recurse -Force $targetPlugin }
New-Item -ItemType Directory -Force -Path $targetPlugin | Out-Null
Copy-Item -Force (Join-Path $pluginSource "package.json") (Join-Path $targetPlugin "package.json")
Copy-Item -Recurse -Force (Join-Path $pluginSource "src") (Join-Path $targetPlugin "src")
Copy-Item -Force $skillSource $targetSkill

$runtime = [ordered]@{
    python = $resolvedPython
    pluginVersion = $pluginVersion
    neuroforgeVersion = $neuroforgeVersion
    installedAt = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
}
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $targetPlugin "runtime.json"), ($runtime | ConvertTo-Json), $utf8NoBom)

# ---- validation of installed files
$validationErrors = @()
foreach ($required in @("src\index.js", "src\tools.js", "package.json", "runtime.json")) {
    if (-not (Test-Path (Join-Path $targetPlugin $required) -PathType Leaf)) { $validationErrors += "missing $required in installed plugin" }
}
if (-not (Test-Path $targetSkill -PathType Leaf)) { $validationErrors += "missing installed SKILL.md" }
try {
    $installedPkg = Get-Content (Join-Path $targetPlugin "package.json") -Raw | ConvertFrom-Json
    if ($installedPkg.name -ne "opencode-neuroforge") { $validationErrors += "unexpected package name in installed plugin" }
} catch { $validationErrors += "installed package.json is not valid JSON" }
try {
    $installedRuntime = Get-Content (Join-Path $targetPlugin "runtime.json") -Raw | ConvertFrom-Json
    if (-not (Test-Path $installedRuntime.python -PathType Leaf)) { $validationErrors += "runtime.json python path does not exist" }
} catch { $validationErrors += "installed runtime.json is not valid JSON" }
if (-not $SkipValidation) {
    $nodeCmd = Get-Command "node" -ErrorAction SilentlyContinue
    if ($nodeCmd) {
        $indexUri = ([System.Uri](Resolve-Path (Join-Path $targetPlugin "src\index.js")).Path).AbsoluteUri
        $importCode = "import('$indexUri').then(m => { const p = m.default; if (!p || p.id !== 'neuroforge' || typeof p.setup !== 'function') { console.error('bad plugin export'); process.exit(1); } console.log('plugin export ok'); })"
        $importOut = & $nodeCmd.Source --input-type=module -e $importCode 2>&1
        if ($LASTEXITCODE -ne 0) { $validationErrors += "node could not import installed plugin: $($importOut -join ' ')" }
        else { $result.validation += "node imported installed plugin entry point: id=neuroforge, setup=function" }
    } else {
        $result.validation += "node not found; skipped JS import validation"
    }
    # CLI smoke through the exact validator/analyze path the plugin uses.
    $installedRuntime = Get-Content (Join-Path $targetPlugin "runtime.json") -Raw | ConvertFrom-Json
    try {
        $smoke = & $installedRuntime.python -m neuroforge version 2>&1
        if ($LASTEXITCODE -ne 0) { $validationErrors += "CLI smoke failed: $smoke" } else { $result.validation += "CLI smoke ok: neuroforge $($smoke | Select-Object -First 1)" }
    } catch { $validationErrors += "CLI smoke failed: $($_.Exception.Message)" }
}
if ($validationErrors.Count -gt 0) {
    $result.ok = $false
    $result.validation += $validationErrors
    if ($Json) { Write-Result $result "" } else { Write-Error ("Installation validation failed: " + ($validationErrors -join "; ")) }
    exit 1
}
$result.validation += "installed files present and valid"
$result.notes += "Plugin is auto-discovered from <config>/plugins/neuroforge on OpenCode V2 restart. opencode.json(c) was not modified; no secrets were written."
$lines = @(
    "NeuroForge OpenCode integration installed.",
    "  plugin   : $targetPlugin",
    "  skill    : $targetSkill",
    "  python   : $resolvedPython (neuroforge $neuroforgeVersion)",
    "  version  : plugin $pluginVersion",
    "  backup   : $($result.backup)",
    "  validation: $($result.validation -join ' | ')"
)
if ($opencodeBin) { $lines += "  opencode : $opencodeBin $opencodeVersion" }
$lines += "Restart OpenCode (or reload the background server) to load the neuroforge tools. Check with: opencode serve --standalone + GET /api/plugin, or ask OpenCode to use neuroforge."
Write-Result $result ($lines -join "`n")
exit 0
