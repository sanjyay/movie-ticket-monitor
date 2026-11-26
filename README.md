# Movie ticket monitor

Repository preparation is in place; the application has not been implemented yet.
No application entry point, dependency list, or service is currently available.

## Development

Development runs on Arch Linux / Omarchy. Production will run on a separate
Ubuntu server. Keep Python code portable: use `pathlib`, configurable paths,
and standard Python interfaces rather than distribution-specific shell commands.
Keep Ubuntu package installation commands exclusively in `scripts/deploy/`.

Use a project-local environment, without `sudo` or global package installation:

```sh
python3 -m venv .venv
.venv/bin/python --version
```

Add dependency installation and application/test commands here when those exist.
Do not change the laptop's system services or global configuration. Never run
Ubuntu deployment scripts on the laptop. Production access and changes require
explicit authorization.

Automated integration tests must use sanitized local HTML under `tests/fixtures/`;
they must not depend on live ticket websites, production data, or authenticated
browser profiles. See [the fixture policy](tests/fixtures/README.md).

## Deployment

See [the Ubuntu deployment handoff](docs/DEPLOYMENT.md). Local validation and
Ubuntu validation are separate gates. This repository is **not deployment-ready**
until the application and the required checks described there exist and pass.

## GitHub and private files

Keep credentials, browser profiles, databases, logs, and environment files out of
Git. `.env.example` contains placeholders only. `.gitignore` is a safeguard, not
a secret scanner: inspect staged changes before every commit. Git ignores do not
remove files that were already tracked.

No GitHub remote is configured by this preparation. Once a destination is chosen,
review the files, create a commit, and push to that repository. Do not place tokens
in remote URLs. Deploy a recorded commit, rather than an unspecified branch tip.
