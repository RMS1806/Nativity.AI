# Run the Nativity.ai test suites.
#   .\run-tests.ps1          quick: backend logic + API tests, frontend tests, typecheck, lint (~30s)
#   .\run-tests.ps1 -Media   also the FFmpeg/pipeline tests on generated media (a few minutes)
#   .\run-tests.ps1 -Full    everything, including slow media tests and a production build
param([switch]$Media, [switch]$Full)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$failed = @()

function Invoke-Step($name, [scriptblock]$body) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    & $body
    if ($LASTEXITCODE -ne 0) { $script:failed += $name }
}

$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Backend venv missing. Create it with:" -ForegroundColor Yellow
    Write-Host "  cd backend; python -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt"
    exit 1
}

Push-Location (Join-Path $root "backend")
try {
    if ($Full) { Invoke-Step "Backend tests (all)" { & $python -m pytest -q } }
    elseif ($Media) { Invoke-Step "Backend tests (no slow)" { & $python -m pytest -q -m "not slow" } }
    else { Invoke-Step "Backend tests (quick)" { & $python -m pytest -q -m "not media" } }
} finally { Pop-Location }

Push-Location (Join-Path $root "frontend")
try {
    Invoke-Step "Frontend unit tests" { npm test --silent }
    Invoke-Step "Frontend typecheck" { npm run typecheck --silent }
    Invoke-Step "Frontend lint" { npx eslint src }
    if ($Full) {
        Invoke-Step "Frontend build" {
            if (-not $env:NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY) {
                # Any well-formed key lets the build run; real keys are only needed at runtime.
                $env:NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY = "pk_test_ZXhhbXBsZS5jbGVyay5hY2NvdW50cy5kZXYk"
            }
            npx next build
        }
    }
} finally { Pop-Location }

if ($failed.Count -gt 0) {
    Write-Host "`nFAILED: $($failed -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host "`nAll checks passed." -ForegroundColor Green
