"use client";

import { useState, type FormEvent } from "react";
import { useSearchParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, fetchApi } from "@/lib/api";
import { landingPath } from "@/lib/auth/landing";
import type { CurrentUser } from "@/lib/auth/types";

export function LoginForm() {
  const searchParams = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);

    try {
      const me = await fetchApi<CurrentUser>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
        headers: { "Content-Type": "application/json" },
      });
      const destination = landingPath(me.permissions, searchParams.get("next"));
      window.location.assign(destination);
    } catch (caught) {
      setSubmitting(false);
      if (caught instanceof ApiError) {
        setError(caught.detail?.message ?? caught.message);
        return;
      }
      setError("The sign-in service is unavailable.");
    }
  }

  return (
    <form className="flex flex-col gap-6" onSubmit={onSubmit} noValidate>
      <div className="space-y-1">
        <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-muted-foreground">
          Koha sign-in
        </p>
        <h1 className="font-display text-2xl font-bold tracking-tight">
          Welcome back
        </h1>
        <p className="text-sm text-muted-foreground">
          Use your Koha username or card number and password.
        </p>
      </div>

      <div className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="username">Username or card number</Label>
          <Input
            id="username"
            name="username"
            type="text"
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            disabled={submitting}
            aria-invalid={error ? true : undefined}
          />
        </div>

        <div className="space-y-2">
          <Label htmlFor="password">Password</Label>
          <div className="flex gap-2">
            <Input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={submitting}
              aria-invalid={error ? true : undefined}
              className="min-w-0 flex-1"
            />
            <Button
              type="button"
              variant="outline"
              aria-pressed={showPassword}
              disabled={submitting}
              className="shrink-0 px-3"
              onClick={() => setShowPassword((visible) => !visible)}
            >
              {showPassword ? "Hide password" : "Show password"}
            </Button>
          </div>
        </div>

        {error ? (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        ) : null}

        <Button
          type="submit"
          disabled={submitting}
          className="w-full bg-accent text-accent-foreground hover:bg-accent/90"
        >
          Sign in
        </Button>
      </div>
    </form>
  );
}