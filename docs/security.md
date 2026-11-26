# Security boundaries

Run the service unprivileged. Root installs reviewed code and units and
maintains the configuration. The application runs Chromium with sandboxing
enabled. It writes runtime data to private directories and holds an advisory
lock for the entire persistent browser session. The reference browser limits
HTTP requests to its configured literal loopback origin and blocks redirects
and WebSockets. Its HTML fixtures contain only synthetic data.

Use a dedicated SSH identity with limited tailnet access. Bind VNC to
loopback, authenticate VNC and the SSH tunnel, and leave browser debugging
ports closed. The control server checks Unix peer credentials in addition to
filesystem ownership. Administrators should run commands as the service owner.

Secrets belong in private configuration and protected profiles outside the
checkout. The SQLite database stores minimal show and notification state.
Checkout navigation, tokens, cookies, and payment information are excluded
from persisted data and notification payloads. System alerts use fixed text
and HTTP status codes. Keep automatic screenshots and tracing disabled.
Use authenticated ntfy publish and subscribe permissions and a separate token
for each role. HTTP requests verify certificates and reject redirects.

The checkout simulator requires opt-in and tests at most one unresolved
attempt at a time. Only explicit provider evidence can assert a confirmed
hold. Payment, challenge solving, rate-limit bypass, and automatic interaction
after access restrictions are outside the supported workflows.

Review staged files with `git diff --cached` and `git ls-files`. Ignore rules
protect common names, but cannot guarantee that arbitrary secrets stay out of
Git. If a secret was committed, revoke it or rotate it and address Git history.
