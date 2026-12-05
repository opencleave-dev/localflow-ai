<#
.SYNOPSIS
Run LocalFlow AI full verification suite (lint, types, tests, production build).
#>
$ErrorActionPreference = "Stop"

Write-Host "==> Backend: ruff lint & format check" -ForegroundColor Cyan
uv run ruff check src tests
uv run ruff format --check src tests

Write-Host "==> Backend: mypy strict check" -ForegroundColor Cyan
uv run mypy src

Write-Host "==> Backend: pytest suite" -ForegroundColor Cyan
uv run pytest -v

Write-Host "==> Frontend: typecheck, Vitest & Vite build" -ForegroundColor Cyan
Push-Location frontend
try {
    npm run lint
    npm test
    npm run build
}
finally {
    Pop-Location
}

Write-Host "All verification gates passed." -ForegroundColor Green
