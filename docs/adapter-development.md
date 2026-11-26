# Provider adapter development

BookMyShow and District are disabled. The approved plan identified catalogue
routes, but supplied no confirmed permission for unattended access, verified
show-level markup, or checkout evidence. Replicate the reference adapter
contract for each provider only after this evidence is available.

1. Record the permitted discovery and listing route, authenticated restrictions,
   request cadence and scope. Review provider terms and the route policy.
2. Collect sanitized evidence for dynamically rendered, available, sold-out,
   pre-sale, empty, login, verification, rate-limited, and restricted pages.
   Preserve stable show and venue IDs without saving session parameters. Use a
   complete-listing flag only when the entire configured scope is confirmed.
3. Map outcomes to typed failures and verify the provider's polling minimum.
   Record explicit prices and currencies. Keep navigation details in memory.
4. Test with loopback fixtures before any permitted read-only smoke test. Record
   each provider's results and enable it separately.
5. Add seat-map support only after verifying that opening the map is read-only.
   Record full auditorium geometry, explicit adjacency and pricing certainty.
   Leave checkout disabled until explicitly authorized and independently validated.

The simulator recognizes `data-state`, `data-show`, and `data-seat` markers
defined in the local fixtures. They are project-owned test selectors. Use
`/seat_map.html?held`, `?stale`, `?price` and `?ambiguous` in tests for the
different simulated flows. Add evidence without tokens, full checkout links,
browser storage, or payment information. [Fixture policy](../tests/fixtures/README.md).
