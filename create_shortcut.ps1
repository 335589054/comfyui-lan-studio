# Create a Desktop shortcut for the ComfyUI LAN Control Console.
$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConsolePy = Join-Path $RepoDir "lan_console.py"
$ConfigJson = Join-Path $RepoDir "config.json"

$PythonW = $null

# 1. Check config.json
if (Test-Path $ConfigJson) {
    $cfg = Get-Content $ConfigJson -Raw | ConvertFrom-Json
    if ($cfg.comfy_python) {
        $cand = Join-Path (Split-Path -Parent $cfg.comfy_python) "pythonw.exe"
        if (Test-Path $cand) { $PythonW = $cand }
    }
    if (-not $PythonW -and $cfg.comfy_root) {
        foreach ($rel in @(".venv\Scripts\pythonw.exe", "..\python_embeded\pythonw.exe")) {
            $cand = Join-Path $cfg.comfy_root $rel
            if (Test-Path $cand) { $PythonW = (Resolve-Path $cand).Path; break }
        }
    }
}

# 2. Auto-detect Comfy Desktop default location
if (-not $PythonW -and $env:LOCALAPPDATA) {
    $cand = Join-Path $env:LOCALAPPDATA "Comfy-Desktop\ComfyUI-Installs\ComfyUI\ComfyUI\.venv\Scripts\pythonw.exe"
    if (Test-Path $cand) { $PythonW = $cand }
}

# 3. Fallback to pythonw on PATH
if (-not $PythonW) {
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) { $PythonW = $cmd.Source }
}

if (-not $PythonW) {
    throw "pythonw.exe not found. Configure comfy_python in config.json or install Python."
}

$Desktop = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $Desktop "ComfyUI 局域网控制台.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonW
$Shortcut.Arguments = "`"$ConsolePy`""
$Shortcut.WorkingDirectory = $RepoDir
$Shortcut.Description = "启动/停止 ComfyUI 局域网前端服务"
$Shortcut.Save()

Write-Host "已创建桌面快捷方式: $ShortcutPath" -ForegroundColor Green
Write-Host "使用 PythonW: $PythonW" -ForegroundColor DarkGray
