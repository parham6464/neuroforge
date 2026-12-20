param(
    [string]$PythonExe = "",
    [string]$OpenCodeConfig = ""
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$pluginSource = Join-Path $PSScriptRoot "neuroforge-plugin"
$skillSource = Join-Path $PSScriptRoot "skills\neuroforge"

if ([string]::IsNullOrWhiteSpace($OpenCodeConfig)) {
    $OpenCodeConfig = Join-Path $env:USERPROFILE ".config\opencode"
}
if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) { $PythonExe = $venvPython } else { $PythonExe = "python" }
}

& $PythonExe -c "import neuroforge" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Python '$PythonExe' cannot import neuroforge. Run: & '$PythonExe' -m pip install -e '$repoRoot'"
    exit 1
}
$resolvedPython = (& $PythonExe -c "import sys; print(sys.executable)").Trim()

$targetPlugin = Join-Path $OpenCodeConfig "plugins\neuroforge"
$targetSkill = Join-Path $OpenCodeConfig "skills\neuroforge"
New-Item -ItemType Directory -Force -Path (Split-Path $targetPlugin) | Out-Null
New-Item -ItemType Directory -Force -Path $targetSkill | Out-Null
if (Test-Path $targetPlugin) { Remove-Item -Recurse -Force $targetPlugin }
Copy-Item -Recurse -Force $pluginSource $targetPlugin
Copy-Item -Force (Join-Path $skillSource "SKILL.md") (Join-Path $targetSkill "SKILL.md")

$runtime = @{ python = $resolvedPython } | ConvertTo-Json
[System.IO.File]::WriteAllText((Join-Path $targetPlugin "runtime.json"), $runtime, (New-Object System.Text.UTF8Encoding($false)))

Write-Host "NeuroForge OpenCode integration installed:"
Write-Host "  plugin: $targetPlugin"
Write-Host "  skill : $(Join-Path $targetSkill 'SKILL.md')"
Write-Host "  python: $resolvedPython"
Write-Host "Restart OpenCode (or reload plugins) to load the neuroforge tools."
