# Kiosk login and logout

Date: 2026-12-02
Status: approved

## Purpose

Change the locked attendance station so a student sees Login when they enter and Logout when they leave, addressed by the name already stored for that visit. The station keeps the current full-screen layout: header, status area, large ID well, keypad, Submit, and the Staff control.

This slice changes the kiosk copy, the kiosk clock, the header seal, and the scan response. It does not change visit rules, staff-desk words, or the database.

It replaces these sentences in `docs/superpowers/specs/2026-11-28-attendance-kiosk-design.md`:

- The scan body is only `{ "result": "checked_in" | "checked_out" | "unable" }`.
- The station instruction is “Enter your ID number to check in or check out.”
- Success is “Checked in” or “Checked out.”
- A business refusal is “Unable to process this ID. Please contact library staff.” A 429, a 503, or a network failure is “Unable to record attendance. Try again.”
- The station does not show the student’s name.
- The submit control stays disabled until the response.
- The station clock uses `Asia/Manila` and omits seconds.

Every other rule in that spec still applies, including the card-number privacy rule and the staff-page `Asia/Manila` timestamps.

## Scan response

`POST /api/v1/attendance/scans` still accepts `cardnumber` and `idempotency_key`. `submit_scan` still returns `checked_in`, `checked_out`, `unable`, or `library_closed`, and it still writes the same rows as today.

After `submit_scan` returns, the route loads the receipt for that idempotency key. When the result is `checked_in` or `checked_out` and the receipt has a `visit_id`, `patron_label` is the non-empty `patron_label` on that visit. The route does not call Koha again.

That one read covers a new login, a logout, a debounce copy, and a replay of the same idempotency key. A debounce copy already stores the prior receipt’s `visit_id`. Logout therefore uses the label written when the visit opened.

`patron_label` is omitted when the result is `unable` or `library_closed`, and when a successful visit has a null or blank label. `ScanOut` adds an optional string field and the scan route excludes nulls, so the JSON is:

```json
{ "result": "checked_in", "patron_label": "Ada Cruz" }
```

```json
{ "result": "checked_out", "patron_label": "Ada Cruz" }
```

```json
{ "result": "unable" }
```

```json
{ "result": "library_closed" }
```

The label formula is unchanged. A non-empty Koha `preferred_name` is the whole label. Otherwise the label is the first name and surname, skipping a blank part. When both are blank, the column stays null.

The body still omits the card number and the Koha patron id. Staff routes, event types (`check_in`, `check_out`), and the staff desk continue to say check-in and check-out.

## What the student sees

The ready status, large enough to read from a distance, is:

“Tap your university ID. Hold your card flat on the reader below the screen. Your entry or exit is recorded automatically.”

The page does not draw a reader. The ID well and keypad stay. The field’s accessible name and visible heading stay “ID number.” The well shows the characters that were typed or scanned. It keeps the current well: a tall field and large mono type. It does not mask them. The entry column does not add a second instruction under that heading.

The field is focused when an active station is shown, and it is focused again after every completed request. Enter in the field submits. The Submit button submits. An empty value does not submit. Letters remain valid input, so a value such as `S-100` can be typed as well as scanned.

The sent value is cleared as soon as the request is sent. The field stays enabled while that request is in flight, and further characters accumulate there. Enter or Submit during that request does not start a second request.

A login with a label shows “Welcome, {label}!” and “You have successfully logged in to the library.” A logout with a label shows “Thank you, {label}!” and “Your library logout has been recorded successfully.” A success with no label uses “Welcome!” or “Thank you!” and the same second sentence. The status text is that first line. The second sentence sits under it. Login keeps the existing In stamp. Logout keeps the existing Out stamp. The stamp is decorative.

These scans show one sentence and no name:

“We couldn't record this scan. Please see the library staff at the help desk. They will sort it out with you.”

The sentence covers an `unable` result, HTTP 429, HTTP 503, and a request that throws with no body. The server status and the writes stay as they are:

- Unknown, ambiguous, malformed, inactive, and cross-department scans return HTTP 200 `unable` and write the same receipt as today.
- A Koha outage returns HTTP 503 and writes nothing.
- The 120-receipts-in-60-seconds limit returns HTTP 429 and writes nothing.
- A thrown request writes nothing and keeps the current idempotency key.

