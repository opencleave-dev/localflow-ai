## Summary

<!-- Describe what this PR changes and why. -->

## Related Issue

Closes #

## Verification Checklist

- [ ] **Truthfulness & Provenance**: Hardware facts, estimates, synthetic profiles, and simulated runs remain clearly separated (`FactSource`, `is_simulated`, `run_mode`).
- [ ] **Offline-First & Privacy**: Outbound requests stay gated behind `offline_mode=False`, loopback clients use `trust_env=False`, and no private prompt contents are persisted in SQLite.
- [ ] **Security**: Default loopback bind (`127.0.0.1`) and LAN bearer-token enforcement remain intact.
- [ ] **Checks Run**:
  - `uv run ruff check src tests`
  - `uv run ruff format --check src tests`
  - `uv run mypy src`
  - `uv run pytest -v`
  - `cd frontend && npm run lint && npm test && npm run build`
