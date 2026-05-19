import type { Metadata } from "next";
import "./globals.css";
import { SocketProvider } from "@/components/SocketProvider";
import { NotificationBell } from "@/components/NotificationBell";
import { RouterInitializer } from "@/components/RouterInitializer";

export const metadata: Metadata = {
  title: "Data Sync AI — COA & Account Mapping Platform",
  description: "Enterprise AI-powered Chart of Accounts management and semantic account mapping between LCOA and GCOA systems",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet" />
      </head>
      <body className="antialiased">
        <SocketProvider />
        <RouterInitializer />
        <div className="flex h-screen overflow-hidden">
          {/* Sidebar */}
          <Sidebar />
          {/* Main Content */}
          <div className="flex-1 flex flex-col min-w-0">
            <Topbar />
            <main className="flex-1 overflow-auto p-6 gradient-mesh">
              {children}
            </main>
          </div>
        </div>
      </body>
    </html>
  );
}

/* ============================================================
   Sidebar Component
   ============================================================ */
function Sidebar() {
  return (
    <aside className="w-[260px] bg-surface flex flex-col border-r border-border shrink-0">
      {/* Logo */}
      <div className="h-14 flex items-center gap-3 px-5 border-b border-border">
        <div className="w-8 h-8 rounded-lg bg-primary/20 flex items-center justify-center">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-primary">
            <path d="M12 2L2 7l10 5 10-5-10-5z" /><path d="M2 17l10 5 10-5" /><path d="M2 12l10 5 10-5" />
          </svg>
        </div>
        <div>
          <h1 className="text-sm font-semibold text-text-primary">Data Sync AI</h1>
          <p className="text-[10px] text-text-muted">Enterprise Platform</p>
        </div>
      </div>

      {/* User Info */}
      <div className="px-5 py-4 border-b border-border">
        <p className="text-xs text-text-muted">Welcome back,</p>
        <p className="text-sm font-medium text-text-primary">Upasana Bhaumik</p>
        <p className="text-[10px] text-text-muted">user</p>
      </div>

      {/* Navigation */}
      <nav className="flex-1 py-4 px-3 space-y-1 overflow-y-auto">
        <NavSection title="Data Mapping">
          <NavItem href="/account-mapping" icon={LinkIcon} label="Account Matching" />
          <NavItem href="/mapping-history" icon={ClockIcon} label="Mapping History" />
        </NavSection>
        <NavSection title="Master Data Management">
          <NavItem href="/chart-of-accounts" icon={GridIcon} label="Chart of Accounts" />
          <NavItem href="/history" icon={HistoryIcon} label="Version History" />
        </NavSection>
      </nav>

      {/* Footer */}
      <div className="px-5 py-3 border-t border-border">
        <p className="text-[10px] text-text-muted">v1.0.0 • AI Powered</p>
      </div>
    </aside>
  );
}

function NavSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mb-4">
      <p className="text-[10px] font-semibold uppercase tracking-wider text-text-muted px-3 mb-2">{title}</p>
      {children}
    </div>
  );
}

function NavItem({ href, icon: Icon, label, badge }: { href: string; icon: React.FC<any>; label: string; badge?: string }) {
  return (
    <a
      href={href}
      className="flex items-center gap-3 px-3 py-2 rounded-lg text-sm text-text-secondary hover:text-text-primary hover:bg-surface-secondary transition-colors"
    >
      <Icon className="w-4 h-4" />
      <span className="flex-1">{label}</span>
      {badge && (
        <span className="w-4 h-4 rounded-full bg-warning text-[9px] font-bold text-black flex items-center justify-center shrink-0">
          {badge}
        </span>
      )}
    </a>
  );
}

/* ============================================================
   Topbar Component
   ============================================================ */
function Topbar() {
  return (
    <header className="h-14 bg-surface border-b border-border flex items-center justify-between px-6 shrink-0">
      {/* Workspace Badge */}
      <div className="flex items-center gap-3">
        <div className="px-3 py-1 rounded-md bg-warning/20 text-warning text-xs font-semibold flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-sm bg-warning" />
          BTE
        </div>
      </div>

      {/* Search */}
      <div className="flex-1 max-w-md mx-8">
        <div className="relative">
          <SearchIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-text-muted" />
          <input
            type="text"
            placeholder="Search anything..."
            className="w-full bg-surface-secondary border border-border rounded-lg pl-10 pr-4 py-2 text-sm text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary transition-colors"
          />
        </div>
      </div>

      {/* Right actions */}
      <div className="flex items-center gap-3">
        <NotificationBell />
        <div className="w-8 h-8 rounded-full bg-primary/20 flex items-center justify-center text-primary text-xs font-semibold">
          UB
        </div>
      </div>
    </header>
  );
}

/* ============================================================
   Icon Components
   ============================================================ */
function SearchIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg {...props} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="11" cy="11" r="8" /><path d="m21 21-4.3-4.3" />
    </svg>
  );
}

function LinkIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg {...props} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M15 7h3a5 5 0 0 1 0 10h-3m-6 0H6A5 5 0 0 1 6 7h3" /><line x1="8" y1="12" x2="16" y2="12" />
    </svg>
  );
}

function GridIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg {...props} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="3" width="7" height="7" /><rect x="14" y="3" width="7" height="7" /><rect x="14" y="14" width="7" height="7" /><rect x="3" y="14" width="7" height="7" />
    </svg>
  );
}

function HistoryIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg {...props} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 3v5h5"/><path d="M3.05 13A9 9 0 1 0 6 5.3L3 8"/><path d="M12 7v5l4 2"/>
    </svg>
  );
}

function ClockIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg {...props} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>
    </svg>
  );
}
