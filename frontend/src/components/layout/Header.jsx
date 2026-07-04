import { useLocation } from 'react-router-dom';
import { Activity } from 'lucide-react';
import { usePipelineStore } from '../../store/pipelineStore';

const PAGE_TITLES = {
  '/': 'Dashboard',
  '/graph': 'Graph Explorer',
  '/investigate': 'Investigation Workspace',
  '/review': 'HITL Review',
  '/query': 'NL2Cypher Query Console',
  '/settings': 'Settings',
};

export default function Header() {
  const { pathname } = useLocation();
  const status = usePipelineStore((s) => s.status);
  const threadId = usePipelineStore((s) => s.threadId);
  const title = PAGE_TITLES[pathname] || 'ACSRF';

  const statusColors = {
    idle: 'text-slate-500',
    running: 'text-[var(--color-primary)]',
    paused: 'text-[var(--color-warning)]',
    complete: 'text-[var(--color-success)]',
    error: 'text-[var(--color-critical)]',
    reconnecting: 'text-[var(--color-warning)]',
  };

  return (
    <header className="h-14 bg-[var(--color-bg-panel)]/80 backdrop-blur-sm border-b border-[var(--color-border)] flex items-center justify-between px-6 sticky top-0 z-40">
      <h2 className="text-base font-semibold text-white">{title}</h2>

      {/* Pipeline status indicator (global, always visible) */}
      {status !== 'idle' && (
        <div className={`flex items-center gap-2 text-sm ${statusColors[status] || 'text-slate-400'}`}>
          <Activity size={14} className={status === 'running' ? 'animate-pulse' : ''} />
          <span className="capitalize">{status}</span>
          {threadId && (
            <span className="text-xs text-slate-500 font-mono">({threadId})</span>
          )}
        </div>
      )}
    </header>
  );
}
