import { useState, useEffect, useCallback } from 'react';
import { Search, ArrowUpDown, Loader2, Route, AlertCircle } from 'lucide-react';
import { searchGraphNodes, findShortestPath } from '../api/client';

const NODE_COLORS = {
  Account: '#95a5a6',
  IAMUser: '#3498db',
  IAMRole: '#e67e22',
  IAMPolicy: '#9b59b6',
  EC2Instance: '#2ecc71',
  SecurityGroup: '#f1c40f',
  S3Bucket: '#1abc9c',
  Secret: '#e91e63',
  Internet: '#e74c3c',
};

function NodeSearchInput({ label, value, onChange, placeholder }) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const [searching, setSearching] = useState(false);

  // Debounced search
  useEffect(() => {
    if (query.length < 2) { setResults([]); return; }
    const timer = setTimeout(async () => {
      setSearching(true);
      try {
        const data = await searchGraphNodes(query);
        setResults(data || []);
      } catch { setResults([]); }
      setSearching(false);
    }, 300);
    return () => clearTimeout(timer);
  }, [query]);

  const handleSelect = (node) => {
    onChange(node);
    setQuery('');
    setResults([]);
    setOpen(false);
  };

  return (
    <div className="relative">
      <label className="block text-xs text-slate-500 mb-1">{label}</label>
      {value ? (
        <div className="flex items-center gap-2 px-3 py-2 bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg">
          <span
            className="w-2.5 h-2.5 rounded-full flex-shrink-0"
            style={{ backgroundColor: NODE_COLORS[value.label] || '#666' }}
          />
          <span className="text-sm text-white truncate flex-1">{value.display}</span>
          <button
            onClick={() => onChange(null)}
            className="text-slate-500 hover:text-white text-xs cursor-pointer"
          >×</button>
        </div>
      ) : (
        <div className="relative">
          <input
            type="text"
            value={query}
            onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
            onFocus={() => results.length > 0 && setOpen(true)}
            placeholder={placeholder}
            className="w-full px-3 py-2 bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg text-sm text-white placeholder:text-slate-600 focus:outline-none focus:border-[var(--color-primary)] transition-colors"
          />
          {searching && (
            <Loader2 size={14} className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 animate-spin" />
          )}
        </div>
      )}

      {/* Dropdown */}
      {open && results.length > 0 && !value && (
        <div className="absolute z-50 w-full mt-1 bg-[var(--color-bg-panel)] border border-[var(--color-border)] rounded-lg shadow-lg max-h-48 overflow-y-auto">
          {results.map((node, i) => (
            <button
              key={i}
              onClick={() => handleSelect(node)}
              className="w-full flex items-center gap-2 px-3 py-2 text-left hover:bg-white/5 transition-colors cursor-pointer"
            >
              <span
                className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                style={{ backgroundColor: NODE_COLORS[node.label] || '#666' }}
              />
              <div className="flex-1 min-w-0">
                <span className="text-xs text-slate-500">{node.label}</span>
                <p className="text-sm text-white truncate">{node.display}</p>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function PathFinder({ onPathFound, isLoading: parentLoading }) {
  const [source, setSource] = useState(null);
  const [target, setTarget] = useState(null);
  const [maxDepth, setMaxDepth] = useState(5);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  const handleSwap = () => {
    const tmp = source;
    setSource(target);
    setTarget(tmp);
    setResult(null);
    setError('');
  };

  const handleFind = useCallback(async () => {
    if (!source || !target) return;
    setLoading(true);
    setError('');
    setResult(null);
    try {
      const data = await findShortestPath(source.id, target.id, maxDepth);
      setResult(data);
      if (data.found && (data.nodes?.length > 0 || data.edges?.length > 0)) {
        onPathFound({
          question: `Shortest path: ${source.display} → ${target.display}`,
          cypher: data.cypher,
          nodes: data.nodes,
          edges: data.edges,
        });
      }
    } catch (err) {
      setError(err?.response?.data?.detail || 'Path finding failed.');
    }
    setLoading(false);
  }, [source, target, maxDepth, onPathFound]);

  const canFind = source && target && !loading && !parentLoading;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 mb-1">
        <Route size={16} className="text-cyan-400" />
        <h3 className="text-sm font-semibold text-white">Path Finder</h3>
      </div>

      {/* Source */}
      <NodeSearchInput
        label="Source Node"
        value={source}
        onChange={setSource}
        placeholder="Search for source..."
      />

      {/* Swap */}
      <div className="flex justify-center">
        <button
          onClick={handleSwap}
          disabled={!source && !target}
          className="p-1.5 rounded-lg bg-white/5 text-slate-400 hover:bg-white/10 hover:text-white transition-colors disabled:opacity-30 cursor-pointer"
          title="Swap source ↔ target"
        >
          <ArrowUpDown size={14} />
        </button>
      </div>

      {/* Target */}
      <NodeSearchInput
        label="Target Node"
        value={target}
        onChange={setTarget}
        placeholder="Search for target..."
      />

      {/* Depth slider */}
      <div>
        <label className="flex items-center justify-between text-xs text-slate-500 mb-1">
          <span>Max Depth</span>
          <span className="text-white font-mono">{maxDepth}</span>
        </label>
        <input
          type="range"
          min={2}
          max={6}
          value={maxDepth}
          onChange={(e) => setMaxDepth(Number(e.target.value))}
          className="w-full accent-cyan-500"
        />
      </div>

      {/* Find button */}
      <button
        onClick={handleFind}
        disabled={!canFind}
        className="w-full flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium rounded-lg bg-cyan-500/15 text-cyan-400 hover:bg-cyan-500/25 transition-colors disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
      >
        {loading ? (
          <><Loader2 size={14} className="animate-spin" /> Searching...</>
        ) : (
          <><Search size={14} /> Find Shortest Path</>
        )}
      </button>

      {/* Result */}
      {result && (
        <div className={`rounded-lg p-3 text-sm ${
          result.found
            ? 'bg-[var(--color-success)]/10 border border-[var(--color-success)]/30 text-[var(--color-success)]'
            : 'bg-[var(--color-warning)]/10 border border-[var(--color-warning)]/30 text-[var(--color-warning)]'
        }`}>
          {result.found
            ? `✅ ${result.message}`
            : '❌ No path exists between these nodes.'}
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="flex items-start gap-2 rounded-lg p-3 text-xs bg-[var(--color-critical)]/10 border border-[var(--color-critical)]/30 text-[var(--color-critical)]">
          <AlertCircle size={14} className="flex-shrink-0 mt-0.5" />
          {error}
        </div>
      )}
    </div>
  );
}
