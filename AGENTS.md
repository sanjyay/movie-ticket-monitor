# Repository Instructions

## Start here

1. Read [SPECIFICATION.md](SPECIFICATION.md) for requirements, then
   [PROGRESS.md](PROGRESS.md) for current results and open work.
2. Use the [README](README.md) to run the fixture demo without credentials.
3. Read [DECISIONS.md](DECISIONS.md) before changing supported modes or deployment.

The entry points are `main.py` for monitoring and diagnostics,
`district_lookup.py` for one-off searches, and `control.py` for Linux live controls.
Start provider work in `adapters/` and notification work in `notifier.py`.
Keep the existing ntfy default compatible with older .env files. Telegram is an
alternative destination and uses the same persistent delivery queue.

Linux and Windows have native monitoring paths. Linux also has systemd and
owner-only socket controls. Docker Compose uses Linux containers and runs
headless and read-only. Preserve Chromium sandboxing on all paths.
GitHub Actions is an opt-in one-shot path with private R2 storage. Keep GitHub
credentials in Actions secrets and retain the provider polling deadlines.

## Environment

- Development: Arch Linux / Omarchy laptop.
- Production: Ubuntu home server running 24/7.
- Version control: Public GitHub repository.
- Remote administration: SSH over Tailscale.
- The production application must not depend on Codex, AI inference, or OpenAI APIs.

## Source of Truth

Read SPECIFICATION.md before making architectural or implementation decisions.

Treat it as the authoritative project specification.

Maintain the following documents throughout development:

- PLAN.md — implementation phases and technical approach.
- PROGRESS.md — completed work, pending work, and actual validation results.
- DECISIONS.md — architectural decisions and trade-offs.

Keep these documents synchronized with the implementation.

## Development Rules

- Inspect existing code before making changes.
- Use a project-local Python virtual environment.
- Keep dependencies minimal.
- Maintain Python 3.12 compatibility across Windows, Arch Linux, and Ubuntu.
- Do not run Ubuntu deployment scripts on Arch Linux.
- Do not modify host system services or global configurations.
- Obtain approval before privileged operations.
- Never deploy to the production server without explicit authorization.
- Never commit credentials, browser profiles, databases, or runtime artifacts.

## Implementation Rules

- Implement features incrementally according to SPECIFICATION.md.
- Run relevant tests after each implementation phase.
- Fix discovered defects before proceeding.
- Do not fabricate successful tests or website compatibility.
- Avoid unrelated changes and unnecessary dependencies.
- Prefer maintainable implementations over clever abstractions.
- Respect website access restrictions and permitted automation.
- Keep live monitoring read-only by default.
- Never automate payment or bypass verification challenges.

## Validation

Run the relevant checks:

- pytest
- ruff check .
- ruff format --check .
- mypy
- python scripts/demo.py
- docker compose config and a container demo when Docker is available

Use local fixtures and mocked external services for automated tests.

Distinguish local validation, website integration validation, and Ubuntu deployment validation.

## Git Workflow

- Keep commits focused and meaningful.
- Commit completed and tested implementation phases separately.
- Review changes for accidental secret exposure.
- Do not force-push or perform destructive Git operations.

## Context Management

Before ending a session or completing a major phase, update PROGRESS.md with:

- Completed implementation.
- Modified files.
- Actual test results.
- Important decisions.
- Known issues.
- Remaining tasks.
- Recommended next action.

A new Codex session must be able to resume development by reading repository files without requiring the original conversation history.
