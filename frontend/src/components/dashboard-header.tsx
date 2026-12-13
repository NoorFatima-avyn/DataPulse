import { ThemeToggle } from "@/components/theme-toggle";

export function DashboardHeader() {
  return (
    <header className="topbar">
      <div className="brand-lockup">
        <div className="brand-mark" aria-hidden="true">
          DP
        </div>
        <div>
          <p className="brand-name">DataPulse</p>
          <p className="brand-subtitle">Dataset health &amp; change impact</p>
        </div>
      </div>
      <ThemeToggle />
    </header>
  );
}
