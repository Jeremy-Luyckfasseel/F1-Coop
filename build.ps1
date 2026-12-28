$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $package = 'python-3.15.2-embed-amd64.zip'
    $expected = 'd012f3aa29cf07436dae8aea1fec0fd195c2612a0b059b1f915ae0afb9ad1f62'
    $file = Join-Path 'dist' $package
    New-Item -ItemType Directory -Force -Path 'dist' | Out-Null
    if (-not (Test-Path -LiteralPath $file)) {
        Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.15.2/$package" -OutFile $file
    }
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $expected) {
        throw 'Python SHA-256 mismatch. No package generated.'
    }
    if (Test-Path -LiteralPath '.\runtime\python.exe') {
        & .\runtime\python.exe -m companion.release
    } else {
        python -m companion.release
    }
    if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
} finally {
    Pop-Location
}
