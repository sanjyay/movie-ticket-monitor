# Ubuntu deployment scripts

Reserve this directory for Ubuntu-specific package installation and deployment
scripts. No executable deployment script exists yet: the application's packages,
entry point, browser needs, and service behavior have not been established.

Each future script must:

- Refuse to run unless `/etc/os-release` identifies a supported Ubuntu release.
- Require an explicit production opt-in; an Ubuntu check alone is insufficient.
- State required privileges and changes before performing them.
- Be safe to rerun and keep secrets out of arguments, output, and Git.
- Use the checkout's `.venv` for Python dependencies.
- Keep runtime state and environment files outside the checkout.
- Have a documented verification and rollback path.

Do not execute these scripts on the development laptop. A future session must
inspect their actual contents before running them on an authorized Ubuntu host.
