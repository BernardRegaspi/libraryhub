# Import Upload Progress Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show a shadcn progress bar for the bytes of an import file leaving the browser, then the existing validating line until the preview response returns.

**Architecture:** A pure `uploadPercent` helper turns `loaded` and `total` into a clamped percent. `uploadApi` posts `FormData` with `XMLHttpRequest` so the browser can report those bytes, and it reuses the existing CSRF header and `ApiError` parsing. The import drop zone renders shadcn Progress only while bytes are still sending.

**Tech Stack:** Next.js 16, React 19, `@base-ui/react` Progress, `node:test`, TypeScript.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-15-import-upload-progress-design.md`.
- Work on `feat/import-export`. Do not start from `main`.
- The percentage is bytes sent only. Do not invent a percent for Koha matching, mapping, confirm, export, or template download.
- When the body is fully sent, remove the bar. Keep the exact line `Uploading and validating…` until the response returns.
- Do not change the FastAPI import route.
- Do not add Axios or another HTTP client. `fetchApi` stays the helper for every request except this upload.
- Do not set `Content-Type` on the upload. The browser must keep the multipart boundary.
- Label copy, exact: `Upload progress`.
- Unknown or non-positive `total` returns `null` and the track is indeterminate. Do not show a made-up percent.
- UI components import `cn` from `"cn"`, matching `apps/web/components/ui/button.tsx`.
- On Windows, commit with `git commit -F` and a message file. Do not add a `Co-authored-by: Cursor` trailer. If `git log -1 --format=%B` shows that trailer, remove it with the `commit-tree` procedure in `.cursor/rules/strip-cursor-coauthor.mdc`. Do not amend. Do not use `--no-verify`.
- Commit a task only when the user has asked for commits in the session. Otherwise leave the commit step unchecked and continue.

## File structure

- Create: `apps/web/lib/api-upload.ts` — `uploadPercent` and `UploadProgress`. Kept out of `api.ts` so the node test does not load `fetch`.
- Create: `apps/web/lib/api-upload.test.ts` — percent cases from the spec.
- Modify: `apps/web/lib/api.ts` — `uploadApi`, using `uploadPercent` only as a type neighbor. The function reports `{ loaded, total }`.
- Modify: `apps/web/package.json` — add `lib/api-upload.test.ts` to the `test` script.
- Create: `apps/web/components/ui/progress.tsx` — shadcn Progress parts.
- Modify: `apps/web/components/import-export/import-export-desk.tsx` — byte phase, validating phase, and `uploadApi` for `POST /import-export/jobs`.

---

### Task 1: Percent helper

**Files:**
- Create: `apps/web/lib/api-upload.ts`
- Create: `apps/web/lib/api-upload.test.ts`
- Modify: `apps/web/package.json` (`test` script)

**Interfaces:**
- Consumes: nothing
- Produces: `uploadPercent(loaded: number, total: number): number | null` and `type UploadProgress = { loaded: number; total: number }`

- [ ] **Step 1: Write the failing test**

Create `apps/web/lib/api-upload.test.ts`:

```ts
import assert from "node:assert/strict";
import test from "node:test";

import { uploadPercent } from "./api-upload.ts";

test("uploadPercent returns 50 for half of a known total", () => {
  assert.equal(uploadPercent(50, 100), 50);
});

test("uploadPercent clamps a loaded value above the total to 100", () => {
  assert.equal(uploadPercent(150, 100), 100);
});

