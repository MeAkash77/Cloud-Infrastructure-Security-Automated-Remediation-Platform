import { useEffect, useState } from 'react';
import {
  Database, Cloud, Brain, AlertTriangle,
  Shield, Network, RefreshCw, Activity,
} from 'lucide-react';
import { fetchHealth, fetchGraphSummary, fetchFindings, runEnumeration } from '../api/client';
import { usePipelineStore } from '../store/pipelineStore';

function StatCard({ icon: Icon, label, value, color = 'text-white', loading }) {
  return (
    <div className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5 animate-fade-in">
      <div className="flex items-center gap-3 mb-3">
        <div className={`p-2 rounded-lg bg-white/5 ${color}`}>
          <Icon size={18} />
        </div>
        <span className="text-sm text-slate-400">{label}</span>
      </div>
      <p className="text-2xl font-bold text-white">
        {loading ? <span className="text-slate-500 animate-pulse">…</span> : value}
      </p>
    </div>
  );
}

function ServiceBadge({ name, status, detail }) {
  const colors = {
    ok: 'bg-[var(--color-success)]/15 text-[var(--color-success)] border-[var(--color-success)]/30',
    error: 'bg-[var(--color-critical)]/15 text-[var(--color-critical)] border-[var(--color-critical)]/30',
  };
  return (
    <div className={`flex items-center justify-between px-4 py-3 rounded-lg border ${colors[status] || colors.error}`}>
      <span className="font-medium text-sm">{name}</span>
      <span className="text-xs capitalize">{status}{detail ? ` — ${detail}` : ''}</span>
    </div>
  );
}

export default function Dashboard() {
  const [health, setHealth] = useState(null);
  const [summary, setSummary] = useState(null);
  const [findings, setFindings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [enumLoading, setEnumLoading] = useState(false);
  const pipelineStatus = usePipelineStore((s) => s.status);

  const loadData = (isInitial = false) => {
    if (isInitial) setLoading(true);
    Promise.allSettled([
      fetchHealth(),
      fetchGraphSummary(),
      fetchFindings(),
    ]).then(([h, s, f]) => {
      if (h.status === 'fulfilled') setHealth(h.value);
      if (s.status === 'fulfilled') setSummary(s.value);
      if (f.status === 'fulfilled') setFindings(f.value);
      if (isInitial) setLoading(false);
    });
  };

  useEffect(() => {
    loadData(true);

    // Keep dashboard values fresh while user stays on this page.
    const id = setInterval(() => loadData(false), 8000);
    return () => clearInterval(id);
  }, []);

  const handleEnum = async () => {
    setEnumLoading(true);
    try {
      await runEnumeration();
      loadData(false);
    } catch (err) {
      console.error('Enumeration failed:', err);
    } finally {
      setEnumLoading(false);
    }
  };

  const totalNodes = summary
    ? Object.values(summary.node_counts || {}).reduce((a, b) => a + b, 0)
    : 0;
  const totalRels = summary
    ? Object.values(summary.relationship_counts || {}).reduce((a, b) => a + b, 0)
    : 0;
  const criticalFindings = findings.filter(f => f.severity === 'CRITICAL' || f.severity === 'HIGH').length;

  return (
    <div className="space-y-6">
      {/* Service health */}
      <section>
        <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-3">Service Health</h3>
        <div className="grid grid-cols-3 gap-3">
          {health ? (
            <>
              <ServiceBadge name="Neo4j" status={health.neo4j?.status} detail={health.neo4j?.detail} />
              <ServiceBadge name="LLM" status={health.llm?.status} detail={health.llm?.detail} />
              <ServiceBadge name="AWS" status={health.aws?.status} detail={health.aws?.detail} />
            </>
          ) : (
            <div className="col-span-3 text-sm text-slate-500">Loading health checks…</div>
          )}
        </div>
      </section>

      {/* Stats grid */}
      <section>
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider">Security Posture</h3>
          <button
            onClick={handleEnum}
            disabled={enumLoading}
            className="flex items-center gap-2 px-3 py-1.5 text-xs font-medium rounded-lg bg-[var(--color-primary)]/15 text-[var(--color-primary)] hover:bg-[var(--color-primary)]/25 transition-colors disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw size={14} className={enumLoading ? 'animate-spin' : ''} />
            {enumLoading ? 'Syncing…' : 'Sync AWS Environment'}
          </button>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <StatCard icon={Database} label="Total Nodes" value={totalNodes} loading={loading} />
          <StatCard icon={Network} label="Relationships" value={totalRels} loading={loading} />
          <StatCard icon={Shield} label="Privileged Roles" value={summary?.privileged_roles?.length || 0} color="text-[var(--color-warning)]" loading={loading} />
          <StatCard icon={AlertTriangle} label="Internet-Exposed SGs" value={summary?.internet_exposed_sgs?.length || 0} color="text-[var(--color-critical)]" loading={loading} />
          <StatCard icon={Cloud} label="Public S3 Buckets" value={summary?.public_s3_buckets?.length || 0} color="text-[var(--color-critical)]" loading={loading} />
        </div>
      </section>

      {/* Findings summary */}
      <section>
        <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-3">Findings</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <StatCard icon={AlertTriangle} label="Critical/High" value={criticalFindings} color="text-[var(--color-critical)]" loading={loading} />
          <StatCard icon={Shield} label="Total Findings" value={findings.length} loading={loading} />
          <StatCard icon={Activity} label="Pipeline Status" value={pipelineStatus} color="text-[var(--color-primary)]" loading={false} />
          <StatCard icon={Cloud} label="AWS Account" value={health?.aws?.detail?.replace('account ', '') || '—'} loading={loading} />
        </div>
      </section>

      {/* S3 Posture */}
      {summary && (
        <section>
          <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-3">S3 Posture</h3>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
            <StatCard icon={Database} label="Total Buckets" value={summary.s3_total_buckets} loading={loading} />
            <StatCard icon={Cloud} label="Publicly Readable" value={summary.s3_publicly_readable} color="text-[var(--color-critical)]" loading={loading} />
            <StatCard icon={Cloud} label="Publicly Writable" value={summary.s3_publicly_writable} color="text-[var(--color-critical)]" loading={loading} />
            <StatCard icon={Shield} label="Encryption Enabled" value={summary.s3_encryption_enabled} color="text-[var(--color-success)]" loading={loading} />
            <StatCard icon={Shield} label="Versioning Enabled" value={summary.s3_versioning_enabled} color="text-[var(--color-success)]" loading={loading} />
          </div>
        </section>
      )}

      {/* Node breakdown */}
      {summary && (
        <section>
          <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-3">Graph Node Breakdown</h3>
          <div className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
            <div className="grid grid-cols-3 md:grid-cols-5 gap-3">
              {Object.entries(summary.node_counts || {}).map(([label, count]) => (
                <div key={label} className="text-center">
                  <p className="text-lg font-bold text-white">{count}</p>
                  <p className="text-xs text-slate-400">{label}</p>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
