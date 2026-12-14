# ADR 0003: Flights and hotels are the first booking flows

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
"Book anything" is too broad to build well at once. Phase 4 needs a focused scope.

## Decision
Build flights and hotels first: search, compare, fill in traveller details, then stop at
a spoken confirmation before anything is booked or paid (permission tier 2).

## Alternatives considered
Restaurants, movies and cabs: deferred to a later phase.

## Consequences
- Phase 4 starts with research into which flight and hotel providers offer usable APIs;
  browser automation (Playwright) covers the rest.
- Sites with CAPTCHAs or bot detection may stay semi-manual: Tommy prepares, you finish.
- Card details are never stored by Tommy.
