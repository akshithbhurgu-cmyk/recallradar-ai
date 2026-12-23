import { AuthPanel } from "@/components/auth-panel";

export default function LoginPage() {
  return (
    <main className="auth-shell">
      <AuthPanel mode="login" />
    </main>
  );
}
