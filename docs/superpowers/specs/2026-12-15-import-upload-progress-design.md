# Import upload progress

Date: 2026-12-15
Status: approved

## Purpose

While a staff member sends an import file, the Import / Export page shows how much of that file has left the browser. The bar tracks bytes sent. It does not estimate the later Koha match.

## Decisions

- The percentage is `loaded / total` from the browser upload event, rounded to a whole number and clamped from 0 to 100.
- When the file has been fully sent, the bar is removed. The existing line “Uploading and validating…” stays until the preview response returns.
- The server API does not change. Validation progress is not invented.
- The control is the shadcn Progress set already used by this app’s Base UI components: label on the left, percent on the right, track underneath.
- `fetch` stays the helper for every other request. Upload progress uses `XMLHttpRequest` because `fetch` does not report bytes sent.

## Behavior

The drop zone is disabled for the whole request, as it is today.

| Phase | What the staff member sees |
|---|---|
| Request not started | No progress block. |
| Bytes still sending, total known | “Upload progress”, the percent, and a filled track. |
| Bytes still sending, total unknown | “Upload progress” and an indeterminate track. No invented percent. |
| Body sent, response not back yet | No progress block. “Uploading and validating…” |
| Success or failure | No progress block. Existing toast, step change, or error text. |

A file that finishes sending in one event may show 100% only for that event, then the validating line. That is expected.

## Pieces

| Piece | Responsibility |
|---|---|
| `uploadPercent(loaded, total)` | Returns the clamped percent, or `null` when `total` is missing, not finite, or not greater than zero. |
| `uploadApi` in `apps/web/lib/api.ts` | `POST` with `FormData`. Same `/api/v1` prefix, session cookie, CSRF header, and `ApiError` parsing as `fetchApi`. Calls back with `{ loaded, total }` from `xhr.upload` `progress`. Resolves with the JSON body. Does not set `Content-Type`, so the browser keeps the multipart boundary. |
| `apps/web/components/ui/progress.tsx` | shadcn Progress for the `base-mira` style: `Progress`, `ProgressLabel`, `ProgressValue`, `ProgressTrack`, `ProgressIndicator`. |
| Import drop zone | Owns the percent state. Uses `uploadApi` for `POST /import-export/jobs` only. |

## Out of scope

- A percent for mapping, preview, confirm, export, or template download.
- A server endpoint that reports validation progress.
- A new HTTP client library.

## Testing

- Unit-test `uploadPercent`: half of a known total is 50; values above the total clamp to 100; a missing or zero total returns `null`.
- After implementation, upload a small CSV on the Import / Export page and confirm the bar appears while the file is sending, then yields to “Uploading and validating…” until the preview step opens.
