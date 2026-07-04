import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  CheckCircle, XCircle, MessageSquare, Search,
  ChevronDown, ChevronUp, Zap,
} from 'lucide-react';
import {
  fetchFindings, approveFinding, rejectFinding,
  explainFinding, submitBusinessContext, verifyFinding,
} from '../api/client';
import { usePipelineStore } from '../store/pipelineStore';
import { usePipelineStream } from '../api/sse';
import { resumePipeline } from '../api/client';

const SEVERITY_COLORS = {
  CRITICAL: { bg: 'bg-red-500/15', text: 'text-red-400', border: 'border-red-500/30' },
  HIGH: { bg: 'bg-orange-500/15', text: 'text-orange-400', border: 'border-orange-500/30' },
  MEDIUM: { bg: 'bg-amber-500/15', text: 'text-amber-400', border: 'border-amber-500/30' },
  LOW: { bg: 'bg-blue-500/15', text: 'text-blue-400', border: 'border-blue-500/30' },
  INFO: { bg: 'bg-slate-500/15', text: 'text-slate-400', border: 'border-slate-500/30' },
};

function FindingCard({ finding, threadId, onUpdate }) {
  const [expanded, setExpanded] = useState(false);
  const [explanation, setExplanation] = useState(null);
  const [explaining, setExplaining] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState(null);
  const [actionError, setActionError] = useState('');
  const [pendingAction, setPendingAction] = useState('');
  const [context, setContext] = useState('');

  const severityKey = (finding.severity || '').toUpperCase();
  const sev = SEVERITY_COLORS[severityKey] || SEVERITY_COLORS.INFO;

  const handleExplain = async () => {
    setActionError('');
    setExplaining(true);
    try {
      const result = await explainFinding(finding.id, threadId);
      setExplanation(result.explanation);
    } catch {
      setExplanation('Failed to generate explanation.');
    } finally {
      setExplaining(false);
    }
  };

  const handleVerify = async () => {
    setActionError('');
    setVerifying(true);
    try {
      const result = await verifyFinding(finding.id, threadId);
      setVerifyResult(result);
    } catch (err) {
      setVerifyResult(null);
      setActionError(err?.response?.data?.detail || 'Verification failed.');
    } finally {
      setVerifying(false);
    }
  };

  const handleApprove = async () => {
    if (!finding.business_context && !context.trim()) {
      setActionError('Business context is required before approving.');
      return;
    }
    setActionError('');
    setPendingAction('approve');
    try {
      if (context.trim() && context.trim() !== finding.business_context) {
        await submitBusinessContext(finding.id, threadId, context.trim());
      }
      await approveFinding(finding.id, threadId);
      setContext(''); // clear the input after successful save
      await onUpdate();
    } catch (err) {
      setActionError(err?.response?.data?.detail || 'Approve failed.');
    } finally {
      setPendingAction('');
    }
  };

  const handleReject = async () => {
    setActionError('');
    setPendingAction('reject');
    try {
      await rejectFinding(finding.id, threadId);
      await onUpdate();
    } catch (err) {
      setActionError(err?.response?.data?.detail || 'Reject failed.');
    } finally {
      setPendingAction('');
    }
  };

  const handleContext = async () => {
    if (!context.trim()) {
      setActionError('Business context cannot be empty.');
      return;
    }
    setActionError('');
    setPendingAction('context');
    try {
      await submitBusinessContext(finding.id, threadId, context.trim());
      setContext('');
      await onUpdate();
    } catch (err) {
      setActionError(err?.response?.data?.detail || 'Saving business context failed.');
    } finally {
      setPendingAction('');
    }
  };

  return (
    <div className={`bg-[var(--color-bg-card)] border ${sev.border} rounded-xl overflow-hidden animate-fade-in`}>
      {/* Header */}
      <div
        className="flex items-center justify-between p-4 cursor-pointer hover:bg-white/[0.02] transition-colors"
        onClick={() => setExpanded(!expanded)}
      >
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <span className={`px-2 py-0.5 text-xs font-bold rounded ${sev.bg} ${sev.text}`}>
            {severityKey || '?'}
          </span>
          <span className="text-sm font-medium text-white truncate">{finding.title || 'Untitled'}</span>
          {finding.status === 'approved' && <CheckCircle size={14} className="text-[var(--color-success)] flex-shrink-0" />}
          {finding.status === 'rejected' && <XCircle size={14} className="text-slate-500 flex-shrink-0" />}
        </div>
        {expanded ? <ChevronUp size={16} className="text-slate-500" /> : <ChevronDown size={16} className="text-slate-500" />}
      </div>

      {/* Expanded detail */}
      {expanded && (
        <div className="px-4 pb-4 border-t border-[var(--color-border)] pt-3 space-y-4">
          {finding.description && (
            <p className="text-sm text-slate-300">{finding.description}</p>
          )}
          {finding.attack_chain && (
            <div>
              <span className="text-xs text-slate-500 uppercase">Attack Chain</span>
              <pre className="text-sm font-mono text-slate-400 mt-1 whitespace-pre-wrap">
                {typeof finding.attack_chain === 'string'
                  ? finding.attack_chain
                  : JSON.stringify(finding.attack_chain, null, 2)}
              </pre>
            </div>
          )}

          {/* Actions */}
          <div className="flex flex-wrap gap-2">
            <button
              onClick={handleExplain}
              disabled={explaining}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-white/5 text-slate-300 hover:bg-white/10 transition-colors cursor-pointer"
            >
              <Zap size={12} /> {explaining ? 'Thinking…' : 'Explain'}
            </button>
            <button
              onClick={handleVerify}
              disabled={verifying}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-white/5 text-slate-300 hover:bg-white/10 transition-colors cursor-pointer"
            >
              <Search size={12} /> {verifying ? 'Verifying…' : 'Verify'}
            </button>
            <button
              onClick={handleApprove}
              disabled={pendingAction === 'approve' || pendingAction === 'reject'}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-[var(--color-success)]/15 text-[var(--color-success)] hover:bg-[var(--color-success)]/25 transition-colors cursor-pointer"
            >
              <CheckCircle size={12} /> {pendingAction === 'approve' ? 'Approving…' : 'Approve'}
            </button>
            <button
              onClick={handleReject}
              disabled={pendingAction === 'approve' || pendingAction === 'reject'}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-[var(--color-critical)]/15 text-[var(--color-critical)] hover:bg-[var(--color-critical)]/25 transition-colors cursor-pointer"
            >
              <XCircle size={12} /> {pendingAction === 'reject' ? 'Rejecting…' : 'Reject'}
            </button>
          </div>

          {/* Explanation */}
          {explanation && (
            <div className="bg-[var(--color-bg-deep)] rounded-lg p-4 text-sm text-slate-300 whitespace-pre-wrap">
              {explanation}
            </div>
          )}

          {/* Verification result */}
          {verifyResult && (
            <div className="bg-[var(--color-bg-deep)] rounded-lg p-4 space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400 uppercase">Verification</span>
                <span className={verifyResult.verified ? 'text-[var(--color-success)]' : 'text-[var(--color-warning)]'}>
                  {verifyResult.verified ? 'Verified' : 'No matching rows'}
                </span>
              </div>
              {verifyResult.cypher && (
                <pre className="text-xs text-slate-300 overflow-x-auto whitespace-pre-wrap break-words">{verifyResult.cypher}</pre>
              )}
              {verifyResult.summary && (
                <p className="text-sm text-slate-300">{verifyResult.summary}</p>
              )}
              <p className="text-xs text-slate-400">
                Rows returned: {Array.isArray(verifyResult.rows) ? verifyResult.rows.length : 0}
              </p>
            </div>
          )}

          {/* Business context */}
          <div>
            <label className="block text-xs text-slate-500 mb-1">Business Context</label>
            {finding.business_context && (
              <div className="bg-[var(--color-bg-deep)] p-3 rounded-lg text-sm text-slate-300 border border-[var(--color-border)] mb-3">
                <span className="font-semibold text-[var(--color-primary)]">Current Context: </span>
                {finding.business_context}
              </div>
            )}
            <div className="flex gap-2">
              <input
                value={context}
                onChange={(e) => setContext(e.target.value)}
                placeholder="Add business context for remediation…"
                className="flex-1 px-3 py-2 bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg text-sm text-white focus:outline-none focus:border-[var(--color-primary)]"
              />
              <button
                onClick={handleContext}
                disabled={pendingAction === 'context'}
                className="px-3 py-2 text-xs font-medium rounded-lg bg-[var(--color-primary)]/15 text-[var(--color-primary)] hover:bg-[var(--color-primary)]/25 transition-colors cursor-pointer"
              >
                {pendingAction === 'context' ? 'Saving…' : <MessageSquare size={14} />}
              </button>
            </div>
          </div>

          {actionError && <p className="text-xs text-[var(--color-critical)]">{actionError}</p>}
        </div>
      )}
    </div>
  );
}

