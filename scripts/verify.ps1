<#
.SYNOPSIS
Run LocalFlow AI full verification suite (lint, types, tests, production build).
#>
$ErrorActionPreference = "Stop"

function Assert-LastExitCode {
    param([string]$StepName)
    if ($LASTEXITCODE -ne 0) {
        Write-Error "$StepName failed with exit code $LASTEXITCODE"
        exit $LASTEXITCODE
    }
}

Write-Host "==> Backend: ruff lint & format check" -ForegroundColor Cyan
uv run ruff check src tests; Assert-LastExitCode "ruff check"
uv run ruff format --check src tests; Assert-LastExitCode "ruff format"

Write-Host "==> Backend: mypy strict check" -ForegroundColor Cyan
uv run mypy src; Assert-LastExitCode "mypy"

Write-Host "==> Backend: pytest suite" -ForegroundColor Cyan
uv run pytest -v; Assert-LastExitCode "pytest"

Write-Host "==> Frontend: typecheck, Vitest & Vite build" -ForegroundColor Cyan
Push-Location frontend
try {
    npm run lint; Assert-LastExitCode "npm lint"
    npm test; Assert-LastExitCode "npm test"
    npm run build; Assert-LastExitCode "npm build"
}
finally {
    Pop-Location
}

Write-Host "All verification gates passed." -ForegroundColor Green
