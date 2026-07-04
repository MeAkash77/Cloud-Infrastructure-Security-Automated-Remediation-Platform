import { useState, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { Play, StopCircle } from 'lucide-react';
import { startPipeline, cancelPipeline, fetchPipelineStatus, resumePipeline } from '../api/client';
import { usePipelineStore } from '../store/pipelineStore';

const PHASE_NAMES = [
  'enumerate', 'ingest', 'summary', 'correlate', 'iam_agent', 'hitl_gate', 'remediate'
];

// Map the backend's "completed" phase strings to what is CURRENTLY running.
function getActivePhaseIndex(rawPhase, isComplete) {
  if (isComplete) return PHASE_NAMES.length; // All done
  if (!rawPhase || rawPhase === 'starting') return 0; // Enumerate
  if (rawPhase === 'enumerate_done') return 1; // Ingest
  if (rawPhase === 'ingest_done') return 2; // Summary
  if (rawPhase === 'graph_summary_done' || rawPhase === 'summary_done') return 3; // Correlate
  
  if (rawPhase === 'correlate_iam_pending') return 4; // Correlate finished and went to IAM
  if (rawPhase === 'correlate_looping') return 3; // Correlate found a finding and looped back to itself
  
  if (rawPhase === 'iam_check_done') return 3; // IAM finished, we bounce back to Correlate
  
  if (rawPhase === 'correlate_done') return 5; // Correlate finished fully, went to hitl
  
  if (rawPhase.includes('hitl') || rawPhase.includes('escalation')) return 5;
  if (rawPhase.includes('remediate')) return 6;

  // Cancelled / resume_requested — stay at correlate stage since that's
  // where the cancel typically fires (during the investigation loop)
  if (rawPhase === 'cancelled' || rawPhase === 'resume_requested') return 3;

  // Error phases — show the phase where the error occurred
  if (rawPhase === 'enumerate_error') return 0;
  if (rawPhase === 'ingest_error') return 1;
  if (rawPhase === 'summary_error') return 2;
  if (rawPhase === 'correlate_error' || rawPhase === 'iam_check_error' || rawPhase === 'iam_agent_error') return 3;

  return 3; // fallback to middle
}

function PhaseTracker({ currentPhase, status }) {
  const isComplete = status === 'complete';
  const isCancelled = status === 'cancelled';
  const isPaused = status === 'paused';
  const activeIdx = getActivePhaseIndex(currentPhase, isComplete);

  return (
    <div className="flex items-center gap-1 overflow-x-auto py-3">
      {PHASE_NAMES.map((phase, idx) => {
        const isCurrent = !isComplete && !isCancelled && !isPaused && idx === activeIdx;
        const isFrozenHere = (isCancelled || isPaused) && idx === activeIdx;
        const isPast = isComplete || idx < activeIdx;
        
        return (
          <div key={phase} className="flex items-center gap-1">
            <div
              className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-all ${
                isFrozenHere
                  ? isCancelled
                    ? 'bg-[var(--color-critical)]/20 text-[var(--color-critical)] border border-[var(--color-critical)]/50'
                    : 'bg-[var(--color-warning)]/20 text-[var(--color-warning)] border border-[var(--color-warning)]/50'
                  : isCurrent
                    ? 'bg-[var(--color-primary)]/20 text-[var(--color-primary)] animate-pulse-glow border border-[var(--color-primary)]/50'
                    : isPast
                      ? 'bg-[var(--color-success)]/15 text-[var(--color-success)] border border-[var(--color-success)]/30'
                      : 'bg-white/5 text-slate-500 border border-transparent'
              }`}
            >
              {isFrozenHere && (isCancelled ? '■ ' : '⏸ ')}{phase.replace('_', ' ')}
            </div>
            {idx < PHASE_NAMES.length - 1 && (
              <span className={`text-xs ${isPast ? 'text-[var(--color-success)]' : 'text-slate-600'}`}>→</span>
            )}
          </div>
        );
      })}
    </div>
  );
}

export default function Investigate() {
  const location = useLocation();
  const [question, setQuestion] = useState(
    "Given a malicious user already has initial access somewhere in the environment (doesn't matter where, because it could be multiple entry points, high privilege, low privilege), what can they access that they might find as high value targets, and can they escalate their privileges in case their current privileges don't allow them access, to access things, and do things that would be detrimental?"
  );
  const [deepAnalysis, setDeepAnalysis] = useState(false);
  const [resumeId, setResumeId] = useState('');
  const [isCancelling, setIsCancelling] = useState(false);

  const { threadId, status, events, currentPhase, findingsCount, loopCount, startRun, attachToRun, resumeRun, reset } =
    usePipelineStore();

  useEffect(() => {
    if (status !== 'running') setIsCancelling(false);
  }, [status]);

  // Handle auto-attach from navigation state
  useEffect(() => {
    const threadToAttach = location.state?.historicThreadId;
    if (threadToAttach && threadToAttach !== threadId) {
      const doAttach = async () => {
        try {
          const statusData = await fetchPipelineStatus(threadToAttach);
          attachToRun(threadToAttach, statusData);
        } catch (err) {
          console.error('Auto-attach failed:', err);
        }
      };
      doAttach();
    }
  }, [location.state, threadId, attachToRun]);

  const handleStart = async () => {
    try {
      const result = await startPipeline(question, deepAnalysis);
      startRun(result.thread_id);
    } catch (err) {
      console.error('Failed to start pipeline:', err);
    }
  };

  const handleAttach = async () => {
    if (!resumeId.trim()) return;
    try {
      const statusData = await fetchPipelineStatus(resumeId.trim());
      attachToRun(resumeId.trim(), statusData);
      setResumeId('');
    } catch (err) {
      alert('Could not attach to thread: ' + (err.response?.data?.detail || err.message));
    }
  };

  const handleCancel = async () => {
    if (threadId) {
      setIsCancelling(true);
      try {
        await cancelPipeline(threadId);
      } catch (err) {
        setIsCancelling(false);
        console.error('Failed to cancel pipeline:', err);
      }
    }
  };

  const handleResumeCancelled = async () => {
    if (threadId) {
      try {
        await resumePipeline(threadId);
        // Update the store: set running + bump streamEpoch to re-open SSE
        resumeRun();
      } catch (err) {
        console.error('Failed to resume pipeline:', err);
        alert('Could not resume: ' + (err.response?.data?.detail || err.message));
      }
    }
  };

  const isRunning = status === 'running';
  const isPaused = status === 'paused';
  const isCancelled = status === 'cancelled';
  const isComplete = status === 'complete';
  const canShowAttach = ['idle', 'cancelled', 'complete', 'error'].includes(status);

  return (
    <div className="space-y-6">
      {/* Start form */}
      <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-6">
        <h3 className="text-base font-semibold text-white mb-4">Start Investigation</h3>
        <div className="space-y-4">
          <div>
            <label className="block text-sm text-slate-400 mb-1.5">Security Question</label>
            <textarea
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={isRunning}
              rows={2}
              className="w-full px-4 py-2.5 bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg text-sm text-white resize-none focus:outline-none focus:border-[var(--color-primary)] transition-colors"
            />
          </div>
          <div className="flex items-center gap-4">
            <label className="flex items-center gap-2 text-sm text-slate-400 cursor-pointer">
              <input
                type="checkbox"
                checked={deepAnalysis}
                onChange={(e) => setDeepAnalysis(e.target.checked)}
                disabled={isRunning}
                className="accent-[var(--color-primary)]"
              />
              Deep Analysis (Gemini only)
            </label>
          </div>
          <div className="flex gap-3">
            <button
              onClick={handleStart}
              disabled={isRunning || !question.trim()}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-[var(--color-primary)] text-white hover:bg-[var(--color-primary-dim)] transition-colors disabled:opacity-50 cursor-pointer"
            >
              <Play size={16} /> Start Autonomous Investigation
            </button>
            {isRunning && (
              <button
                onClick={handleCancel}
                disabled={isCancelling}
                className={`flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg ${
                  isCancelling
                    ? 'bg-slate-700 text-slate-400 cursor-not-allowed'
                    : 'bg-[var(--color-critical)]/15 text-[var(--color-critical)] hover:bg-[var(--color-critical)]/25 cursor-pointer'
                } transition-colors`}
              >
                <StopCircle size={16} /> {isCancelling ? 'Cancelling...' : 'Cancel'}
              </button>
            )}
          </div>
          
          {/* Attach to existing thread (only when no active run) */}
          {canShowAttach && (
            <div className="flex items-center gap-3 pt-4 mt-2 border-t border-[var(--color-border)]">
              <span className="text-sm text-slate-400">Or attach to previous run:</span>
              <input
                type="text"
                placeholder="Thread ID"
                value={resumeId}
                onChange={(e) => setResumeId(e.target.value)}
                className="px-3 py-1.5 bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg text-sm text-white font-mono focus:outline-none focus:border-[var(--color-primary)] transition-colors w-32 placeholder:text-slate-600"
              />
              <button
                onClick={handleAttach}
                disabled={!resumeId.trim()}
                className="px-3 py-1.5 text-sm font-medium rounded-lg bg-white/5 text-slate-300 hover:bg-white/10 transition-colors disabled:opacity-50 cursor-pointer"
              >
                Attach
              </button>
            </div>
          )}
        </div>
      </section>

      {/* Phase tracker */}
      {threadId && (
        <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider">
              Pipeline Progress
            </h3>
            <div className="flex items-center gap-4 text-xs text-slate-500">
              <span>Thread: <span className="font-mono text-slate-400">{threadId}</span></span>
              <span>Loop: <span className="text-white">{loopCount}</span></span>
              <span>Findings: <span className="text-white">{findingsCount}</span></span>
            </div>
          </div>
          <PhaseTracker currentPhase={currentPhase} status={status} />
        </section>
      )}

      {/* Live event log */}
      {events.length > 0 && (
        <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-5">
          <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-3">
            Live Event Stream
          </h3>
          <div className="max-h-[400px] overflow-y-auto space-y-1 font-mono text-xs">
            {events.map((evt, idx) => (
              <div
                key={idx}
                className={`px-3 py-1.5 rounded ${
                  evt.type === 'pipeline_error'
                    ? 'bg-[var(--color-critical)]/10 text-[var(--color-critical)]'
                    : evt.type === 'hitl_pause'
                      ? 'bg-[var(--color-warning)]/10 text-[var(--color-warning)]'
                      : evt.type === 'pipeline_complete'
                        ? 'bg-[var(--color-success)]/10 text-[var(--color-success)]'
                        : 'text-slate-400'
                }`}
              >
                <span className="text-slate-600">[{evt.type}]</span>{' '}
                {evt.phase && <span>phase={evt.phase}</span>}
                {evt.findings_count !== undefined && <span> findings={evt.findings_count}</span>}
                {evt.error && <span> error="{evt.error}"</span>}
                {evt.interrupted_at && <span> paused_at={evt.interrupted_at}</span>}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* HITL pause banner */}
      {isPaused && (
        <div className="bg-[var(--color-warning)]/10 border border-[var(--color-warning)]/30 rounded-xl p-5 animate-fade-in">
          <h3 className="text-[var(--color-warning)] font-semibold mb-2">⏸ Pipeline Paused — Human Review Required</h3>
          <p className="text-sm text-slate-400 mb-3">
            The pipeline has paused for human review. Navigate to the{' '}
            <a href="/review" className="text-[var(--color-primary)] underline">Review page</a>{' '}
            to inspect findings and approve/reject them.
          </p>
        </div>
      )}

      {isCancelled && (
        <div className="bg-[var(--color-critical)]/10 border border-[var(--color-critical)]/30 rounded-xl p-5 animate-fade-in flex flex-col gap-3">
          <div>
            <h3 className="text-[var(--color-critical)] font-semibold mb-1">Pipeline Cancelled</h3>
            <p className="text-sm text-slate-400">
              The run was cancelled. You can resume it from where it left off, or dismiss the tracker.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={handleResumeCancelled}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-[var(--color-primary)] text-white hover:bg-[var(--color-primary-dim)] transition-colors cursor-pointer"
            >
              Resume Pipeline
            </button>
            <button
              onClick={reset}
              className="px-4 py-2 text-sm font-medium rounded-lg bg-white/5 text-slate-400 hover:bg-white/10 transition-colors cursor-pointer"
            >
              Dismiss Tracker
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