export default function Review() {
  const navigate = useNavigate();
  const [findings, setFindings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [resumeError, setResumeError] = useState('');
  const [isResuming, setIsResuming] = useState(false);
  const threadId = usePipelineStore((s) => s.threadId);
  const status = usePipelineStore((s) => s.status);
  const currentPhase = usePipelineStore((s) => s.currentPhase);
  const resumeRun = usePipelineStore((s) => s.resumeRun);

  // Keep stream alive from Review so resume events/remediation logs continue here.
  usePipelineStream(threadId);

  const approvedFindings = useMemo(
    () => findings.filter((f) => f.status === 'approved'),
    [findings]
  );

  const missingContextCount = useMemo(
    () => approvedFindings.filter((f) => !String(f.business_context || '').trim()).length,
    [approvedFindings]
  );

  const pendingFindingsCount = useMemo(
    () => findings.filter((f) => f.status === 'pending').length,
    [findings]
  );

  const canProceed = approvedFindings.length > 0 && missingContextCount === 0 && pendingFindingsCount === 0;

  const loadFindings = () => {
    setLoading(true);
    return fetchFindings(threadId)
      .then(setFindings)
      .catch(console.error)
      .finally(() => setLoading(false));
  };

  useEffect(() => { loadFindings(); }, [threadId]);

  const handleResume = async () => {
    if (!threadId || !canProceed) return;
    setResumeError('');
    setIsResuming(true);
    try {
      const humanFeedback = approvedFindings
        .map((f) => `Finding ${f.id}: ${String(f.business_context || '').trim()}`)
        .join('\n');

      await resumePipeline(threadId, {
        human_approved: approvedFindings.length > 0,
        human_feedback: humanFeedback,
      });

      // Force SSE cold-start reconnection for same thread after resume.
      resumeRun();
      navigate('/remediation');
    } catch (err) {
      setResumeError(err?.response?.data?.detail || 'Failed to resume pipeline.');
      setIsResuming(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-base font-semibold text-white">Finding Review</h3>
          <p className="text-sm text-slate-400 mt-1">
            {findings.length} finding{findings.length !== 1 ? 's' : ''} discovered
          </p>
          {(status === 'paused' || status === 'cancelled') && (
            <p className="text-xs text-slate-500 mt-1">
              Approved: {approvedFindings.length} | Missing business context: {missingContextCount}
            </p>
          )}
        </div>
        {(status === 'paused' || status === 'cancelled') && (findings.length > 0) && (
          <button
            onClick={handleResume}
            disabled={!canProceed || isResuming}
            className="flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-lg bg-[var(--color-success)] text-white hover:bg-[var(--color-success)]/80 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isResuming ? 'Resuming…' : `Proceed to Remediation (${approvedFindings.length}) →`}
          </button>
        )}
      </div>

      {(status === 'paused' || status === 'cancelled') && findings.length > 0 && !canProceed && (
        <div className="text-xs text-[var(--color-warning)] bg-[var(--color-warning)]/10 border border-[var(--color-warning)]/30 rounded-lg px-3 py-2">
          {pendingFindingsCount > 0
            ? `Review all findings before proceeding (${pendingFindingsCount} pending).`
            : approvedFindings.length === 0
            ? 'Approve at least one finding before proceeding.'
            : 'Add business context to each approved finding before proceeding.'}
        </div>
      )}

      {resumeError && (
        <div className="text-xs text-[var(--color-critical)] bg-[var(--color-critical)]/10 border border-[var(--color-critical)]/30 rounded-lg px-3 py-2">
          {resumeError}
        </div>
      )}

      {/* Finding cards */}
      {loading ? (
        <div className="text-sm text-slate-500 animate-pulse">Loading findings…</div>
      ) : findings.length === 0 ? (
        <div className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-8 text-center text-sm text-slate-500">
          No findings yet. Run an investigation first.
        </div>
      ) : (
        <div className="space-y-3">
          {findings.map((f) => (
            <FindingCard key={f.id} finding={f} threadId={threadId} onUpdate={loadFindings} />
          ))}
        </div>
      )}
    </div>
  );
}
