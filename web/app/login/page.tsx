"use client";

import { signIn } from "next-auth/react";

export default function LoginPage() {
  return <main className="login-page">
    <div className="login-card">
      <div className="brand-mark">F</div><div className="eyebrow">PRIVATE WORKSPACE</div>
      <h1>FolioCase<br />Mission Control</h1>
      <p>Sign in with the GitHub account allow-listed for this workspace.</p>
      <button className="button primary full" onClick={() => signIn("github", { callbackUrl: "/" })}><span>◉</span> Continue with GitHub</button>
      <small className="muted">Access is restricted to the configured GitHub username.</small>
    </div>
  </main>;
}
