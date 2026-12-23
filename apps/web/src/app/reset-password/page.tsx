import { AuthPanel } from "@/components/auth-panel";

export default function ResetPasswordPage() {
  return (
    <main className="auth-shell">
      <AuthPanel mode="reset" />
    </main>
  );
}
