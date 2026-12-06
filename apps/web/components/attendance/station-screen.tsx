"use client";

/* eslint-disable react-hooks/set-state-in-effect -- kiosk session, clock, and heartbeat sync on mount */

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  KioskApiError,
  fetchKioskSession,
  postKioskHeartbeat,
  submitKioskScan,
  unlockKioskStation,
  type KioskSession,
} from "@/lib/attendance/kiosk-api";
import { USANT_LOGO_URL } from "@/lib/marketing/constants";

const TAP_TITLE = "Tap your university ID";
const TAP_DETAIL =
  "Hold your card flat on the reader below the screen. Your entry or exit is recorded automatically.";
const INACTIVE = "This station is not active. Please contact library staff.";
const HELP_TITLE = "We couldn't record this scan";
const HELP_DETAIL =
  "Please see the library staff at the help desk. They will sort it out with you.";
const LOGIN_DETAIL = "You have successfully logged in to the library.";
const LOGOUT_DETAIL = "Your library logout has been recorded successfully.";

type StationPhase = "loading" | "active" | "inactive" | "offline";
type StatusMessage = "Station online" | "Station offline";
type Stage =
  | { kind: "ready" }
  | { kind: "processing" }
  | {
      kind: "result";
      tone: "login" | "logout" | "help";
      headline: string;
      detail?: string;
      time: string;
    };

function greeting(prefix: "Welcome" | "Thank you", label: string | undefined): string {
  const name = label?.trim();
  return name ? `${prefix}, ${name}!` : `${prefix}!`;
}

