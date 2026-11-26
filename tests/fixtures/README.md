# Integration test fixtures

Put sanitized, deterministic HTML samples here when implementing the scraper.
Cover availability, sold out, missing elements, changed markup, and malformed
responses. Keep cookies, tokens, account information, and personal data out of
fixtures.

Tests should load files directly or serve them using a loopback-only local HTTP
server on an ephemeral port. Override target URLs and block external network
requests so tests cannot contact real booking sites. Use disposable temporary
storage and clean it up after each test. Browser tests must use fresh temporary
profiles, never a personal or production profile.

No integration tests exist yet. Adding this directory does not constitute a
passing test run.
