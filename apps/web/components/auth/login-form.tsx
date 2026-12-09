"use client";

import { useState, type FormEvent, type KeyboardEvent } from "react";
import { useSearchParams } from "next/navigation";

import { HugeiconsIcon } from "@hugeicons/react";
import {
  SquareLock01Icon,
  UserIcon,
  ViewIcon,
  ViewOffSlashIcon,
} from "@hugeicons/core-free-icons";
import type { IconSvgElement } from "@hugeicons/react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import {
  Field,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field";
import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupInput,
} from "@/components/ui/input-group";
import { ApiError, fetchApi } from "@/lib/api";
import { landingPath } from "@/lib/auth/landing";
import type { CurrentUser } from "@/lib/auth/types";

const fieldControl = "h-12 text-sm md:text-sm";

function FieldGlyph({
  icon,
  className = "size-5 text-stone-500",
}: {
  icon: IconSvgElement;
  className?: string;
}) {
  return (
    <HugeiconsIcon
      icon={icon}
      strokeWidth={1.8}
      aria-hidden
      className={className}
    />
  );
}

export function LoginForm() {
  const searchParams = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [usernameMissing, setUsernameMissing] = useState(false);
  const [passwordMissing, setPasswordMissing] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  function onPasswordKey(event: KeyboardEvent<HTMLInputElement>) {
    setCapsLock(event.getModifierState("CapsLock"));
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const missingUsername = username.trim() === "";
    const missingPassword = password === "";
    setUsernameMissing(missingUsername);
    setPasswordMissing(missingPassword);
    setError(null);
    if (missingUsername || missingPassword) {
      document.getElementById(missingUsername ? "username" : "password")?.focus();
      return;
    }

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
      setPassword("");
      if (caught instanceof ApiError) {
        setError(caught.detail?.message ?? caught.message);
      } else {
        setError("The sign-in service is unavailable.");
      }
      document.getElementById("password")?.focus();
    }
  }

  return (
    <Card className="w-full max-w-md text-sm shadow-sm [--card-spacing:--spacing(8)]">
      <CardHeader>
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-maroon-900">
          Koha sign-in
        </p>
        <h1 className="font-display text-3xl font-bold text-card-foreground">
          Welcome back
        </h1>
        <CardDescription className="text-sm text-stone-600">
          Sign in to continue to your library workspace.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error ? <FieldError className="mb-4">{error}</FieldError> : null}
        <form onSubmit={onSubmit} noValidate>
          <FieldGroup>
            <Field data-invalid={usernameMissing || undefined}>
              <FieldLabel htmlFor="username" className="text-sm">
                Username or card number
              </FieldLabel>
              <InputGroup className="h-12 bg-white">
                <InputGroupAddon align="inline-start" className="pl-3.5">
                  <FieldGlyph icon={UserIcon} />
                </InputGroupAddon>
                <InputGroupInput
                  id="username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoFocus
                  required
                  placeholder="Enter username or card number"
                  value={username}
                  aria-invalid={usernameMissing || undefined}
                  aria-describedby={usernameMissing ? "username-error" : undefined}
                  disabled={submitting}
                  onChange={(event) => {
                    setUsername(event.target.value);
                    setUsernameMissing(false);
                    setError(null);
                  }}
                  className={fieldControl}
                />
              </InputGroup>
              {usernameMissing ? (
                <FieldError id="username-error">
                  Enter your username or card number.
                </FieldError>
              ) : null}
            </Field>

            <Field data-invalid={passwordMissing || undefined}>
              <FieldLabel htmlFor="password" className="text-sm">
                Password
              </FieldLabel>
              <InputGroup className="h-12 bg-white">
                <InputGroupAddon align="inline-start" className="pl-3.5">
                  <FieldGlyph icon={SquareLock01Icon} />
                </InputGroupAddon>
                <InputGroupInput
                  id="password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  placeholder="Enter password"
                  value={password}
                  aria-invalid={passwordMissing || undefined}
                  aria-describedby={
                    passwordMissing || capsLock
                      ? [passwordMissing ? "password-error" : null, capsLock ? "caps-lock" : null]
                          .filter(Boolean)
                          .join(" ")
                      : undefined
                  }
                  disabled={submitting}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    setPasswordMissing(false);
                    setError(null);
                  }}
                  onKeyDown={onPasswordKey}
                  onKeyUp={onPasswordKey}
                  onBlur={() => setCapsLock(false)}
                  className={fieldControl}
                />
                <InputGroupAddon align="inline-end" className="pr-1.5">
                  <InputGroupButton
                    size="icon-sm"
                    variant="ghost"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    aria-controls="password"
                    disabled={submitting}
                    onClick={() => setShowPassword((visible) => !visible)}
                    className="size-9 text-stone-500 hover:bg-transparent hover:text-maroon-900 aria-pressed:bg-transparent dark:hover:bg-transparent"
                  >
                    <FieldGlyph
                      icon={showPassword ? ViewOffSlashIcon : ViewIcon}
                      className="size-5"
                    />
                  </InputGroupButton>
                </InputGroupAddon>
              </InputGroup>
              {passwordMissing ? (
                <FieldError id="password-error">Enter your password.</FieldError>
              ) : null}
              {capsLock ? (
                <FieldDescription id="caps-lock" aria-live="polite">
                  Caps Lock is on.
                </FieldDescription>
              ) : null}
            </Field>

            <Button
              type="submit"
              disabled={submitting}
              className="h-12 w-full bg-gold-400 text-sm font-semibold text-[#2b0709] hover:bg-[#e8950b]"
            >
              {submitting ? "Signing in…" : "Sign in"}
            </Button>
          </FieldGroup>
        </form>

        <details className="mt-6 border-t pt-4">
          <summary className="cursor-pointer text-sm font-medium text-maroon-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
            Trouble signing in?
          </summary>
          <FieldDescription className="mt-2">
            Visit your department library desk to confirm your card number or reset your password.
          </FieldDescription>
        </details>
        <FieldDescription className="mt-3">
          On a shared computer? Sign out when you are done.
        </FieldDescription>
      </CardContent>
    </Card>
  );
}
