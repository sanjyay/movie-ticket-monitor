# Provider adapter development

BookMyShow remains disabled for background monitoring. District has an
on-demand guest lookup and a scheduled adapter that requires approved access.
Before adding a provider, verify the access route and how it reports whether
booking is open for a specific screening.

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

## Provider access findings

- BookMyShow publishes Chennai pages for [Avengers: Doomsday](https://in.bookmyshow.com/movies/chennai/avengers-doomsday/ET00439706)
  and [Dune: Part Three showtimes](https://in.bookmyshow.com/movies/chennai/dune-part-three-chennai/buytickets/et00491771).
  Use those links to check dates and showtimes by hand. A movie-level booking
  button does not confirm that a specific screening is open.
- A one-time request to the movie-shows sitemap listed in [BookMyShow’s robots file](https://in.bookmyshow.com/robots.txt)
  returned HTTP 403. The [third-party integration help page](https://support.bookmyshow.com/support/solutions/4000007978)
  gave no public showtime API. [BookMyShow’s terms](https://in.bookmyshow.com/terms-and-conditions)
  discuss written permission for scraping. Keep scheduled checks disabled
  until a supported route and its access terms are known.
- [District’s developer site](https://studio.district.in/mcp/) documents
  showtimes, prices, and remaining seats in its personal-use connector.
  It lists supported clients and provides a contact for new integrations.
  It does not document unattended polling by a standalone service or a
  permitted polling rate. The [District terms](https://www.district.in/policies/terms-of-service/)
  also restrict scraping. Use the developer contact for a supported route.

Suggested inquiry for District’s published developer address:

> I run a private movie reminder for personal use in Chennai. Is there a
> supported read-only API or connector grant that permits scheduled checks from
> a standalone service? I only need showtimes, ticket prices, and reported
> availability for one film on one date. The service does not hold seats or
> book tickets. If the public guest connector is appropriate, can you confirm
> which client ID and minimum interval we may use for scheduled requests,
> including token and session setup? If a different feed is supported,
> please share its documentation.

The inquiry is a draft. No provider has been contacted.

## District on-demand lookup

`district_lookup.py` uses the official connector's guest OAuth and MCP
interface. It looks up the exact city and movie and returns one showtimes
response. If name search misses an exact title, it checks District's movie
feed once for that title. An explicit `--movie-id` skips name resolution.
This command uses only location lookup, movie discovery, and showtimes. A
guest access token is held in memory and revoked on exit.
A rejected or rate-limited lookup stops without retrying.

Run from the repository with `.venv/bin/python district_lookup.py --movie
'Exact title'`. On the Ubuntu server, the already installed interpreter
can run the new script from the updated checkout:

```sh
cd /home/phantom/Projects/movie-ticket-monitor
/opt/movie-ticket-monitor/current/.venv/bin/python district_lookup.py --movie 'Exact title'
```

District's connector documents on-demand personal use. This command is
separate from the daemon, scheduler, and notification path. It does not
select seats or request holds, payment, or OTPs.

Filter a one-time lookup with `--format IMAX --after 19:00 --min-seats 2`.
The time is inclusive in IST. Seat counts describe total availability,
and District's showtime response does not establish whether seats are together.

## District scheduled configuration

Use this only if District confirms the standalone service can use the guest
connector for scheduled lookups. If District supplies a different interface,
confirm its request and response format before using it.

- Set `TARGET_ADAPTER=district` and
  `TARGET_URL=https://mcp-server.district.in/v2/mcp`.
- Set `DISTRICT_APPROVED_CLIENT_ID` to the client ID District has approved and
  `DISTRICT_APPROVED_MIN_INTERVAL_SECONDS` to the approved interval between
  lookup cycles. The monitor never registers a new client for a scheduled
  check. A cycle obtains a guest token, initializes MCP, reads a single
  movie/date, checks the seat maps for up to four matching listings, and
  revokes the token. The check rotates through matching listings if there
  are more than four. It also resolves the city on the first cycle. It
  honors the larger of the configured limits and a server
  `Retry-After` deadline, including after a restart.
- Set `DISTRICT_MOVIE_ID`, one India date in `SHOW_DATE_FILTERS` as
  `YYYY-MM-DD`, and optionally `DISTRICT_CITY` (defaults to Chennai). Use
  `FORMAT_FILTERS=IMAX 2D,IMAX 3D` to accept either format and
  `TIME_WINDOW_START=19:00` to check evening shows. `SEAT_COUNT` is the
  minimum total reported seats, with no adjacency claim. A price cap uses
  the upper end of the reported price range.
- Leave checkout off and configure the private HTTPS ntfy topic and access
  token. Run `--check-config`. Run `--once` for a read-only check before
  starting the service. That check also respects the polling interval.

District can report seats for a screening whose booking window is closed.
The monitor confirms the exact screening through District's read-only seat
map and uses its seat count and ticket limit for the alert. A closed window,
a mismatch, or a missing confirmation cannot produce a ticket alert. A
confirmed closure or drop below your seat count ends eligibility. If the
show opens later and meets your filters, it may alert subject to the cooldown.
The seat-map check does not select, hold, or reserve seats. Its count does
not establish that seats are together. Health alerts use a separate path.

### Links in District alerts

Copy the public District movie listing for the correct city to
`DISTRICT_MOVIE_PAGE_URL`. The movie ID at the end of its path must match
`DISTRICT_MOVIE_ID`. The monitor applies the confirmed show date via District's
public `fromdate` parameter and saves the URL with that notification so a later
configuration change cannot redirect an already queued alert.

District's observed showtime result did not include a public link to the
individual screening. The tap opens the movie listings, and the message gives
the exact cinema, date, time in IST, format, and reported seat count. Select
the show and seats in District. No seat is held by the alert.

For a one-time phone check, run `main.py --test-alert --district-link URL` with
the ntfy credentials configured. This sends a labeled test only. It never
polls District. Only public HTTPS District movie page URLs are accepted.

For a second film in the same city, set all five `DISTRICT_EXTRA_*` fields in
`.env.example`. Get its language ID from District's observed language list.
The two films take turns under the same polling limit, including after a
restart. The second film accepts any show format or time, uses the common
minimum seat count and price cap, and requires the requested language on
each individual screening. Once a film's date passes it is dropped from the
rotation.
