import { useEffect, useState } from "react";
import { get } from "../api";
import type { ServerStatus } from "../types";
import { ROUTES, type Route } from "../routes";

const ICONS: Record<Route, string> = {
  overview: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  tasks: "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
  run: "M7 4l13 8-13 8z",
  compare: "M7 4v16M17 4v16M3 8l4-4 4 4M13 16l4 4 4-4",
  history: "M12 7v5l3 2M20.5 12a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0z",
};

interface InstallEvent extends Event { prompt: () => Promise<void>; userChoice: Promise<unknown> }

export default function Sidebar({ route }: { route: Route }) {
  const [status, setStatus] = useState<ServerStatus | null>(null);
  const [install, setInstall] = useState<InstallEvent | null>(null);

  useEffect(() => {
    get<ServerStatus>("/api/status").then(setStatus).catch(() => undefined);
    const onPrompt = (e: Event) => { e.preventDefault(); setInstall(e as InstallEvent); };
    window.addEventListener("beforeinstallprompt", onPrompt);
    return () => window.removeEventListener("beforeinstallprompt", onPrompt);
  }, []);

  const dot = (cls: string, text: string) => (
    <div className={`stat ${cls}`}><i /><span>{text}</span></div>
  );

  return (
    <aside className="side">
      <div className="logo">
        <svg width="26" height="26" viewBox="0 0 64 64" aria-hidden="true">
          <rect width="64" height="64" rx="14" fill="#26334a" />
          <path d="M16 34l10 10 22-24" fill="none" stroke="#8392ff" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        agenteval
      </div>
      <nav className="nav" aria-label="Main">
        {(Object.keys(ROUTES) as Route[]).map((r) => (
          <a key={r} href={`#/${r}`} aria-current={route === r ? "page" : undefined}>
            <svg className="sv-nav-icon" viewBox="0 0 24 24"><path d={ICONS[r]} /></svg>
            {ROUTES[r].nav}
          </a>
        ))}
      </nav>
      <div className="sp" />
      {install && (
        <button id="install" onClick={async () => { await install.prompt(); await install.userChoice; setInstall(null); }}>
          Install as app
        </button>
      )}
      {status === null ? dot("", "Checking server") : (
        <>
          {status.read_only && dot("no", "Read-only demo")}
          {!status.read_only && dot(status.key_set ? "ok" : "bad", status.key_set ? "Groq key found" : "No Groq key")}
          {!status.read_only && dot(status.docker ? "ok" : "no", status.docker ? "Docker available" : "Docker not available")}
        </>
      )}
    </aside>
  );
}
