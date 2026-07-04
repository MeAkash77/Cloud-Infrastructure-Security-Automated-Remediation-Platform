import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Network,
  Search,
  ShieldCheck,
  Terminal,
  Settings,
  History,
  FileCode,
} from 'lucide-react';
import { usePipelineStore } from '../../store/pipelineStore';

const NAV_ITEMS = [
  { to: '/', icon: LayoutDashboard, label: 'Dashboard' },
  { to: '/graph', icon: Network, label: 'Graph Explorer' },
  { to: '/investigate', icon: Search, label: 'Investigate' },
  { to: '/review', icon: ShieldCheck, label: 'Review' },
  { to: '/remediation', icon: FileCode, label: 'Remediation' },
  { to: '/query', icon: Terminal, label: 'NL2Cypher' },
  { to: '/history', icon: History, label: 'Run History' },
  { to: '/settings', icon: Settings, label: 'Settings' },
];

export default function Sidebar() {
  const status = usePipelineStore((s) => s.status);

  return (
    <aside className="fixed left-0 top-0 bottom-0 w-[220px] bg-[var(--color-bg-panel)] border-r border-[var(--color-border)] flex flex-col z-50">
      {/* Logo */}
      <div className="px-5 py-5 border-b border-[var(--color-border)]">
        <h1 className="text-lg font-bold tracking-tight text-white">
          <span className="text-[var(--color-primary)]">ACSRF</span>{' '}
          <span className="text-sm font-normal text-slate-400">Dashboard</span>
        </h1>
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors duration-150 ${
                isActive
                  ? 'bg-[var(--color-primary)]/15 text-[var(--color-primary)]'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              }`
            }
          >
            <Icon size={18} />
            <span>{label}</span>
            {/* Pipeline running indicator on Investigate tab */}
            {to === '/investigate' && status === 'running' && (
              <span className="ml-auto w-2 h-2 rounded-full bg-[var(--color-primary)] animate-pulse-glow" />
            )}
          </NavLink>
        ))}
      </nav>

      {/* Footer */}
      <div className="px-5 py-4 border-t border-[var(--color-border)] text-xs text-slate-500">
        ACSRF v0.1.0
      </div>
    </aside>
  );
}
