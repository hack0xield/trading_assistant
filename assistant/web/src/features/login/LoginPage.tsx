import { type FormEvent, useState } from "react";
import { Navigate } from "react-router";
import { Button } from "#components/ui/button";
import { Input } from "#components/ui/input";
import { Label } from "#components/ui/label";
import { ApiError, useLogin, useMe, useVersion } from "../../api/client";

function loginError(error: Error): string {
  const code = error instanceof ApiError ? error.code : "";
  // One message for a wrong ID and a wrong password (AC-6).
  if (code === "bad_login") return "Wrong trader ID or password.";
  if (code === "locked") return "Too many failed logins for this trader ID. Try again later.";
  return "Could not log in. Try again.";
}

export function LoginPage() {
  const me = useMe();
  const version = useVersion();
  const login = useLogin();
  const [traderId, setTraderId] = useState("");
  const [password, setPassword] = useState("");

  if (me.data) return <Navigate to="/chats" replace />;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    login.mutate({ trader_id: traderId, password });
  };

  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-4 p-4">
      <form
        onSubmit={submit}
        className="flex w-full max-w-xs flex-col gap-4 rounded-lg border bg-card p-6"
      >
        <h1 className="text-xl font-semibold">Trading Assistant</h1>
        <div className="flex flex-col gap-2">
          <Label htmlFor="trader-id">Trader ID</Label>
          <Input
            id="trader-id"
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
            className="max-md:h-11"
            value={traderId}
            onChange={(e) => setTraderId(e.target.value)}
          />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="password">Password</Label>
          <Input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            className="max-md:h-11"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
        {login.isError && (
          <p role="alert" className="rounded-md bg-error-bg px-3 py-2 text-error">
            {loginError(login.error)}
          </p>
        )}
        <Button type="submit" className="max-md:h-11" disabled={login.isPending}>
          Log in
        </Button>
      </form>
      <p className="font-mono text-xs text-muted-foreground">
        {version.data && `Version ${version.data.version}`}
        {version.isError && "Version unavailable"}
      </p>
    </main>
  );
}