When a message is shown, it stays 4 seconds, then the ready instruction returns. The field is empty and focused when that message appears, and it stays focused while the message is up. Characters typed during those 4 seconds accumulate, and submitting them replaces the message.

While a request is in flight, the status reads “Checking your ID.” Two endings follow:

- A response body (200, 429, or 503) finishes that idempotency key. If the field already holds a new value, that value is sent immediately with a new key, and the finished scan’s message is not left on screen. If the field is empty, the message for that body stays 4 seconds.
- A throw keeps the key and shows the help-desk sentence. A value sitting in the field is not sent by itself. The next Enter or Submit sends the current field value with the held key. That preserves the lost-scan retry: the same physical scan is not recorded twice when the response never arrived.

The same card inside the existing 3-second debounce is still one visit. The repeated response carries the same result and the same label, so the station shows the same greeting again.

## Frame

The station root fills the viewport width and is at least the viewport height. The current `max-w-[1400px]` cap comes off. The `lg` layout stays two columns. Padding keeps the content off the screen edges. Colors stay the homepage tokens already in the theme: cream `#faf7f1`, ink `#221a18`, maroon `#7d1519`, maroon-950 `#2e080a`, gold `#faa61a`, and parchment `#f3ece1`. Titles use the display face. Body text uses the existing sans. The clock and the ID use the mono face.

The book mark in the header becomes the homepage seal from `USANT_LOGO_URL`, with the existing alt text “Official seal of the University of Saint Anthony,” drawn at its natural proportions (`object-contain`). The header still shows the library name, the department and location, and the device name.

The clock is the device’s local time, formatted h:MM:SS AM or h:MM:SS PM, and it updates every second. The date line under it keeps the short weekday, short month, and day, also in device local time. Staff history and exports stay on `Asia/Manila`.

An inactive session still says “This station is not active. Please contact library staff.” and still links Staff to `/login?next=/attendance`. An active session still opens the username and password dialog. Wrong-password and pause copy stay. The footer sentence stays: “This kiosk records library entry and exit only. It does not handle book loans.” Heartbeat behavior stays.

## Tests

API tests use the existing fake Koha client.

- A check-in for Ada Cruz, first name Ada and surname Cruz, returns `{ "result": "checked_in", "patron_label": "Ada Cruz" }`. The body does not contain the card number or the Koha patron id. This replaces `test_scan_checked_in_body_has_no_patron`.
- A checkout returns the label stored on the open visit, including a visit whose label is only a preferred name. The checkout path does not need a second patron lookup to produce that string.
- A second key inside the debounce window, and a replay of the first idempotency key, each return the original result and the same label, and neither adds a visit or an event.
- An `unable` body is `{ "result": "unable" }`.
- The existing 503, 429, staff-cookie, and kiosk-cookie tests stay.

`apps/web/tests/attendance-station.spec.ts` updates the old sentences and covers:

1. The ID field is focused when the station opens.
2. An ID can be entered without clicking the field.
3. The entered ID is visible in the field.
4. A login whose body includes `patron_label` “Ada Cruz” shows “Welcome, Ada Cruz!” and “You have successfully logged in to the library.” A `checked_in` body with no `patron_label` shows “Welcome!” and that same second sentence.
5. A logout with that label shows “Thank you, Ada Cruz!” and “Your library logout has been recorded successfully.”
6. An `unable` result shows the help-desk sentence and no welcome.
7. A 503 and a request aborted with no body show that same sentence and no welcome. The aborted request’s retry uses the same idempotency key. The next completed scan uses a new key.
8. After a result, the field is empty and focused, and another ID can be entered while the message is visible.
9. The station clock text matches a 12-hour time with seconds and AM or PM, and it changes within about two seconds.
10. The header image is the homepage seal, and the page background is cream.
11. The station fills the viewport height. The staff navigation and the “Open menu” button are absent. The body does not contain “Library Hub.”

One browser test holds the first scan response, types a second ID while it is held, then releases the response. The second request carries the waiting ID and a new idempotency key.

Staff desk tests stay on check-in and check-out. No migration is part of this slice.

## Outside this slice

- A change to how `patron_label` is built, including appending a surname to a preferred name.
- Staff-desk wording, visit status rules, debounce, stale visits, cookies, or permissions.
- A drawn NFC reader, masked ID dots, or the prototype’s blue palette.
- Operating-system kiosk lockdown, an offline queue, and Module 24 charts.
