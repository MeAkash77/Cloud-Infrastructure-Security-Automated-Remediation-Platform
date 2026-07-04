import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { fetchPipelineHistory, fetchHistoricPipeline, clearPipelineHistory } from '../api/client';
import { History as HistoryIcon, Search, AlertTriangle, CheckCircle, Clock, ChevronRight, Activity, ArrowRight, ShieldAlert, Cpu, Trash2 } from 'lucide-react';

export default function History() {
  const navigate = useNavigate();
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selectedRun, setSelectedRun] = useState(null);
  const [runDetails, setRunDetails] = useState(null);
  const [loadingDetails, setLoadingDetails] = useState(false);

  useEffect(() => {
    loadHistory();
  }, []);

  const loadHistory = async () => {
    try {
      setLoading(true);
      const data = await fetchPipelineHistory();
      setHistory(data.history || []);
      setError(null);
    } catch (err) {
      console.error('Failed to load history:', err);
      setError('Failed to load pipeline history. The orchestrator database may not be accessible.');
    } finally {
      setLoading(false);
    }
  };

  const handleSelectRun = async (threadId) => {
    if (selectedRun === threadId) return;
    
    setSelectedRun(threadId);
    setLoadingDetails(true);
    setRunDetails(null);
    
    try {
      const details = await fetchHistoricPipeline(threadId);
      setRunDetails(details);
    } catch (err) {
      console.error('Failed to load details for run:', err);
    } finally {
      setLoadingDetails(false);
    }
  };

  const handleInvestigateDetails = () => {
    if (!runDetails) return;
    
    // Navigate to Investigate page, trying to reconnect to this thread
    // The Investigate backend can't fully "resume" a finished thread seamlessly in the UI yet,
    // but we can pass the findings and state to display them.
    navigate('/', { 
      state: { 
        historicThreadId: runDetails.thread_id,
        findings: runDetails.findings,
        auditLog: runDetails.audit_log,
        isComplete: runDetails.is_complete
      } 
    });
  };

  const handleClearHistory = async () => {
    if (!window.confirm("Are you sure you want to delete all run history?")) return;
    setLoading(true);
    setError(null);
    let clearErrorMessage = null;
    
    // Fire the delete — even if it errors/times out, the backend may
    // have already committed the deletion. So we always re-fetch after.
    try {
      await clearPipelineHistory();
    } catch (err) {
      console.warn('Clear request error (may still have succeeded):', err);
      clearErrorMessage = err?.response?.data?.detail || err?.message || 'Failed to clear pipeline history.';
    }

    // Always re-fetch to see the real state of the DB
    try {
      const data = await fetchPipelineHistory();
      const remaining = data.history || [];
      setHistory(remaining);
      if (remaining.length === 0) {
        // Clear succeeded — reset everything
        setSelectedRun(null);
        setRunDetails(null);
        setError(null);
      } else {
        // Data still present — the clear genuinely failed
        setError(clearErrorMessage || 'Failed to clear pipeline history. Some runs may still be locked by an active pipeline.');
      }
    } catch {
      // If even the re-fetch fails, just clear the list optimistically
      setHistory([]);
      setSelectedRun(null);
      setRunDetails(null);
    } finally {
      setLoading(false);
    }
  };

  // Helper to get time from checkpoint_id (best effort, assuming uuid v1 or standard timestamp prefix)
  const formatTime = (checkpointId) => {
    // SqliteSaver checkpoint_id is usually a uuid. This is a rough fallback if we don't have real timestamps.
    // If your backend adds real timestamps later, use them instead.
    return "Prior Run"; 
  };

  return (
    <div className="flex gap-4 h-[calc(100vh-8rem)]">
      {/* Sidebar: History List */}
      <div className="w-[380px] bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl flex flex-col overflow-hidden">
        <div className="p-4 border-b border-[var(--color-border)] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-[var(--color-brand)]/10 flex items-center justify-center">
              <HistoryIcon size={18} className="text-[var(--color-brand)]" />
            </div>
            <div>
              <h2 className="text-white font-semibold">Run History</h2>
              <p className="text-xs text-slate-400">{history.length} orchestration pipeline runs</p>
            </div>
          </div>
          {history.length > 0 && (
            <button 
              onClick={handleClearHistory}
              title="Clear all history"
              disabled={loading}
              className={`p-1.5 rounded transition-colors ${
                loading ? 'text-slate-600 cursor-not-allowed' : 'text-slate-400 hover:text-red-400 hover:bg-red-400/10 cursor-pointer'
              }`}
            >
              <Trash2 size={16} />
            </button>
          )}
        </div>
        
        {error && (
          <div className="mx-4 mt-4 p-3 bg-red-500/10 border border-red-500/20 text-red-400 rounded-lg text-xs flex justify-between items-center animate-fade-in shrink-0">
            <span>{error}</span>
            <button 
              onClick={() => setError(null)}
              className="ml-2 hover:text-white transition-colors cursor-pointer text-sm font-bold"
            >
              ×
            </button>
          </div>
        )}
        
        <div className="flex-1 overflow-y-auto p-2">
          {loading && history.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-48 space-y-4">
              <div className="w-8 h-8 border-4 border-[var(--color-brand)] border-t-transparent rounded-full animate-spin" />
              <p className="text-sm text-slate-400">Loading history...</p>
            </div>
          ) : history.length === 0 ? (
            <div className="flex flex-col items-center justify-center p-8 text-center h-48">
              <div className="w-12 h-12 bg-[var(--color-bg-deep)] rounded-full flex items-center justify-center mb-3">
                <Search size={24} className="text-slate-500" />
              </div>
              <h3 className="text-slate-300 font-medium mb-1">No Past Runs</h3>
              <p className="text-xs text-slate-500">Run an investigation to see history here.</p>
            </div>
          ) : (
            <div className="space-y-1">
              {history.map((run) => (
                <button
                  key={run.thread_id}
                  onClick={() => handleSelectRun(run.thread_id)}
                  className={`w-full text-left p-3 rounded-xl transition-all border outline-none cursor-pointer ${
                    selectedRun === run.thread_id
                      ? 'bg-[var(--color-bg-deep)] border-[var(--color-brand)]/50 shadow-sm'
                      : 'bg-transparent border-transparent hover:bg-white/5 hover:border-white/10'
                  }`}
                >
                  <div className="flex justify-between items-start mb-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm text-slate-200">{run.thread_id}</span>
                      {run.current_phase === 'cancelled' ? (
                        <span className="flex items-center gap-1 text-[10px] font-medium text-rose-400 bg-rose-400/10 px-1.5 py-0.5 rounded">
                          <AlertTriangle size={10} /> Cancelled
                        </span>
                      ) : run.is_complete ? (
                        <span className="flex items-center gap-1 text-[10px] font-medium text-emerald-400 bg-emerald-400/10 px-1.5 py-0.5 rounded">
                          <CheckCircle size={10} /> Done
                        </span>
                      ) : (
                        <span className="flex items-center gap-1 text-[10px] font-medium text-amber-400 bg-amber-400/10 px-1.5 py-0.5 rounded">
                          <Activity size={10} /> Paused
                        </span>
                      )}
                    </div>
                  </div>
                  
                  <div className="flex items-center gap-4 text-xs text-slate-400">
                    <span className="flex items-center gap-1">
                      <ShieldAlert size={12} className={run.findings_count > 0 ? "text-red-400" : ""} /> 
                      {run.findings_count} findings
                    </span>
                    <span className="flex items-center gap-1">
                      <Cpu size={12} /> {run.loop_count} loops
                    </span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Main Panel: Run Details */}
      <div className="flex-1 bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl relative overflow-hidden flex flex-col">
        {!selectedRun ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center p-8">
             <div className="w-16 h-16 bg-[var(--color-bg-deep)] rounded-full flex items-center justify-center mb-4 border border-[var(--color-border)]">
              <HistoryIcon size={32} className="text-slate-500" />
            </div>
            <h3 className="text-lg text-slate-300 font-medium mb-2">Select a Pipeline Run</h3>
            <p className="text-sm text-slate-500 max-w-sm">
              Choose an orchestraion thread from the sidebar to view its final state, findings, and audit logs.
            </p>
          </div>
        ) : loadingDetails ? (
           <div className="flex flex-col flex-1 items-center justify-center space-y-4">
              <div className="w-8 h-8 border-4 border-[var(--color-brand)] border-t-transparent rounded-full animate-spin" />
              <p className="text-sm text-slate-400">Loading thread state...</p>
            </div>
        ) : runDetails ? (
          <>
            <div className="p-6 border-b border-[var(--color-border)] shrink-0 bg-[var(--color-bg-deep)]/50">
              <div className="flex justify-between items-start mb-4">
                <div>
                  <div className="flex items-center gap-3 mb-1">
                    <h2 className="text-xl font-bold font-mono text-white">{runDetails.thread_id}</h2>
                    {runDetails.current_phase === 'cancelled' ? (
                        <span className="text-xs font-semibold px-2 py-1 rounded bg-rose-500/10 text-rose-500 border border-rose-500/20">
                          Cancelled
                        </span>
                      ) : runDetails.is_complete ? (
                        <span className="text-xs font-semibold px-2 py-1 rounded bg-emerald-500/10 text-emerald-500 border border-emerald-500/20">
                          Complete
                        </span>
                      ) : (
                        <span className="text-xs font-semibold px-2 py-1 rounded bg-amber-500/10 text-amber-500 border border-amber-500/20">
                          Paused / Incomplete
                        </span>
                      )}
                  </div>
                  <p className="text-sm text-slate-400 flex items-center gap-2">
                     <span className="text-white">Phase: <span className="text-[var(--color-brand)] font-medium capitalize">{runDetails.current_phase || 'Unknown'}</span></span>
                  </p>
                </div>
                <button
                  onClick={handleInvestigateDetails}
                  className="flex items-center gap-2 px-4 py-2 bg-[var(--color-brand)] hover:bg-[var(--color-brand-hover)] text-white text-sm font-medium rounded-lg transition-colors shadow-lg shadow-[var(--color-brand)]/20 cursor-pointer"
                >
                  View Details in Dashboard <ArrowRight size={16} />
                </button>
              </div>
              
              <div className="flex gap-6 mt-6">
                <div className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-lg p-3 w-32 text-center">
                  <div className="text-3xl font-light text-white mb-1">{runDetails.findings?.length || 0}</div>
                  <div className="text-xs font-medium text-slate-400 uppercase tracking-widest">Findings</div>
                </div>
                <div className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-lg p-3 w-32 text-center">
                  <div className="text-3xl font-light text-white mb-1">{runDetails.loop_count}</div>
                  <div className="text-xs font-medium text-slate-400 uppercase tracking-widest">Loops</div>
                </div>
                <div className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-lg p-3 w-32 text-center">
                  <div className="text-3xl font-light text-white mb-1">{runDetails.errors?.length || 0}</div>
                  <div className="text-xs font-medium text-slate-400 uppercase tracking-widest">Errors</div>
                </div>
                <div className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-lg p-3 w-32 text-center">
                  <div className="text-3xl font-light text-white mb-1">{runDetails.audit_log?.length || 0}</div>
                  <div className="text-xs font-medium text-slate-400 uppercase tracking-widest">Log Events</div>
                </div>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-6 space-y-6">
               
              {/* Findings Section */}
               <section>
                 <h3 className="text-sm font-semibold text-slate-300 uppercase tracking-wider mb-4 border-b border-[var(--color-border)] pb-2">Findings</h3>
                 {runDetails.findings && runDetails.findings.length > 0 ? (
                   <div className="grid gap-3">
                     {runDetails.findings.map((f, i) => (
                       <div key={i} className="bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg p-4">
                         <div className="flex justify-between items-start mb-2">
                           <h4 className="text-white font-medium">{f.title || `Finding #${f.id}`}</h4>
                           <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded border ${
                              (f.severity || '').toUpperCase() === 'CRITICAL' ? 'bg-red-500/10 text-red-500 border-red-500/20' :
                              (f.severity || '').toUpperCase() === 'HIGH' ? 'bg-orange-500/10 text-orange-500 border-orange-500/20' :
                              (f.severity || '').toUpperCase() === 'MEDIUM' ? 'bg-yellow-500/10 text-yellow-500 border-yellow-500/20' :
                              'bg-blue-500/10 text-blue-500 border-blue-500/20'
                            }`}>
                              {f.severity || 'UNKNOWN'}
                            </span>
                         </div>
                         <p className="text-sm text-slate-400">{f.description}</p>
                       </div>
                     ))}
                   </div>
                 ) : (
                   <div className="text-sm text-slate-500 italic">No findings reported in this thread.</div>
                 )}
               </section>

               {/* Audit Log Section */}
               <section>
                 <h3 className="text-sm font-semibold text-slate-300 uppercase tracking-wider mb-4 border-b border-[var(--color-border)] pb-2">Audit Log Snippet</h3>
                 {runDetails.audit_log && runDetails.audit_log.length > 0 ? (
                    <div className="space-y-3 pl-4 border-l-2 border-[var(--color-border)]">
                      {runDetails.audit_log.slice(-10).map((log, i) => (
                        <div key={i} className="relative">
                          <div className="absolute -left-[21px] top-1.5 w-2 h-2 rounded-full bg-[var(--color-brand)]" />
                          <div className="text-xs font-mono text-slate-500 mb-1">{log.timestamp}</div>
                          <div className="text-sm text-slate-300 bg-[var(--color-bg-deep)] rounded p-2 border border-[var(--color-border)]">
                            <span className="font-semibold text-[var(--color-brand)]">[{log.source}]</span> {log.action}
                            {log.details && (
                              <pre className="mt-2 text-[10px] text-slate-500 overflow-x-auto">
                                {typeof log.details === 'object' ? JSON.stringify(log.details, null, 2) : log.details}
                              </pre>
                            )}
                          </div>
                        </div>
                      ))}
                      {runDetails.audit_log.length > 10 && (
                        <div className="text-xs text-slate-500 italic pt-2">... and {runDetails.audit_log.length - 10} more events</div>
                      )}
                    </div>
                 ) : (
                   <div className="text-sm text-slate-500 italic">No audit log available for this thread.</div>
                 )}
               </section>
            </div>
          </>
        ) : (
          <div className="flex-1 flex flex-col items-center justify-center p-8 text-center">
            <AlertTriangle size={32} className="text-red-400 mb-4" />
            <h3 className="text-lg text-white font-medium mb-1">Failed to Load</h3>
            <p className="text-sm text-slate-400">Could not retrieve details for this pipeline run.</p>
          </div>
        )}
      </div>
    </div>
  );
}
