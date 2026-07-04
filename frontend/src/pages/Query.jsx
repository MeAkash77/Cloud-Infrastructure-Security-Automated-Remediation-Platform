import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Send, Copy, Check, Network, BarChart3 } from 'lucide-react';
import { runNL2Cypher } from '../api/client';

export default function Query() {
  const [question, setQuestion] = useState('');
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const navigate = useNavigate();

  const SUGGESTED = [
    'Show me all IAM roles with AdministratorAccess',
    'Which EC2 instances are exposed to the internet?',
    'What are the privilege escalation paths?',
    'Show roles that can be assumed by external accounts',
    'List all security groups with 0.0.0.0/0 ingress',
    'Find public S3 buckets',
  ];

  const handleSubmit = async () => {
    if (!question.trim()) return;
    setLoading(true);
    setResult(null);
    try {
      const data = await runNL2Cypher(question);
      setResult(data);
    } catch (err) {
      setResult({ error: err.response?.data?.detail || err.message });
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = () => {
    if (result?.cypher) {
      navigator.clipboard.writeText(result.cypher);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handlePlotGraph = () => {
    navigate('/graph', {
      state: {
        queryGraphData: {
          rows: result.rows,
          cypher: result.cypher,
          question: result.question || question,
          graph_data: result.graph_data,
        },
      },
    });
  };

  return (
    <div className="space-y-6">
      {/* Query input */}
      <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-6">
        <h3 className="text-base font-semibold text-white mb-4">Natural Language Query</h3>
        <div className="flex gap-3">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSubmit()}
            placeholder="Ask a security question in plain English…"
            className="flex-1 px-4 py-2.5 bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg text-sm text-white focus:outline-none focus:border-[var(--color-primary)] transition-colors"
          />
          <button
            onClick={handleSubmit}
            disabled={loading || !question.trim()}
            className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium rounded-lg bg-[var(--color-primary)] text-white hover:bg-[var(--color-primary-dim)] transition-colors disabled:opacity-50 cursor-pointer"
          >
            <Send size={16} /> {loading ? 'Querying…' : 'Run'}
          </button>
        </div>

        {/* Suggestions */}
        <div className="flex flex-wrap gap-2 mt-3">
          {SUGGESTED.map((q) => (
            <button
              key={q}
              onClick={() => setQuestion(q)}
              className="px-3 py-1 text-xs rounded-full bg-white/5 text-slate-400 hover:bg-white/10 hover:text-slate-300 transition-colors cursor-pointer"
            >
              {q}
            </button>
          ))}
        </div>
      </section>

      {/* Error */}
      {result?.error && (
        <div className="bg-[var(--color-critical)]/10 border border-[var(--color-critical)]/30 rounded-xl p-4 text-sm text-[var(--color-critical)]">
          {result.error}
        </div>
      )}

      {/* Generated Cypher */}
      {result?.cypher && (
        <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider">Generated Cypher</h3>
            <div className="flex items-center gap-2">
              <button
                onClick={handleCopy}
                className="flex items-center gap-1.5 px-2 py-1 text-xs text-slate-400 hover:text-white transition-colors cursor-pointer"
              >
                {copied ? <Check size={12} /> : <Copy size={12} />}
                {copied ? 'Copied' : 'Copy'}
              </button>
              {result?.rows && result.rows.length > 0 && (
                <button
                  onClick={handlePlotGraph}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-[var(--color-info)]/15 text-[var(--color-info)] hover:bg-[var(--color-info)]/25 transition-colors cursor-pointer"
                >
                  <Network size={12} /> Plot on Graph
                </button>
              )}
            </div>
          </div>
          <pre className="bg-[var(--color-bg-deep)] rounded-lg p-4 text-sm text-emerald-400 font-mono overflow-x-auto">
            {result.cypher}
          </pre>
        </section>
      )}

      {/* No Results Message */}
      {result?.rows && result.rows.length === 0 && (
        <section className="bg-[var(--color-warning)]/10 border border-[var(--color-warning)]/30 rounded-xl p-5 text-center">
          <p className="text-sm text-[var(--color-warning)] font-medium">No results found for this query.</p>
        </section>
      )}

      {/* Results table */}
      {result?.rows && result.rows.length > 0 && (
        <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider">
              Results ({result.rows.length} rows)
            </h3>
            <button
              onClick={handlePlotGraph}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-[var(--color-primary)] text-white hover:bg-[var(--color-primary-dim)] transition-colors cursor-pointer"
            >
              <BarChart3 size={16} /> Visualize on Graph →
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-[var(--color-border)]">
                  {Object.keys(result.rows[0]).map((key) => (
                    <th key={key} className="text-left px-3 py-2 text-xs text-slate-500 font-medium uppercase">
                      {key}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.rows.slice(0, 50).map((row, idx) => (
                  <tr key={idx} className="border-b border-[var(--color-border)]/50 hover:bg-white/[0.02]">
                    {Object.values(row).map((val, vIdx) => (
                      <td key={vIdx} className="px-3 py-2 text-slate-300 font-mono text-xs max-w-[300px] truncate">
                        {typeof val === 'object' ? JSON.stringify(val) : String(val ?? '')}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Summary */}
      {result?.summary && (
        <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
          <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-3">Security Summary</h3>
          <p className="text-sm text-slate-300 whitespace-pre-wrap leading-relaxed">{result.summary}</p>
        </section>
      )}
    </div>
  );
}
