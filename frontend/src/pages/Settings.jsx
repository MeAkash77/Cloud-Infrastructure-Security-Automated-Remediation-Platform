import { useEffect, useState } from 'react';
import { RefreshCw, Database, CheckCircle, XCircle } from 'lucide-react';
import { fetchHealth, initDatabase, wipeDatabase } from '../api/client';

function HealthCard({ name, icon: Icon, status, detail }) {
  const isOk = status === 'ok';
  return (
    <div className={`bg-[var(--color-bg-card)] border rounded-xl p-5 ${
      isOk ? 'border-[var(--color-success)]/30' : 'border-[var(--color-critical)]/30'
    }`}>
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <Icon size={18} className={isOk ? 'text-[var(--color-success)]' : 'text-[var(--color-critical)]'} />
          <span className="font-medium text-white">{name}</span>
        </div>
        {isOk ? (
          <CheckCircle size={16} className="text-[var(--color-success)]" />
        ) : (
          <XCircle size={16} className="text-[var(--color-critical)]" />
        )}
      </div>
      <p className="text-sm text-slate-400">{detail || (isOk ? 'Connected' : 'Not available')}</p>
    </div>
  );
}

export default function Settings() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [initLoading, setInitLoading] = useState(false);
  const [initResult, setInitResult] = useState(null);

  const checkHealth = () => {
    setLoading(true);
    fetchHealth()
      .then(setHealth)
      .catch(console.error)
      .finally(() => setLoading(false));
  };

  useEffect(() => { checkHealth(); }, []);

  const handleInitDb = async () => {
    setInitLoading(true);
    try {
        await initDatabase();
        setInitResult('success');
    } catch (err) {
        setInitResult('error');
    } finally {
        setInitLoading(false);
        setTimeout(() => setInitResult(null), 3000);
    }
  };

  const handleWipeDb = async () => {
    if (!window.confirm("ARE YOU SURE?\n\nThis will permanently delete ALL nodes and relationships from the Neo4j database. This process cannot be reversed.\n\nType 'OK' to proceed.")) {
      return;
    }
    setInitLoading(true);
    try {
        await wipeDatabase();
        setInitResult('wipe_success');
    } catch (err) {
        setInitResult('wipe_error');
    } finally {
        setInitLoading(false);
        setTimeout(() => setInitResult(null), 4000);
    }
  };

  return (
    <div className="space-y-6 max-w-2xl">
      {/* Health checks */}
      <section>
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider">Service Health</h3>
          <button
            onClick={checkHealth}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-white/5 text-slate-400 hover:bg-white/10 transition-colors cursor-pointer"
          >
            <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
            Refresh
          </button>
        </div>
        {health ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <HealthCard name="Neo4j" icon={Database} status={health.neo4j?.status} detail={health.neo4j?.detail} />
            <HealthCard name="LLM Backend" icon={Database} status={health.llm?.status} detail={health.llm?.detail} />
            <HealthCard name="AWS Credentials" icon={Database} status={health.aws?.status} detail={health.aws?.detail} />
          </div>
        ) : (
          <div className="text-sm text-slate-500 animate-pulse">Checking services…</div>
        )}
      </section>

      {/* Database operations */}
      <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
        <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-4">Database Operations</h3>
        
        <div className="space-y-6">
          {/* Initialize */}
          <div>
            <h4 className="text-sm font-medium text-white mb-1">Initialize Constraints</h4>
            <p className="text-xs text-slate-400 mb-3">
              Create required uniqueness constraints for AWS entities (safe to run multiple times).
            </p>
            <button
              onClick={handleInitDb}
              disabled={initLoading}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-[var(--color-primary)]/15 text-[var(--color-primary)] hover:bg-[var(--color-primary)]/25 transition-colors disabled:opacity-50 cursor-pointer"
            >
              <Database size={14} />
              {initLoading ? 'Processing…' : 'Initialize Constraints'}
            </button>
            {initResult === 'success' && (
              <p className="text-xs text-[var(--color-success)] mt-2">✓ Constraints initialized successfully</p>
            )}
            {initResult === 'error' && (
              <p className="text-xs text-[var(--color-critical)] mt-2">✗ Failed to initialize constraints</p>
            )}
          </div>

          <div className="border-t border-[var(--color-border)] pt-4" />

          {/* Wipe */}
          <div>
            <h4 className="text-sm font-medium text-[var(--color-critical)] mb-1">Danger Zone: Wipe Data</h4>
            <p className="text-xs text-slate-400 mb-3">
              Permanently delete all AWS graphs and findings from Neo4j. This cannot be undone.
            </p>
            <button
              onClick={handleWipeDb}
              disabled={initLoading}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-[var(--color-critical)]/15 text-[var(--color-critical)] hover:bg-[var(--color-critical)]/25 transition-colors disabled:opacity-50 cursor-pointer"
            >
              <Database size={14} />
              {initLoading ? 'Processing…' : 'Wipe Database'}
            </button>
            {initResult === 'wipe_success' && (
              <p className="text-xs text-[var(--color-success)] mt-2">✓ Database wiped successfully. All graph data has been deleted.</p>
            )}
            {initResult === 'wipe_error' && (
              <p className="text-xs text-[var(--color-critical)] mt-2">✗ Failed to wipe database</p>
            )}
          </div>
        </div>
      </section>

      {/* Info */}
      <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
        <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-3">About</h3>
        <div className="space-y-2 text-sm text-slate-400">
          <div className="flex justify-between">
            <span>Version</span>
            <span className="text-white font-mono">0.1.0</span>
          </div>
          <div className="flex justify-between">
            <span>API Docs</span>
            <a href="/docs" target="_blank" className="text-[var(--color-primary)] hover:underline">
              /docs (Swagger UI)
            </a>
          </div>
        </div>
      </section>
    </div>
  );
}
