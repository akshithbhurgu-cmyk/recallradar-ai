"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";

const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type FormMode = "login" | "forgot" | "reset";

type LoginResult = {
  access_token: string;
  expires_in_seconds: number;
  user: { full_name: string; email: string; role: string };
  organization_id: string;
};

async function apiRequest(path: string, body: Record<string, string>) {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = (await response.json()) as Record<string, unknown>;
  if (!response.ok) {
    throw new Error(typeof payload.detail === "string" ? payload.detail : "Request failed.");
  }
  return payload;
}

export function AuthPanel({ mode }: { mode: FormMode }) {
  const router = useRouter();
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [signedIn, setSignedIn] = useState<LoginResult | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    const data = new FormData(event.currentTarget);
    const value = (name: string) => String(data.get(name) ?? "");
    try {
      if (mode === "login") {
        const response = (await apiRequest("/auth/login", {
          organization_slug: value("organizationSlug"),
          email: value("email"),
          password: value("password"),
        })) as unknown as LoginResult;
        sessionStorage.setItem("recallRadarSession", JSON.stringify(response));
        setSignedIn(response);
        router.push("/command-center");
        return;
      }
      if (mode === "forgot") {
        const response = await apiRequest("/auth/forgot-password", {
          organization_slug: value("organizationSlug"),
          email: value("email"),
        });
        const token = typeof response.reset_token === "string" ? response.reset_token : null;
        setMessage(
          token
            ? `Development recovery token: ${token}`
            : "If the account exists, recovery instructions have been created.",
        );
        return;
      }
      await apiRequest("/auth/reset-password", {
        token: value("token"),
        new_password: value("password"),
      });
      setMessage("Password updated. You can now sign in.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Request failed.");
    }
  }

  if (signedIn) {
    return (
      <section className="auth-card" aria-live="polite">
        <p className="eyebrow">Authenticated session</p>
        <h1>Signed in as {signedIn.user.full_name}</h1>
        <p className="auth-copy">
          {signedIn.user.email} · {signedIn.user.role.replaceAll("_", " ")}
        </p>
        <p className="auth-note">
          Opening your organization incident command center.
        </p>
      </section>
    );
  }

  const copy = {
    login: {
      eyebrow: "Secure access",
      title: "Enter your organization workspace.",
      submit: "Sign in",
    },
    forgot: {
      eyebrow: "Account recovery",
      title: "Create a secure reset request.",
      submit: "Create recovery request",
    },
    reset: {
      eyebrow: "Set a new password",
      title: "Restore access to your workspace.",
      submit: "Update password",
    },
  }[mode];

  return (
    <section className="auth-card" aria-labelledby="auth-title">
      <p className="eyebrow">{copy.eyebrow}</p>
      <h1 id="auth-title">{copy.title}</h1>
      <form className="auth-form" onSubmit={submit}>
        {mode !== "reset" && (
          <label>
            Organization identifier
            <input autoComplete="organization" name="organizationSlug" required />
          </label>
        )}
        {mode !== "reset" && (
          <label>
            Email address
            <input autoComplete="email" name="email" required type="email" />
          </label>
        )}
        {mode === "reset" && (
          <label>
            Recovery token
            <input autoComplete="one-time-code" name="token" required />
          </label>
        )}
        {mode !== "forgot" && (
          <label>
            {mode === "login" ? "Password" : "New password"}
            <input
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              minLength={12}
              name="password"
              required
              type="password"
            />
          </label>
        )}
        {error && <p className="auth-error">{error}</p>}
        {message && <p className="auth-message">{message}</p>}
        <button type="submit">{copy.submit}</button>
      </form>
      <nav className="auth-links" aria-label="Account actions">
        {mode !== "login" && <Link href="/login">Back to sign in</Link>}
        {mode === "login" && <Link href="/forgot-password">Forgot password?</Link>}
        {mode === "forgot" && <Link href="/reset-password">Already have a token?</Link>}
      </nav>
    </section>
  );
}
