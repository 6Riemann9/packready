# Run from the checkout with Python, Tk and PyInstaller installed.
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $project
try {
    python -m PyInstaller --noconfirm --onefile --console --name PackReady --paths . --collect-data packready --distpath dist --specpath build --workpath build/pyinstaller tools/desktop.py
    if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
    $sample = & .\dist\PackReady.exe scan --sample --json -
    if ($LASTEXITCODE -ne 0) { throw 'Packaged scanner failed.' }
    $report = $sample | ConvertFrom-Json
    if ($report.summary.blockers -ne 4 -or $report.summary.review -ne 1) {
        throw 'Packaged sample does not match the expected report.'
    }
    Get-FileHash -Algorithm SHA256 -LiteralPath .\dist\PackReady.exe
} finally {
    Pop-Location
}
