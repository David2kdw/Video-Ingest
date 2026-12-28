$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
if ([System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {throw 'Windows x64 required.'}
$env:PYTHONUTF8='1'
if (!(Get-Command uv.exe -ErrorAction SilentlyContinue)) {
    if (!(Get-Command winget.exe -ErrorAction SilentlyContinue)) {throw 'Install uv (https://docs.astral.sh/uv/) and retry.'}
    & winget.exe install --id astral-sh.uv --source winget --exact --scope user --accept-source-agreements --accept-package-agreements
    $env:Path += ';' + [Environment]::GetEnvironmentVariable('Path','User')
}
if (!(Get-Command uv.exe -ErrorAction SilentlyContinue)) {throw 'uv unavailable. Reopen the terminal and retry.'}
function Invoke-CheckedProgram {
    param([string]$Program,[string[]]$Parameters)
    & $Program @Parameters
    if ($LASTEXITCODE -ne 0) {throw "Failed: $Program ($LASTEXITCODE)"}
}
Invoke-CheckedProgram 'uv.exe' @('sync','--python','3.12','--frozen','--extra','asr','--extra','windows')
$python = Join-Path $PWD '.venv\Scripts\python.exe'
Invoke-CheckedProgram $python @('scripts/windows_deps.py')
Invoke-CheckedProgram $python @('scripts/windows_deps.py','--model')
Invoke-CheckedProgram $python @('scripts/configure_plugin.py')
Invoke-CheckedProgram $python @('-c','import tkinter, win32crypt, faster_whisper, av, mcp, win32job')
Invoke-CheckedProgram '.\.tools\ffmpeg.exe' @('-version')
Invoke-CheckedProgram '.\.tools\ffprobe.exe' @('-version')
Invoke-CheckedProgram '.\.tools\tunnel-client.exe' @('--version')
New-Item -ItemType Directory -Force -Path inbox,.tmp | Out-Null
Write-Host 'Installed. Use Set-Key.cmd or configure in Start.cmd.'
