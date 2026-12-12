"use client";

import Link from "next/link";
import { signOut } from "next-auth/react";
import { usePathname } from "next/navigation";

const links = [
  { href: "/", label: "Overview", glyph: "◫" },
  { href: "/youtube", label: "YouTube control", glyph: "▶" },
  { href: "/usage", label: "Usage & balance", glyph: "◎" },
  { href: "/buffer", label: "Buffer studio", glyph: "▤" },
  { href: "/commands", label: "Workflow runner", glyph: "▷" },
  { href: "/queue", label: "Book queue", glyph: "≡" },
  { href: "/assets", label: "Asset library", glyph: "♫" },
  { href: "/settings", label: "Secrets & vars", glyph: "⚙" },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  return (
    <div className="app-frame">
      <aside className="sidebar">
        <Link href="/" className="brand">
          <span className="brand-mark">F</span>
          <span><b>FolioCase</b><small>MISSION CONTROL</small></span>
        </Link>
        <div className="side-label">CONTROL ROOM</div>
        <nav className="nav-list">
          {links.map(({ href, label, glyph }) => (
            <Link key={href} href={href} className={`nav-link ${pathname === href ? "active" : ""}`}>
              <span className="nav-glyph">{glyph}</span>{label}
            </Link>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="connection"><i /> Private workspace</div>
          <button className="user-button" onClick={() => signOut({ callbackUrl: "/login" })}>
            <span className="avatar">K</span><span><b>krazy527</b><small>Sign out</small></span><span className="exit">↗</span>
          </button>
        </div>
      </aside>
      <main className="main-area">
        <header className="mobile-header">
          <Link href="/" className="brand"><span className="brand-mark">F</span><b>FolioCase</b></Link>
          <select aria-label="Navigate" value={pathname} onChange={(event) => { window.location.href = event.target.value; }}>
            {links.map(({ href, label }) => <option key={href} value={href}>{label}</option>)}
          </select>
        </header>
        <div className="page-wrap">{children}</div>
      </main>
    </div>
  );
}
