# Backend contract (base URL `http://192.168.100.3:5000`)

All bodies are JSON. Authenticated calls send `Authorization: Bearer <token>`.
Errors: any non-2xx with `{"message": "..."}`; the app shows that message.
A `401` while logged in sends the app back to the visitor view (expired token, or guest checked out).
**The backend must enforce roles from the token.** The role stored in SharedPreferences only picks which screens are shown.

Roles: `guest`, `manager`, `owner`. (`unpaid` exists only on the phone.)

## Auth
| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/api/auth/login` | `{username, password}` | `{token, role, name, room_name?}` |
| GET | `/api/auth/me` | | `{id, name, role, room_name?}`. Return `role: "unpaid"` or 401 for a checked-out guest |

## Public (no token), unpaid visitors
| Method | Path | Body / Query | Response |
|---|---|---|---|
| GET | `/api/public/ads` | | `[{id, title, description, image_url?}]` |
| GET | `/api/public/rooms` | | `[{id, name, type, capacity, price_per_night, status: "available"\|"occupied"\|"maintenance", description?}]` |
| POST | `/api/bookings` | `{room_id, guest_name, phone, nights, check_in: "YYYY-MM-DD"}` | `{booking_id, amount, qris_payload, expires_at}` |
| GET | `/api/bookings/{id}/status` | | `{status: "pending"\|"paid"\|"expired"\|"failed", account?}` where on `paid`: `account = {username, password, token, name, room_name}` |
| GET | `/api/public/check_available/{room_id}` | `check_in=YYYY-MM-DD&check_out=YYYY-MM-DD` | `{available: true\|false}` |

`qris_payload` is the dynamic QRIS string (EMV text) that the app renders as a QR code. Money must settle to the family's account, never to a person.

`check_available` checks the requested range against the room's booked ranges. `check_in` is inclusive and `check_out` is exclusive, so with an existing booking from 25 to 27, a request from now to the 25th is still the stay that is happening right now: check_in <= now < check_out_deadlineavailable.

## Shared (token: guest, manager, owner)
| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/api/announcements` | | `[{id, title, body, created_at}]` |
| POST | `/api/announcements` | `{title, body}` (manager) | any 2xx |
| DELETE | `/api/announcements/{id}` | (manager) | any 2xx |
| GET | `/api/payments/{id}/status` | | `{status: "pending"\|"paid"\|"expired"\|"failed"}` |

## Guest
| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/api/guest/dashboard` | | `{guest_name, room_name, check_in, check_out_deadline, total_spent, paid_total, unpaid_total, breakdown: [{category, amount}]}` |
| GET | `/api/guest/bills` | | `[{id, description, category, amount, status: "paid"\|"unpaid", created_at}]` |
| GET | `/api/guest/menu` | | `[{id, name, category, price}]` (water, food, ...) |
| POST | `/api/guest/orders` | `{item_id, quantity}` | any 2xx (creates an unpaid bill) |
| POST | `/api/guest/bills/{id}/pay` | | `{payment_id, amount, qris_payload, expires_at}` |
| GET | `/api/guest/complaints` | | `[{id, title, description, status, response?, created_at}]` |
| POST | `/api/guest/complaints` | `{title, description}` | any 2xx |

## Manager (owner may call the two GET list endpoints read-only)
| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/api/manager/dashboard` | | `{rooms_total, rooms_occupied, rooms_available, open_complaints, payments_today, checkouts_today: [{room_name, guest_name, check_out_deadline}]}` |
| GET | `/api/manager/rooms` | | `[{id, name, type, price_per_night, status, guest_name?, phone?, check_in?, check_out_deadline?, unpaid_total?}]` |
| POST | `/api/manager/rooms/{id}/check-in` | `{guest_name, phone, nights}` | `{booking_id, amount, qris_payload, expires_at}`. Room is only occupied once paid; poll `/api/bookings/{id}/status` |
| POST | `/api/manager/rooms/{id}/check-out` | | any 2xx (backend may refuse with 409 and a `message` if bills are unpaid) |
| GET | `/api/manager/complaints` | | `[{id, room_name, title, description, status: "open"\|"in_progress"\|"resolved", response?, created_at}]` |
| PUT | `/api/manager/complaints/{id}` | `{status, response}` | any 2xx |

`/api/manager/rooms` only returns the guest who is staying right now (`check_in <= now < check_out_deadline`, stay status `active`). `status` is computed from that: `occupied` if such a stay exists, otherwise `available` (`maintenance` is kept as stored). Future bookings are not shown here, so the guest fields are only present when `status` is `occupied`.

`/api/manager/dashboard` uses the same "staying now" rule as `/api/manager/rooms`: `rooms_occupied` counts rooms with an active stay where `check_in <= now < check_out_deadline`, and `rooms_available = rooms_total - rooms_occupied - maintenance`.

`timeline` in `/api/manager/dashboard`: `{start: "YYYY-MM-DD", days: 7, rooms: [{room_id, room_name, stays: [{guest_name, check_in, check_out_deadline}]}]}`. It lists active stays overlapping the next 7 days. A day counts as occupied when `check_in <= day < check_out`, so the check-out day is free (same rule as `check_available`).


## Owner
| Method | Path | Query | Response |
|---|---|---|---|
| GET | `/api/owner/analytics` | `range=7d\|30d\|90d` | `{total_revenue, occupancy_rate (0-100), bookings_count, pending_amount, revenue_by_day: [{date, amount}], by_category: [{category, amount}], timeline}` |
| GET | `/api/owner/transactions` | `limit=100` | `[{id, category, room_name, amount, status, paid_at, qris_ref, settlement_account}]` |
| GET | `/api/owner/activity` | | `[{id, actor, action, room_name?, at}]`: manager audit log |

`occupancy_rate` in `/api/owner/analytics` = occupied room-nights / (rooms × days in the range) × 100. `timeline` has the same shape as the manager dashboard's, but covers the past `range` days ending today: `{start, days, rooms: [{room_id, room_name, stays: [...]}]}`.

Dates are ISO-8601 strings. Amounts are numbers in IDR.