function localStamp(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function localClock(date: Date): { time: string; day: string } {
  const pad = (value: number) => String(value).padStart(2, "0");
  const time = `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
  const day = new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  }).format(date);
  return { time, day };
}

export function StationScreen() {
  const router = useRouter();
  const [phase, setPhase] = useState<StationPhase>("loading");
  const [session, setSession] = useState<KioskSession | null>(null);
  const [status, setStatus] = useState<StatusMessage>("Station offline");
  const [stage, setStage] = useState<Stage>({ kind: "ready" });
  const [cardnumber, setCardnumber] = useState("");
  const [staffOpen, setStaffOpen] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [unlocking, setUnlocking] = useState(false);
  const [clock, setClock] = useState<{ time: string; day: string } | null>(null);
  const statusTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const scanKey = useRef<string | null>(null);
  const fieldRef = useRef<HTMLInputElement>(null);
  const cardRef = useRef("");
  const inFlight = useRef(false);
  const sendScanRef = useRef<(value: string) => Promise<void>>(async () => {});

  function replaceCard(value: string) {
    cardRef.current = value;
    setCardnumber(value);
  }

  const clearStatusTimer = useCallback(() => {
    if (statusTimer.current !== null) {
      clearTimeout(statusTimer.current);
      statusTimer.current = null;
    }
  }, []);

  const showResult = useCallback(
    (next: Extract<Stage, { kind: "result" }>) => {
      clearStatusTimer();
      setStage(next);
      statusTimer.current = setTimeout(() => {
        setStage({ kind: "ready" });
        statusTimer.current = null;
        fieldRef.current?.focus();
      }, 4000);
    },
    [clearStatusTimer],
  );

  const loadSession = useCallback(async () => {
    try {
      const next = await fetchKioskSession();
      setSession(next);
      setPhase("active");
      setStatus("Station online");
      setStage({ kind: "ready" });
    } catch (error) {
      if (error instanceof KioskApiError && error.status === 401) {
        setSession(null);
        setPhase("inactive");
        return;
      }
      setSession(null);
      setPhase("offline");
      setStatus("Station offline");
    }
  }, []);

  useEffect(() => {
    void loadSession();
  }, [loadSession]);

  useEffect(() => {
    if (phase !== "active") {
      return;
    }
    const tick = () => {
      void postKioskHeartbeat().catch(() => {
        // Heartbeat failures do not change the visible station state.
      });
    };
    tick();
    const interval = setInterval(tick, 60_000);
    return () => clearInterval(interval);
  }, [phase]);

  useEffect(() => {
    const paint = () => setClock(localClock(new Date()));
    paint();
    const interval = setInterval(paint, 1_000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    return () => clearStatusTimer();
  }, [clearStatusTimer]);

  useEffect(() => {
    if (phase === "active") {
      fieldRef.current?.focus();
    }
  }, [phase, stage]);

  useEffect(() => {
    if (phase !== "active" || staffOpen) {
      return;
    }
    const onKey = (event: KeyboardEvent) => {
      const target = event.target;
      if (
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        (target instanceof HTMLElement &&
          (target.tagName === "INPUT" || target.tagName === "TEXTAREA"))
      ) {
        return;
      }
      if (event.key === "Enter") {
        event.preventDefault();
        void sendScanRef.current(cardRef.current);
      } else if (event.key === "Backspace") {
        event.preventDefault();
        replaceCard(cardRef.current.slice(0, -1));
      } else if (event.key === "Escape") {
        replaceCard("");
      } else if (event.key.length === 1) {
        event.preventDefault();
        replaceCard((cardRef.current + event.key).slice(0, 64));
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [phase, staffOpen]);

  const sendScan = useCallback(
    async (raw: string) => {
      const value = raw.trim();
      if (!value || inFlight.current) {
        return;
      }
      inFlight.current = true;
      clearStatusTimer();
      replaceCard("");
      setStage({ kind: "processing" });
      if (scanKey.current === null) {
        scanKey.current = crypto.randomUUID();
      }
      const idempotencyKey = scanKey.current;
      try {
        const outcome = await submitKioskScan(value, idempotencyKey);
        scanKey.current = null;
        const waiting = cardRef.current.trim();
        if (waiting) {
          inFlight.current = false;
          await sendScanRef.current(waiting);
          return;
        }
        if (outcome.result === "checked_in") {
          showResult({
            kind: "result",
            tone: "login",
            headline: greeting("Welcome", outcome.patron_label),
            detail: LOGIN_DETAIL,
            time: localStamp(new Date()),
          });
        } else if (outcome.result === "checked_out") {
          showResult({
            kind: "result",
            tone: "logout",
            headline: greeting("Thank you", outcome.patron_label),
            detail: LOGOUT_DETAIL,
            time: localStamp(new Date()),
          });
        } else {
          showResult({
            kind: "result",
            tone: "help",
            headline: HELP_TITLE,
            detail: HELP_DETAIL,
            time: localStamp(new Date()),
          });
        }
      } catch (error) {
        if (error instanceof KioskApiError) {
          scanKey.current = null;
          const waiting = cardRef.current.trim();
          if (waiting) {
            inFlight.current = false;
            await sendScanRef.current(waiting);
            return;
          }
        }
        showResult({
          kind: "result",
          tone: "help",
          headline: HELP_TITLE,
          detail: HELP_DETAIL,
          time: localStamp(new Date()),
        });
      } finally {
        inFlight.current = false;
        fieldRef.current?.focus();
      }
    },
    [clearStatusTimer, showResult],
  );

  useEffect(() => {
    sendScanRef.current = sendScan;
  }, [sendScan]);

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    void sendScanRef.current(cardRef.current);
  }

  const handleUnlock = async (event: React.FormEvent) => {
    event.preventDefault();
    if (unlocking) {
      return;
    }
    setUnlocking(true);
    try {
      await unlockKioskStation(username, password);
      setPassword("");
      router.push("/attendance");
    } catch {
      setUnlocking(false);
    }
  };

  const libraryName = session?.library_name ?? "Entry and exit";
  const stationLine = session
    ? [session.department_name, session.location].filter(Boolean).join(" · ")
    : "Attendance station";

  return (
    <div
      data-testid="attendance-station"
      className="flex min-h-screen w-full flex-col gap-4 bg-cream px-4 py-4 text-ink"
    >
      <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 items-center gap-3">
          <Image
            src={USANT_LOGO_URL}
            alt="Official seal of the University of Saint Anthony"
            width={44}
            height={44}
            className="size-11 shrink-0 object-contain"
            priority
          />
          <div className="min-w-0">
            <div className="font-display text-xl leading-tight font-semibold">
              {libraryName}
            </div>
            <div className="text-sm text-ink/60">{stationLine}</div>
          </div>
        </div>
        <div className="flex items-center gap-4 sm:gap-6">
          {session ? (
            <div className="text-right">
              <div className="leading-tight font-medium">{session.device_name}</div>
              <div className="font-mono text-sm text-ink/60">Station</div>
            </div>
          ) : null}
          <div className="hidden h-10 w-px bg-maroon-700/15 sm:block" aria-hidden="true" />
          <div className="text-right tabular-nums">
            <div
              data-testid="station-clock"
              className="font-mono text-2xl leading-tight font-semibold"
            >
              {clock?.time ?? "--:--:--"}
            </div>
            <div className="text-sm text-ink/60">{clock?.day ?? " "}</div>
          </div>
        </div>
      </header>

      {phase === "active" && session ? (
        <main className="grid flex-1 gap-4 lg:grid-cols-[1.35fr_1fr]">
          <section
            className="relative flex min-h-[26rem] items-center justify-center overflow-hidden rounded-3xl border border-maroon-700/15 bg-white"
            aria-label="Scan status"
          >
            <StagePanel stage={stage} status={status} />
          </section>

          <section
            className="flex flex-col gap-4 rounded-3xl border border-maroon-700/15 bg-white p-5 md:p-6"
            aria-label="Type your card number"
          >
            <div>
              <h2 className="font-display text-2xl font-semibold">
                Or type your card number
              </h2>
              <p className="text-ink/60">The number printed on your library card.</p>
            </div>
            <form onSubmit={handleSubmit} className="flex flex-col gap-4">
              <div>
                <Label htmlFor="kiosk-cardnumber" className="sr-only">
                  ID number
                </Label>
                <Input
                  ref={fieldRef}
                  id="kiosk-cardnumber"
                  value={cardnumber}
                  onChange={(event) => replaceCard(event.target.value)}
                  autoComplete="off"
                  autoFocus
                  placeholder="Card number"
                  className="h-[4.5rem] caret-transparent rounded-2xl border-maroon-700/15 bg-parchment text-center font-mono text-3xl tracking-[0.4em] text-ink shadow-none placeholder:text-lg placeholder:tracking-normal placeholder:text-ink/40 focus-visible:border-maroon-700/15 focus-visible:ring-0 md:text-3xl md:placeholder:text-lg"
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                {["1", "2", "3", "4", "5", "6", "7", "8", "9", "clear", "0", "back"].map(
                  (key) => (
                    <button
                      key={key}
                      type="button"
                      onMouseDown={(event) => event.preventDefault()}
                      onClick={() => {
                        replaceCard(
                          key === "clear"
                            ? ""
                            : key === "back"
                              ? cardRef.current.slice(0, -1)
                              : (cardRef.current + key).slice(0, 64),
                        );
                        fieldRef.current?.focus();
                      }}
                      className={`min-h-[4.25rem] rounded-2xl border border-maroon-700/15 bg-parchment font-semibold transition-transform active:scale-[0.98] ${
                        key === "clear" || key === "back"
                          ? "font-sans text-base text-ink/60"
                          : "font-mono text-[1.75rem] text-ink"
                      }`}
                    >
                      {key === "clear" ? "Clear" : key === "back" ? "Delete" : key}
                    </button>
                  ),
                )}
              </div>
              <Button
                type="submit"
                className="h-16 rounded-2xl bg-maroon-700 text-xl text-cream hover:bg-maroon-800"
                disabled={cardnumber.trim() === ""}
              >
                Submit
              </Button>
            </form>
          </section>
        </main>
      ) : (
        <section
          className="relative flex min-h-[26rem] flex-1 items-center justify-center overflow-hidden rounded-3xl border border-maroon-700/15 bg-white"
          aria-label="Scan status"
        >
          {phase === "loading" ? (
            <p className="text-ink/60">Loading…</p>
          ) : null}
          {phase === "inactive" ? (
            <div className="flex max-w-md flex-col items-center gap-5 px-6 py-10 text-center">
              <WarningMark />
              <p className="font-display text-3xl font-semibold text-balance md:text-5xl">
                {INACTIVE}
              </p>
              <Link
                href={`/login?next=${encodeURIComponent("/attendance")}`}
                className="text-sm font-medium text-maroon-700 underline-offset-4 hover:underline"
              >
                Staff
              </Link>
            </div>
          ) : null}
          {phase === "offline" ? (
            <div className="flex max-w-md flex-col items-center gap-5 px-6 py-10 text-center">
              <WarningMark />
              <p className="font-display text-3xl font-semibold md:text-5xl" role="status">
                {status}
              </p>
            </div>
          ) : null}
        </section>
      )}

      <footer className="flex flex-wrap items-center justify-between gap-3 text-sm text-ink/60">
        {phase === "active" ? (
          <button
            type="button"
            className="rounded-xl px-3 py-2 font-medium text-ink hover:bg-white"
            onClick={() => setStaffOpen(true)}
          >
            Staff
          </button>
        ) : (
          <span />
        )}
        <p className="min-w-0 text-center">
          This kiosk records library entry and exit only. It does not handle book loans.
        </p>
        <span
          className={`inline-block size-3 rounded-full ${
            phase === "active" && status === "Station online"
              ? "bg-maroon-700"
              : "bg-gold-400"
          }`}
          role="img"
          aria-label={phase === "active" ? status : phase}
        />
      </footer>

      {phase === "active" && staffOpen ? (
        <div
          className="fixed inset-0 z-40 grid place-items-center bg-maroon-950/60 p-4"
          role="presentation"
          onClick={() => {
            if (!unlocking) {
              setStaffOpen(false);
            }
          }}
        >
          <div
            className="w-full max-w-lg rounded-3xl border border-maroon-700/15 bg-white p-6 shadow-2xl"
            role="dialog"
            aria-modal="true"
            aria-labelledby="kiosk-staff-title"
            onClick={(event) => event.stopPropagation()}
          >
            <form onSubmit={handleUnlock} className="flex flex-col gap-4" autoComplete="off">
              <div>
                <h2 id="kiosk-staff-title" className="font-display text-2xl font-semibold">
                  Staff sign-in
                </h2>
                <p className="text-ink/60">
                  Sign in again to unlock this kiosk screen.
                </p>
              </div>
              <div className="space-y-2">
                <Label htmlFor="kiosk-username">Username</Label>
                <Input
                  id="kiosk-username"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  autoComplete="username"
                  disabled={unlocking}
                  className="h-12 rounded-xl border-maroon-700/20 bg-parchment"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="kiosk-password">Password</Label>
                <Input
                  id="kiosk-password"
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  disabled={unlocking}
                  className="h-12 rounded-xl border-maroon-700/20 bg-parchment"
                />
              </div>
              <div className="flex gap-3">
                <Button
                  type="button"
                  variant="outline"
                  className="h-12 flex-1 rounded-xl"
                  disabled={unlocking}
                  onClick={() => setStaffOpen(false)}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  className="h-12 flex-1 rounded-xl bg-maroon-700 text-cream hover:bg-maroon-800"
                  disabled={unlocking}
                >
                  Unlock
                </Button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function StagePanel({ stage, status }: { stage: Stage; status: StatusMessage }) {
  if (stage.kind === "processing") {
    return (
      <div className="flex flex-col items-center gap-6 px-6 py-10 text-center">
        <div
          className="size-[4.5rem] animate-spin rounded-full border-[7px] border-parchment border-t-maroon-700"
          aria-hidden="true"
        />
        <p className="font-display text-3xl font-semibold md:text-4xl">Checking your ID</p>
        <p className="text-lg text-ink/60">This only takes a moment.</p>
      </div>
    );
  }

  if (stage.kind === "result" && stage.tone !== "help") {
    const leaving = stage.tone === "logout";
    return (
      <div className="flex flex-col items-center gap-6 px-6 py-10 text-center">
        <div
          className={`kiosk-stamp inline-flex -rotate-3 flex-col items-center gap-1 rounded-2xl border-4 px-8 py-4 font-mono tracking-[0.14em] uppercase shadow-[0_0_0_3px_white,0_0_0_5px_currentColor] ${
            leaving ? "text-maroon-950" : "text-maroon-700"
          }`}
          aria-hidden="true"
        >
          <span className="text-sm font-semibold">{leaving ? "Out" : "In"}</span>
          <span className="text-[clamp(2.125rem,6vw,3.5rem)] leading-tight font-semibold tracking-normal normal-case">
            {stage.time}
          </span>
        </div>
        <h1 className="font-display text-4xl font-semibold md:text-6xl" role="status">
          {stage.headline}
        </h1>
        <p className="max-w-md text-lg text-ink/60 md:text-xl">{stage.detail}</p>
        <div className="kiosk-bar absolute bottom-0 left-0 h-1.5 w-full origin-left bg-maroon-700" />
      </div>
    );
  }

  if (stage.kind === "result") {
    return (
      <div className="flex flex-col items-center gap-5 px-6 py-10 text-center">
        <WarningMark />
        <h1 className="font-display text-3xl font-semibold text-balance md:text-5xl" role="status">
          {stage.headline}
        </h1>
        {stage.detail ? (
          <p className="max-w-md text-lg text-ink/60 md:text-xl">{stage.detail}</p>
        ) : null}
        <div className="kiosk-bar absolute bottom-0 left-0 h-1.5 w-full origin-left bg-gold-400" />
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-5 px-6 py-10 text-center">
      <CardMark />
      <h1 className="font-display text-4xl font-semibold tracking-tight text-balance md:text-6xl">
        {TAP_TITLE}
      </h1>
      <p className="max-w-md text-lg text-ink/60 md:text-xl">{TAP_DETAIL}</p>
      <p className="sr-only" role="status">
        {status}
      </p>
    </div>
  );
}

function CardMark() {
  return (
    <svg viewBox="0 0 200 200" className="h-44 w-44 text-maroon-700 md:h-56 md:w-56" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="3">
        <circle className="kiosk-ring" cx="100" cy="100" r="46" />
        <circle className="kiosk-ring kiosk-ring-2" cx="100" cy="100" r="46" />
        <circle className="kiosk-ring kiosk-ring-3" cx="100" cy="100" r="46" />
      </g>
      <rect x="62" y="74" width="76" height="52" rx="9" fill="white" stroke="currentColor" strokeWidth="4" />
      <circle cx="82" cy="94" r="7" fill="currentColor" />
      <rect x="95" y="90" width="31" height="4.5" rx="2" fill="currentColor" />
      <rect x="95" y="100" width="22" height="4.5" rx="2" fill="currentColor" opacity="0.55" />
      <rect x="72" y="112" width="54" height="4.5" rx="2" fill="currentColor" opacity="0.35" />
    </svg>
  );
}

function WarningMark() {
  return (
    <div className="grid size-24 place-items-center rounded-full bg-gold-100 text-gold-700" aria-hidden="true">
      <svg width="48" height="48" viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round">
        <circle cx="24" cy="24" r="19" />
        <path d="M24 14v13M24 33.5v.5" />
      </svg>
    </div>
  );
}