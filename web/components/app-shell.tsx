"use client";

import Link from "next/link";
import { useEffect, type CSSProperties } from "react";
import { useApi } from "@/components/ui";
import type { ChannelProfile } from "@/lib/channel-profile";
import { signOut } from "next-auth/react";
import { usePathname } from "next/navigation";

const links = [
  { href: "/", label: "Overview", glyph: "◫" },
  { href: "/youtube", label: "YouTube control", glyph: "▶" },
  { href: "/usage", label: "Usage & balance", glyph: "◎" },
  { href: "/episodes", label: "Episodes & history", glyph: "◉" },
  { href: "/buffer", label: "Buffer studio", glyph: "▤" },
  { href: "/commands", label: "Workflow runner", glyph: "▷" },
  { href: "/queue", label: "Content queue", glyph: "≡" },
  { href: "/series", label: "Series", glyph: "❖" },
  { href: "/assets", label: "Asset library", glyph: "♫" },
  { href: "/channel", label: "Channel settings", glyph: "⚙" },
  { href: "/settings", label: "Actions credentials", glyph: "⌘" },
];

function accentInk(hex: string) {
  const channels = [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16) / 255);
  const [red, green, blue] = channels.map((value) => value < .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4);
  return .2126 * red + .7152 * green + .0722 * blue > .179 ? "#101115" : "#ffffff";
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { data, refresh } = useApi<{ profile: ChannelProfile; user?: string }>("/api/channel");
  useEffect(() => {
    window.addEventListener("channel-profile-updated", refresh);
    return () => window.removeEventListener("channel-profile-updated", refresh);
  }, [refresh]);
  const name = data?.profile.channel_name || "FolioCase";
  const user = data?.user || "Account";
  const accent = data?.profile.portal.accent;
  const style = accent ? { "--accent": accent, "--accent-ink": accentInk(accent) } as CSSProperties : undefined;
  return (
    <div className="app-frame" data-theme={data?.profile.portal.theme} style={style}>
      <aside className="sidebar">
        <Link href="/" className="brand">
          <span className="brand-mark">{name.charAt(0).toUpperCase()}</span>
          <span><b>{name}</b><small>MISSION CONTROL</small></span>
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
            <span className="avatar">{user.charAt(0).toUpperCase()}</span><span><b>{user}</b><small>Sign out</small></span><span className="exit">↗</span>
          </button>
        </div>
      </aside>
      <main className="main-area">
        <header className="mobile-header">
          <Link href="/" className="brand"><span className="brand-mark">{name.charAt(0).toUpperCase()}</span><b>{name}</b></Link>
          <select aria-label="Navigate" value={pathname} onChange={(event) => { window.location.href = event.target.value; }}>
            {links.map(({ href, label }) => <option key={href} value={href}>{label}</option>)}
          </select>
        </header>
        <div className="page-wrap">{children}</div>
      </main>
    </div>
  );
}
