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
  "Hold your card flat on the reader below the screen. Your time in or time out is recorded automatically.";
const FOOTER_NOTE =
  "This station records library entry and exit only. For book loans, go to the circulation desk.";
const INACTIVE = "This station is not active. Please contact library staff.";
const HELP_TITLE = "We couldn't record this scan";
const HELP_DETAIL =
  "Please see the library staff at the help desk. They will sort it out with you.";
const LOGIN_DETAIL = "You have successfully logged in to the library.";
const LOGOUT_DETAIL = "Your library logout has been recorded successfully.";
const CLOSED_TITLE = "The library is closed.";
const CLOSED_DETAIL =
  "Students and faculty were logged out automatically. Please see library staff if you need help.";

type StationPhase = "loading" | "active" | "inactive" | "offline";
type StatusMessage = "Station online" | "Station offline";
type Stage =
  | { kind: "ready" }
  | { kind: "processing" }
  | {
      kind: "result";
      tone: "login" | "logout" | "help" | "closed";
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
  const hours = date.getHours();
  const hour12 = hours % 12 === 0 ? 12 : hours % 12;
  const suffix = hours >= 12 ? "PM" : "AM";
  const time = `${hour12}:${pad(date.getMinutes())}:${pad(date.getSeconds())} ${suffix}`;
  const day = new Intl.DateTimeFormat("en-PH", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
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
  const idleClear = useRef<ReturnType<typeof setTimeout> | null>(null);
  const scanKey = useRef<string | null>(null);
  const fieldRef = useRef<HTMLInputElement>(null);
  const cardRef = useRef("");
  const inFlight = useRef(false);
  const sendScanRef = useRef<(value: string) => Promise<void>>(async () => {});

  function replaceCard(value: string) {
    cardRef.current = value;
    setCardnumber(value);
    if (idleClear.current !== null) {
      clearTimeout(idleClear.current);
      idleClear.current = null;
    }
    if (value) {
      idleClear.current = setTimeout(() => {
        cardRef.current = "";
        setCardnumber("");
        idleClear.current = null;
      }, 15_000);
    }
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
    return () => {
      clearStatusTimer();
      if (idleClear.current !== null) {
        clearTimeout(idleClear.current);
      }
    };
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
        } else if (outcome.result === "library_closed") {
          showResult({
            kind: "result",
            tone: "closed",
            headline: CLOSED_TITLE,
            detail: CLOSED_DETAIL,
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

  const stationSubtitle = session?.department_name
    ? `${session.department_name} entry and exit station`
    : "Entry and exit station";
  const stationMeta = session
    ? [session.library_name, session.location, session.device_name].filter(Boolean).join(" · ")
    : "";

  return (
    <div
      data-testid="attendance-station"
      className="kiosk-root flex min-h-dvh w-full flex-col bg-[#f6f3ec] text-[#231b1d] lg:h-dvh lg:overflow-hidden"
    >
      <header className="flex items-center justify-between gap-4 border-b-4 border-[#e0ab2f] bg-[#440915] px-5 py-3 text-white lg:px-8">
        <div className="flex min-w-0 items-center gap-4">
          <div className="relative grid size-14 shrink-0 place-items-center overflow-hidden rounded-full border-2 border-[#e0ab2f] bg-white">
            <span className="kiosk-display text-sm font-bold text-[#6e1022]">USANT</span>
            <Image
              src={USANT_LOGO_URL}
              alt="Official seal of the University of Saint Anthony"
              width={56}
              height={56}
              className="absolute inset-0 size-full bg-white object-contain"
              priority
            />
          </div>
          <div className="min-w-0">
            <h1 className="kiosk-display text-2xl leading-tight font-semibold lg:text-3xl">
              University of Saint Anthony
            </h1>
            <p className="text-sm text-white/75 lg:text-base">{stationSubtitle}</p>
            {stationMeta ? <p className="text-sm text-white/60">{stationMeta}</p> : null}
          </div>
        </div>
        <div className="text-right tabular-nums">
          <div
            data-testid="station-clock"
            className="kiosk-display text-xl leading-none font-semibold whitespace-nowrap sm:text-3xl lg:text-4xl"
          >
            {clock?.time ?? "--:--"}
          </div>
          <div className="mt-1 hidden text-sm text-white/75 sm:block">{clock?.day ?? ""}</div>
        </div>
      </header>

      {phase === "active" && session ? (
        <main className="grid min-h-0 flex-1 gap-5 p-4 lg:grid-cols-[1.55fr_1fr] lg:p-5">
          <section
            aria-live="assertive"
            aria-label="Scan status"
            className="relative min-h-[520px] overflow-hidden rounded-xl bg-[#6e1022] text-white lg:min-h-0"
          >
            <StagePanel stage={stage} status={status} />
          </section>

          <section
            className="flex min-h-0 flex-col rounded-xl border border-[#6e1022]/10 bg-white p-5 lg:p-6"
            aria-label="Manual entry"
          >
            <h2 className="kiosk-display text-3xl font-semibold">No card? Type your number</h2>
            <p className="text-[#231b1d]/65">Use the number printed on your library card.</p>
            <form onSubmit={handleSubmit} className="flex min-h-0 flex-1 flex-col">
              <Label htmlFor="kiosk-cardnumber" className="sr-only">
                Card number
              </Label>
              <Input
                ref={fieldRef}
                id="kiosk-cardnumber"
                value={cardnumber}
                onChange={(event) => replaceCard(event.target.value.slice(0, 64))}
                autoComplete="off"
                autoFocus
                placeholder="Card number"
                className="mt-3 h-auto w-full rounded-lg border-2 border-[#6e1022]/25 bg-[#f6f3ec] py-3 text-center text-3xl tracking-widest text-[#231b1d] tabular-nums shadow-none placeholder:text-xl placeholder:tracking-normal placeholder:text-[#231b1d]/45 focus-visible:border-[#6e1022]/25 focus-visible:ring-0 md:text-3xl md:placeholder:text-xl"
              />
              <div className="mt-3 grid min-h-72 flex-1 grid-cols-3 gap-2.5 text-3xl lg:min-h-0">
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
                      className={`cursor-pointer rounded-lg border border-[#6e1022]/15 bg-white font-semibold text-[#231b1d] shadow-[0_2px_0_rgb(110_16_34/0.14)] select-none focus-visible:outline-3 focus-visible:outline-[#e0ab2f] active:translate-y-0.5 active:bg-[#f6f3ec] active:shadow-none ${
                        key === "clear" || key === "back" ? "text-lg" : ""
                      }`}
                    >
                      {key === "clear" ? "Clear" : key === "back" ? "Delete" : key}
                    </button>
                  ),
                )}
              </div>
              <button
                type="submit"
                className="mt-4 cursor-pointer rounded-lg bg-[#6e1022] py-4 text-xl font-bold text-white focus-visible:outline-3 focus-visible:outline-[#e0ab2f] disabled:cursor-default disabled:bg-[#6e1022]/35"
                disabled={cardnumber.trim() === ""}
              >
                Record my visit
              </button>
            </form>
          </section>
        </main>
      ) : (
        <main className="grid min-h-0 flex-1 p-4 lg:p-5">
          <section
            aria-label="Scan status"
            className="relative flex min-h-[520px] items-center justify-center overflow-hidden rounded-xl bg-[#6e1022] text-white lg:min-h-0"
          >
            {phase === "loading" ? <p className="text-white/80">Loading…</p> : null}
            {phase === "inactive" ? (
              <div className="flex max-w-md flex-col items-center gap-5 px-6 py-10 text-center">
                <WarningMark />
                <p className="kiosk-display text-3xl font-semibold text-balance md:text-5xl">
                  {INACTIVE}
                </p>
                <Link
                  href={`/login?next=${encodeURIComponent("/attendance")}`}
                  className="font-semibold text-[#e0ab2f] underline"
                >
                  Staff sign in
                </Link>
              </div>
            ) : null}
            {phase === "offline" ? (
              <div className="flex max-w-md flex-col items-center gap-5 px-6 py-10 text-center">
                <WarningMark />
                <p className="kiosk-display text-3xl font-semibold md:text-5xl" role="status">
                  {status}
                </p>
                <p className="text-lg text-white/80">
                  Please sign the logbook at the desk.
                </p>
              </div>
            ) : null}
          </section>
        </main>
      )}

      <footer className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-5 pb-3 text-sm text-[#231b1d]/70 lg:px-8">
        <span className="flex items-center gap-2">
          <span
            className={`size-2.5 rounded-full ${
              phase === "active" && status === "Station online" ? "bg-[#17603e]" : "bg-[#8a5a00]"
            }`}
            role="img"
            aria-label={phase === "active" ? status : phase}
          />
          {phase === "active" && status === "Station online" ? "Ready for cards" : status}
        </span>
        <p>{FOOTER_NOTE}</p>
        {phase === "active" ? (
          <button
            type="button"
            className="font-semibold text-[#6e1022] underline"
            onClick={() => setStaffOpen(true)}
          >
            Staff sign in
          </button>
        ) : (
          <span />
        )}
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
                <h2 id="kiosk-staff-title" className="kiosk-display text-2xl font-semibold">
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
      <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 bg-white px-8 text-center text-[#231b1d]">
        <div
          className="size-16 animate-spin rounded-full border-[7px] border-[#f6f3ec] border-t-[#6e1022]"
          aria-hidden="true"
        />
        <p className="kiosk-display text-3xl font-semibold md:text-4xl">Checking your ID</p>
        <p className="text-lg text-[#231b1d]/65">This only takes a moment.</p>
      </div>
    );
  }

  if (stage.kind === "result") {
    const tone =
      stage.tone === "login"
        ? {
            bg: "bg-[#17603e]",
            title: "Time in recorded",
            note: `Entered at ${stage.time}`,
            icon: "M5 13l4 4L19 7",
          }
        : stage.tone === "logout"
          ? {
              bg: "bg-[#8a5a00]",
              title: "Time out recorded",
              note: `Left at ${stage.time}`,
              icon: "M5 13l4 4L19 7",
            }
          : stage.tone === "closed"
            ? {
                bg: "bg-[#440915]",
                title: "",
                note: "",
                icon: "M6 6l12 12M18 6L6 18",
              }
            : {
                bg: "bg-[#a11b1b]",
                title: "Nothing was recorded",
                note: "Ask the librarian at the desk for help.",
                icon: "M6 6l12 12M18 6L6 18",
              };
    return (
      <div className="absolute inset-0 flex flex-col bg-white text-[#231b1d]">
        <div className={`${tone.bg} flex items-center gap-4 px-8 py-5 text-white`}>
          <svg
            className="size-12 shrink-0"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d={tone.icon} />
          </svg>
          {tone.title ? (
            <p className="kiosk-display text-3xl font-semibold lg:text-5xl">{tone.title}</p>
          ) : null}
        </div>
        <div className="kiosk-rise flex flex-1 flex-col items-center justify-center gap-4 px-8 text-center">
          <h2 className="kiosk-display text-5xl font-semibold text-[#6e1022] lg:text-7xl" role="status">
            {stage.headline}
          </h2>
          {stage.detail ? <p className="text-2xl text-[#231b1d]/70">{stage.detail}</p> : null}
          {tone.note ? (
            <p className="border-t-2 border-[#e0ab2f] pt-4 text-2xl font-semibold lg:text-3xl">
              {tone.note}
            </p>
          ) : null}
        </div>
        <div className="h-2 bg-[#f6f3ec]">
          <div className="kiosk-bar h-full bg-[#e0ab2f]" />
        </div>
      </div>
    );
  }

  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center px-6 py-4 text-center">
      <div className="kiosk-arch h-[min(21rem,46vh)] w-[min(18rem,70%)] border-2 border-[#e0ab2f] p-2">
        <div className="kiosk-arch grid size-full place-items-center border border-[#e0ab2f]/50">
          <div className="relative grid size-32 place-items-center">
            <span className="kiosk-pulse absolute inset-0 rounded-full border-2 border-[#e0ab2f]" />
            <span className="kiosk-pulse kiosk-pulse-2 absolute inset-0 rounded-full border-2 border-[#e0ab2f]" />
            <span className="kiosk-pulse kiosk-pulse-3 absolute inset-0 rounded-full border-2 border-[#e0ab2f]" />
            <svg className="relative w-24" viewBox="0 0 96 66" fill="none" aria-hidden="true">
              <rect x="2" y="2" width="92" height="62" rx="8" fill="#fff" stroke="#e0ab2f" strokeWidth="4" />
              <circle cx="27" cy="26" r="10" fill="#6e1022" />
              <path d="M13 50c2-14 26-14 28 0" fill="#6e1022" />
              <path d="M52 22h28M52 34h22M52 46h28" stroke="#6e1022" strokeWidth="5" strokeLinecap="round" />
            </svg>
          </div>
        </div>
      </div>
      <h2 className="kiosk-display mt-6 text-4xl font-semibold lg:text-6xl">{TAP_TITLE}</h2>
      <p className="mt-3 max-w-md text-lg text-white/80 lg:text-xl">{TAP_DETAIL}</p>
      <p className="sr-only" role="status">
        {status}
      </p>
    </div>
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