test("uploadPercent returns null when the total is missing or not positive", () => {
  assert.equal(uploadPercent(10, 0), null);
  assert.equal(uploadPercent(10, -1), null);
  assert.equal(uploadPercent(10, Number.NaN), null);
  assert.equal(uploadPercent(Number.NaN, 100), null);
});
```

Add `lib/api-upload.test.ts` to the `test` script in `apps/web/package.json`, in the same space-separated list as the other `lib/*/*.test.ts` globs. The script is one string. Insert the new path after `lib/auth/*.test.ts`.

- [ ] **Step 2: Run the test to verify it fails**

Run from `apps/web`:

```powershell
npm test -- lib/api-upload.test.ts
```

Expected: FAIL because `./api-upload.ts` cannot be imported.

- [ ] **Step 3: Write the minimal implementation**

Create `apps/web/lib/api-upload.ts`:

```ts
export type UploadProgress = {
  loaded: number;
  total: number;
};

export function uploadPercent(loaded: number, total: number): number | null {
  if (!Number.isFinite(loaded) || !Number.isFinite(total) || total <= 0) {
    return null;
  }
  const percent = Math.round((loaded / total) * 100);
  if (percent < 0) {
    return 0;
  }
  if (percent > 100) {
    return 100;
  }
  return percent;
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run from `apps/web`:

```powershell
npm test -- lib/api-upload.test.ts
```

Expected: 3 passing tests.

- [ ] **Step 5: Commit**

Commit only if the user asked for commits. Message: `Add import upload percent helper`.

---

### Task 2: Upload request with byte events

**Files:**
- Modify: `apps/web/lib/api.ts`

**Interfaces:**
- Consumes: `UploadProgress` from `apps/web/lib/api-upload.ts`; private `buildHeaders`, `normalizePath`, `getApiBaseUrl`, `parseErrorDetail`, and `ApiError` in `apps/web/lib/api.ts`
- Produces: `uploadApi<T>(path: string, body: FormData, onProgress: (progress: UploadProgress) => void): Promise<T>`

- [ ] **Step 1: Add `uploadApi`**

In `apps/web/lib/api.ts`, import the type:

```ts
import type { UploadProgress } from "@/lib/api-upload";
```

Add this function after `fetchApi`:

```ts
export function uploadApi<T>(
  path: string,
  body: FormData,
  onProgress: (progress: UploadProgress) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${getApiBaseUrl()}${normalizePath(path)}`);
    xhr.withCredentials = true;
    const headers = buildHeaders({ method: "POST" });
    headers.forEach((value, key) => {
      if (key.toLowerCase() === "content-type") {
        return;
      }
      xhr.setRequestHeader(key, value);
    });
    xhr.upload.onprogress = (event) => {
      onProgress({
        loaded: event.loaded,
        total: event.lengthComputable ? event.total : 0,
      });
    };
    xhr.onerror = () => {
      reject(new TypeError("Network request failed"));
    };
    xhr.onload = () => {
      const response = new Response(xhr.responseText, {
        status: xhr.status,
        headers: {
          "content-type": xhr.getResponseHeader("content-type") ?? "",
        },
      });
      void (async () => {
        if (!xhr.status || xhr.status < 200 || xhr.status >= 300) {
          reject(new ApiError(xhr.status, await parseErrorDetail(response)));
          return;
        }
        if (xhr.status === 204) {
          resolve(undefined as T);
          return;
        }
        const contentType = xhr.getResponseHeader("content-type") ?? "";
        if (contentType.includes("application/json")) {
          resolve(JSON.parse(xhr.responseText) as T);
          return;
        }
        resolve(undefined as T);
      })().catch(reject);
    };
    xhr.send(body);
  });
}
```

- [ ] **Step 2: Typecheck**

Run from `apps/web`:

```powershell
npm run typecheck
```

Expected: exit 0.

- [ ] **Step 3: Commit**

Commit only if the user asked for commits. Message: `Report import upload bytes from the browser`.

---

### Task 3: Progress bar on the import drop zone

**Files:**
- Create: `apps/web/components/ui/progress.tsx`
- Modify: `apps/web/components/import-export/import-export-desk.tsx`

**Interfaces:**
- Consumes: `uploadApi` from `@/lib/api`; `uploadPercent` from `@/lib/api-upload`; `Progress`, `ProgressLabel`, `ProgressValue` from `@/components/ui/progress`
- Produces: the drop zone UI described in the spec

- [ ] **Step 1: Add the Progress component**

Create `apps/web/components/ui/progress.tsx`:

```tsx
"use client"

import { Progress as ProgressPrimitive } from "@base-ui/react/progress"

import { cn } from "cn"

function Progress({
  className,
  children,
  value,
  ...props
}: ProgressPrimitive.Root.Props) {
  return (
    <ProgressPrimitive.Root
      value={value}
      data-slot="progress"
      className={cn("flex flex-col gap-2", className)}
      {...props}
    >
      {children}
      <ProgressTrack>
        <ProgressIndicator />
      </ProgressTrack>
    </ProgressPrimitive.Root>
  )
}

function ProgressTrack({ className, ...props }: ProgressPrimitive.Track.Props) {
  return (
    <ProgressPrimitive.Track
      className={cn(
        "relative flex h-1 w-full items-center overflow-hidden rounded-full bg-muted",
        className,
      )}
      data-slot="progress-track"
      {...props}
    />
  )
}

function ProgressIndicator({
  className,
  ...props
}: ProgressPrimitive.Indicator.Props) {
  return (
    <ProgressPrimitive.Indicator
      data-slot="progress-indicator"
      className={cn(
        "h-full bg-primary transition-all data-indeterminate:w-full data-indeterminate:animate-pulse",
        className,
      )}
      {...props}
    />
  )
}

function ProgressLabel({ className, ...props }: ProgressPrimitive.Label.Props) {
  return (
    <ProgressPrimitive.Label
      className={cn("text-sm font-medium", className)}
      data-slot="progress-label"
      {...props}
    />
  )
}

function ProgressValue({ className, ...props }: ProgressPrimitive.Value.Props) {
  return (
    <ProgressPrimitive.Value
      className={cn(
        "ml-auto text-sm text-muted-foreground tabular-nums",
        className,
      )}
      data-slot="progress-value"
      {...props}
    />
  )
}

export {
  Progress,
  ProgressIndicator,
  ProgressLabel,
  ProgressTrack,
  ProgressValue,
}
```

- [ ] **Step 2: Track the send phase in the desk**

In `apps/web/components/import-export/import-export-desk.tsx`:

Change the API import to:

```ts
import { fetchApi, uploadApi } from "@/lib/api";
```

Add:

```ts
import { uploadPercent } from "@/lib/api-upload";
import {
  Progress,
  ProgressLabel,
  ProgressValue,
} from "@/components/ui/progress";
```

Next to `const [uploading, setUploading] = useState(false);`, add:

```ts
const [uploadPhase, setUploadPhase] = useState<"idle" | "sending" | "validating">("idle");
const [uploadPercentValue, setUploadPercentValue] = useState<number | null>(null);
```

Inside `onUploadFile`, replace `setUploading(true);` and the `fetchApi` call. Keep the `FormData` construction. The request block becomes:

```ts
setUploading(true);
setUploadPhase("sending");
setUploadPercentValue(null);
try {
  const form = new FormData();
  form.set("dataset", dataset);
  form.set("file", file);
  if (dataset === "student_academic") {
    form.set("educational_level", educationalLevel);
  }
  if (academicYear.trim()) {
    form.set("academic_year", academicYear.trim());
  }
  const created = await uploadApi<ImportJobDetail>(
    "/import-export/jobs",
    form,
    ({ loaded, total }) => {
      const percent = uploadPercent(loaded, total);
      if (percent === 100) {
        setUploadPhase("validating");
        setUploadPercentValue(null);
        return;
      }
      setUploadPhase("sending");
      setUploadPercentValue(percent);
    },
  );
  setActiveJob(created);
  setDraftMapping(created.mapping ?? {});
  setUiStep("map");
  goToStep("map");
  toast.success("File uploaded. Review column mapping before you confirm.");
  void refreshOverview();
} catch (err) {
  setImportError(apiErrorMessage(err));
} finally {
  setUploading(false);
  setUploadPhase("idle");
  setUploadPercentValue(null);
}
```

Replace the validating paragraph:

```tsx
{uploading ? (
  <p className="text-sm text-muted-foreground">Uploading and validating…</p>
) : null}
```

with:

```tsx
{uploadPhase === "sending" ? (
  <Progress value={uploadPercentValue} className="mt-3">
    <div className="flex items-center justify-between gap-2">
      <ProgressLabel>Upload progress</ProgressLabel>
      <ProgressValue />
    </div>
  </Progress>
) : null}
{uploadPhase === "validating" ? (
  <p className="text-sm text-muted-foreground">Uploading and validating…</p>
) : null}
```

Leave `uploading` as the flag that disables the file input and ignores a second drop. Do not show the bar and the validating line at the same time.

- [ ] **Step 3: Typecheck and lint the touched files**

Run from `apps/web`:

```powershell
npm run typecheck
npm test -- lib/api-upload.test.ts
```

Expected: typecheck exit 0, and the three percent tests still pass.

- [ ] **Step 4: Check the drop zone in the browser**

With `npm run dev:web` and the API already running, open `http://localhost:3000/import-export` as a user who can import.

1. Choose Student academic information and an educational level.
2. Upload a small CSV.
3. Confirm “Upload progress” and a percent appear while the file is sending. A tiny file may pass through that state too quickly to read; that still matches the spec.
4. Confirm the bar is gone and “Uploading and validating…” is visible before the mapping step opens, when the response is slow enough to see.
5. Confirm a successful upload still lands on Map columns and the progress block is gone.
6. Confirm a rejected file (over 5 MB, or not CSV/XLSX) shows the existing error and no progress block, because those checks happen before `uploadApi`.

- [ ] **Step 5: Commit**

Commit only if the user asked for commits. Message: `Show import upload progress while the file is sent`.
