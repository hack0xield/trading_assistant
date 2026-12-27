import { type FormEvent, useState } from "react";
import { Navigate } from "react-router";
import { Strip } from "#components/Strip";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";
import { Label } from "#components/ui/label";
import { ApiError, useLogin, useMe, useVersion } from "../../api/client";

function loginError(error: Error): { tone: "warning" | "error"; glyph: string; text: string } {
  const code = error instanceof ApiError ? error.code : "";
  if (code === "locked") {
    return {
      tone: "warning",
      glyph: "⚠",
      text: "Too many failed logins for this trader ID. Try again in 15 minutes.",
    };
  }
  // One message for a wrong ID and a wrong password (AC-6).
  const text =
    code === "bad_login" ? "Wrong trader ID or password." : "Could not log in. Try again.";
  return { tone: "error", glyph: "✕", text };
}

/** A field of the card: `surface` with a `border-strong` border, 44 px and 16 px text on phones. */
const FIELD = "bg-surface max-md:h-11 md:text-[13px] dark:bg-surface";

/** A field's label (`DESIGN.md` Typography: 12/500). */
const LABEL = "text-xs leading-[1.4]";

export function LoginPage() {
  const me = useMe();
  const version = useVersion();
  const login = useLogin();
  const [traderId, setTraderId] = useState("");
  const [password, setPassword] = useState("");

  if (me.data) return <Navigate to="/chats" replace />;

  const failure = login.isError ? loginError(login.error) : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    login.mutate({ trader_id: traderId, password });
  };

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-3 max-md:justify-start max-md:px-4 max-md:pt-24 max-md:pb-4">
      <div className="flex w-full max-w-90 flex-col gap-4 rounded-md border bg-surface p-6">
        <div className="flex flex-col gap-1">
          <h1 className="type-title max-md:text-lg">Trading Assistant</h1>
          <p className="text-pretty text-muted-foreground">
            Log in with the trader ID and password your admin gave you.
          </p>
        </div>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <Label htmlFor="trader-id" className={LABEL}>
              Trader ID
            </Label>
            <Input
              id="trader-id"
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              required
              className={FIELD}
              value={traderId}
              onChange={(e) => setTraderId(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="password" className={LABEL}>
              Password
            </Label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              className={FIELD}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          {failure && (
            <div role="alert">
              <Strip tone={failure.tone} glyph={failure.glyph}>
                {failure.text}
              </Strip>
            </div>
          )}
          <Button type="submit" disabled={login.isPending}>
            Log in
          </Button>
        </form>
      </div>
      <p className="font-mono type-caption text-muted-foreground">
        {version.data && `Version ${version.data.version}`}
        {version.isError && "Version unavailable"}
      </p>
    </main>
  );
}
