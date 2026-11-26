# Ubuntu deployment handoff

## Current status

Only repository policies and documentation exist. There is no application,
dependency manifest, deployment script, systemd unit, or test suite. Nothing has
been deployed. Neither development validation nor Ubuntu compatibility validation
has passed. Do not install a service from this repository yet.

## Development validation on Arch / Omarchy

1. Implement the application with configurable URLs and paths. Keep Ubuntu package
   commands in `scripts/deploy/`; do not detect a distribution to run package
   installation from Python.
2. Choose and document a Python version supported by both environments. Declare
   direct dependencies and commit a reproducible dependency specification.
3. Create `.venv` in the checkout. Install dependencies only there.
4. Implement deterministic integration tests against sanitized local HTML fixtures,
   including unavailable tickets, parsing failures, and changed markup. Isolate
   network access, browser profiles, and all writes from real accounts and state.
5. Run the suite and record the exact commit, Python version, commands, and results.
6. Inspect `git status --short`, `git diff --cached`, and `git ls-files` for private
   data before publishing. Never commit `.venv`, real environment files, credentials,
   browser profiles, or databases. If a secret is published, rotate it and address
   repository history; adding an ignore rule is insufficient.
7. Push the reviewed commit to the chosen GitHub repository. No remote or push has
   been performed during initial preparation.

Passing these checks proves local behavior only. It does not prove Ubuntu package,
browser, service, networking, permissions, or startup compatibility.

## Production authorization gate

A second Codex session on the Ubuntu server must first inspect this document,
the repository instructions, and the exact deployment commit. Obtain explicit
permission to modify that server before installing packages, creating users or
services, running the application, or changing persistent state. This document
itself grants no permission to deploy.

## Ubuntu validation and deployment sequence

After authorization:

1. Record Ubuntu release, architecture, available disk space, Python version,
   existing service state, and intended paths. Select and document the supported
   Ubuntu release rather than assuming every release works.
2. Review all scripts and dependency declarations at the selected commit. Confirm
   the application's entry point, required environment names, browser requirements,
   polling interval, and notification behavior. Stop if these are undefined.
3. Choose a dedicated unprivileged service account, a code checkout path, an
   external configuration directory, and an external state directory. Suggested
   layout: `/opt/movie-ticket-monitor` for code,
   `/etc/movie-ticket-monitor/monitor.env` for configuration, and
   `/var/lib/movie-ticket-monitor/` for databases and browser profiles. These paths
   are proposals; they have not been created. Restrict configuration and browser
   state to the service account and administrators.
4. Back up existing configuration and state securely before replacing anything.
   Record the previous commit and any schema version. Never copy production
   secrets or profiles into the repository or development fixtures.
5. Install required Ubuntu system packages only using reviewed scripts in
   `scripts/deploy/`. Create the checkout's `.venv` using the selected interpreter
   and install the committed dependencies. For browser automation, validate the
   browser version and Ubuntu shared-library dependencies explicitly.
6. Run the fixture-based suite on Ubuntu using disposable state and no production
   credentials. Record exact commands and results independently of Arch results.
7. Validate the real configuration and filesystem permissions as the intended
   service user. If a live smoke test sends notifications or accesses ticket sites,
   ensure those effects are covered by the authorization. Never log secrets.
8. Add a reviewed systemd unit only after a working foreground invocation exists.
   Use the explicit `.venv` interpreter, working directory, external environment
   file, external state paths, and unprivileged user. Document restart behavior,
   logging, and network dependencies. Verify the unit before enabling it.
9. Check start, stop, restart, failure recovery, notification handling, and reboot
   startup. Confirm state persists and logs contain no credentials. Record the
   deployed commit and the actual unit name and paths in this guide.

## Troubleshooting and rollback

Diagnose in layers: interpreter and dependencies, fixture tests, configuration,
permissions, browser startup, network access, then service startup. Compare the
foreground command with the service's interpreter, user, working directory, and
environment. Inspect service status and journal logs using the actual unit name;
redact tokens and account details before sharing them.

If deployment fails, stop the new service, restore the prior code commit and its
matching dependency environment, and restore the prior configuration. Restore
state from backup if a schema migration prevents the previous code from reading
it. Validate the prior foreground command before restarting the previous service.
For a first deployment, leave the failed service disabled. Do not delete state or
backups as a troubleshooting shortcut.

## Evidence to leave for the next session

Record the tested/deployed commit, Ubuntu and Python versions, dependency/browser
versions, exact installation and test commands, test results, chosen paths and unit
name, health checks, known failures, and rollback backup locations. Include no
secret values. A future session must replace the missing application-specific
commands and record actual results before calling the deployment complete.
