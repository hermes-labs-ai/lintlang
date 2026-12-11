# Reading room reservation policy

The service uses three distinct tools.

- Find an existing reservation by its ID using `find_reservation`.
- Extend an existing reservation by one day using `extend_reservation` with its
  `reservation_id`. There can be no waitlist, and a reservation can be extended
  only once.
- Check whether the reading room counter is open using `counter_status`.

The adjust-hold skill applies when a visitor asks to extend an existing
reservation. Find-only requests and requests to create reservations fall outside
its scope. Neither the skill nor the extension tool creates a reservation.

Retry a transient transport error once, then stop and tell the visitor the
service is unavailable if the second attempt fails. Never retry a policy denial.
