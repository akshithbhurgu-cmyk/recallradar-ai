import { AuthPanel } from "@/components/auth-panel";

export default function ForgotPasswordPage() {
  return (
    <main className="auth-shell">
      <AuthPanel mode="forgot" />
    </main>
  );
}
