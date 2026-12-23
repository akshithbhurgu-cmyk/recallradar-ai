import Link from "next/link";

export default function HomePage() {
  return (
    <main className="foundation-shell">
      <section className="foundation-card" aria-labelledby="foundation-title">
        <p className="eyebrow">RecallRadar India</p>
        <h1 id="foundation-title">Food recall response, under control.</h1>
        <p>
          Confirm the source, prove the impact, approve the response, and track every outlet to
          closure with evidence and a complete audit trail.
        </p>
        <Link className="foundation-link" href="/login">
          Open the command center
        </Link>
      </section>
    </main>
  );
}
