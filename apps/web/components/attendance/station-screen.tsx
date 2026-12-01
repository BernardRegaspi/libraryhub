"use client";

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
  type ScanResult,
} from "@/lib/attendance/kiosk-api";

const INSTRUCTION =
  "Enter your ID number to check in or check out.";
const INACTIVE =
  "This station is not active. Please contact library staff.";
const UNABLE_ID =
  "Unable to process this ID. Please contact library staff.";
const UNABLE_RECORD = "Unable to record attendance. Try again.";

type StationPhase = "loading" | "active" | "inactive" | "offline";

type StatusMessage =
  | "Station online"
  | "Station offline"
  | "Checked in"
  | "Checked out"
  | typeof UNABLE_ID
  | typeof UNABLE_RECORD;

function scanResultMessage(result: ScanResult): StatusMessage {
  if (result === "checked_in") {
    return "Checked in";
  }
  if (result === "checked_out") {
    return "Checked out";
  }
  return UNABLE_ID;
}

export function StationScreen() {
  const router = useRouter();
  const [phase, setPhase] = useState<StationPhase>("loading");
  const [session, setSession] = useState<KioskSession | null>(null);
  const [status, setStatus] = useState<StatusMessage>("Station offline");
  const [cardnumber, setCardnumber] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [staffOpen, setStaffOpen] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [unlocking, setUnlocking] = useState(false);
  const statusTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const scanKey = useRef<string | null>(null);

  const clearStatusTimer = useCallback(() => {
    if (statusTimer.current !== null) {
      clearTimeout(statusTimer.current);
      statusTimer.current = null;
    }
  }, []);

  const showTransientStatus = useCallback(
    (message: StatusMessage) => {
      clearStatusTimer();
      setStatus(message);
      statusTimer.current = setTimeout(() => {
        setStatus("Station online");
        statusTimer.current = null;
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
    return () => clearStatusTimer();
  }, [clearStatusTimer]);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const value = cardnumber.trim();
    if (!value || submitting) {
      return;
    }
    setSubmitting(true);
    setCardnumber("");
    if (scanKey.current === null) {
      scanKey.current = crypto.randomUUID();
    }
    const idempotencyKey = scanKey.current;
    try {
      const { result } = await submitKioskScan(value, idempotencyKey);
      scanKey.current = null;
      if (result === "unable") {
        showTransientStatus(UNABLE_ID);
      } else {
        showTransientStatus(scanResultMessage(result));
      }
    } catch (error) {
      if (error instanceof KioskApiError) {
        scanKey.current = null;
      }
      showTransientStatus(UNABLE_RECORD);
    } finally {
      setSubmitting(false);
    }
  };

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

  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-6 py-12">
      <div className="w-full max-w-md space-y-6 rounded-xl border border-border bg-card p-8 shadow-sm">
        <header className="space-y-1 text-center">
          {phase === "active" && session ? (
            <>
              <p className="text-lg font-semibold">{session.library_name}</p>
              <p className="text-sm font-medium">{session.department_name}</p>
              <p className="text-sm text-muted-foreground">{session.location}</p>
            </>
          ) : null}
        </header>

        {phase === "inactive" ? (
          <div className="space-y-4 text-center">
            <p className="text-sm text-foreground">{INACTIVE}</p>
            <Link
              href={`/login?next=${encodeURIComponent("/attendance")}`}
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Staff
            </Link>
          </div>
        ) : null}

        {phase === "offline" ? (
          <p className="text-center text-sm text-foreground" role="status">
            {status}
          </p>
        ) : null}

        {phase === "loading" ? (
          <p className="text-center text-sm text-muted-foreground">Loading…</p>
        ) : null}

        {phase === "active" && session ? (
          <div className="space-y-6">
            <p className="text-center text-sm text-foreground">{INSTRUCTION}</p>

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="kiosk-cardnumber">ID number</Label>
                <Input
                  id="kiosk-cardnumber"
                  value={cardnumber}
                  onChange={(event) => setCardnumber(event.target.value)}
                  autoComplete="off"
                  disabled={submitting}
                />
              </div>
              <Button
                type="submit"
                className="w-full"
                disabled={submitting || cardnumber.trim() === ""}
              >
                Submit
              </Button>
            </form>

            <p className="text-center text-sm text-muted-foreground" role="status">
              {status}
            </p>

            <div className="border-t border-border pt-4">
              {!staffOpen ? (
                <Button
                  type="button"
                  variant="ghost"
                  className="w-full"
                  onClick={() => setStaffOpen(true)}
                >
                  Staff
                </Button>
              ) : (
                <form onSubmit={handleUnlock} className="space-y-3">
                  <div className="space-y-2">
                    <Label htmlFor="kiosk-username">Username</Label>
                    <Input
                      id="kiosk-username"
                      value={username}
                      onChange={(event) => setUsername(event.target.value)}
                      autoComplete="username"
                      disabled={unlocking}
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
                    />
                  </div>
                  <Button type="submit" className="w-full" disabled={unlocking}>
                    Unlock
                  </Button>
                </form>
              )}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}