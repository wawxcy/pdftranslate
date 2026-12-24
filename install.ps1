# Windows PowerShell 5.1 and PowerShell 7. Run only after requesting installation.
[CmdletBinding()]
param([switch]$RuntimeOnly, [switch]$Verify)
$ErrorActionPreference = 'Stop'
if (-not [Environment]::Is64BitOperatingSystem -or $env:OS -ne 'Windows_NT') {
    throw 'PDFTranslate currently supports Windows x64.'
}
$runtime = Join-Path $env:USERPROFILE '.local\share\codex-pdf-translate'
$venvPython = Join-Path $runtime 'Scripts\python.exe'
$installer = Join-Path $PSScriptRoot 'install.py'

function Get-PdfTranslatePythonCandidates {
    $candidates = @()
    $launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($launcher) {
        try { $listed = & $launcher.Source -0p } catch { $listed = @() }
        foreach ($line in $listed) {
            if ($line -match '(?i)([A-Z]:\\.*\\python\.exe)\s*$') {
                $candidates += $Matches[1]
            }
        }
    }
    $candidates += (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe')
    $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe')
    foreach ($name in 'python3.12.exe','python.exe','python3.exe') {
        $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notmatch '\\WindowsApps\\') { $candidates += $cmd.Source }
    }
    $candidates | Select-Object -Unique
}

function Get-PdfTranslateUv {
    # Pin the official Windows wheel. Never run a downloaded script or change PATH.
    $dir = Join-Path $env:LOCALAPPDATA 'pdf-translate\bootstrap'
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    $zip = Join-Path $dir 'uv-0.9.5.zip'
    $url = 'https://files.pythonhosted.org/packages/af/14/0f07d0b2e561548b4e3006208480a5fce8cdaae5247d85efbfb56e8e596b/uv-0.9.5-py3-none-win_amd64.whl'
    $expected = '48a12390421f91af8a8993cf15c38297c0bb121936046286e287975b2fbf1789'
    if (!(Test-Path -LiteralPath $zip) -or (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash -ne $expected) {
        Write-Host 'Downloading uv for a private Python 3.12 installation...'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip
    }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash -ne $expected) {
        throw 'uv checksum mismatch. Installation stopped.'
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($zip)
    $tool = Join-Path $dir 'uv.exe'
    try {
        $entry = $archive.Entries | Where-Object { $_.FullName -eq 'uv-0.9.5.data/scripts/uv.exe' }
        if (!$entry) { throw 'Cannot find uv.exe in verified wheel.' }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $tool, $true)
    } finally { $archive.Dispose() }
    return $tool
}

$python = $null
if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
    $python = $venvPython
} elseif (!$Verify) {
    foreach ($candidate in (Get-PdfTranslatePythonCandidates)) {
        if (!(Test-Path -LiteralPath $candidate -PathType Leaf)) { continue }
        try {
            & $candidate -I -c 'import sys,venv,ensurepip; sys.exit(sys.version_info[:2]!=(3,12) or sys.maxsize<2**32)'
            if ($LASTEXITCODE -eq 0) { $python = $candidate; break }
        } catch { continue }
    }
}
if (!$python) {
    if ($Verify) { throw 'No PDFTranslate environment found. Run install.ps1 first.' }
    $tool = Get-PdfTranslateUv
    $previousDir = $env:UV_PYTHON_INSTALL_DIR
    try {
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $env:LOCALAPPDATA 'pdf-translate\python'
        & $tool python install 3.12 --no-bin --no-config
        if ($LASTEXITCODE -ne 0) { throw 'Python download failed. Check network access and retry.' }
        $python = & $tool python find 3.12 --managed-python --no-project --no-config
        if ($LASTEXITCODE -ne 0 -or !$python) { throw 'Could not locate the managed Python.' }
    } finally { $env:UV_PYTHON_INSTALL_DIR = $previousDir }
}
Write-Host "Python: $python"
$flags = @()
if ($RuntimeOnly) { $flags += '--runtime-only' }
if ($Verify) { $flags += '--verify' }
& $python -B -X utf8 $installer @flags
if ($LASTEXITCODE -ne 0) { throw "PDFTranslate setup failed (exit $LASTEXITCODE)." }
