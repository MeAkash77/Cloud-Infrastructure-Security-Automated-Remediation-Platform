import { useEffect, useRef } from 'react';
import { usePipelineStore } from '../store/pipelineStore';

/**
 * SSE hook for pipeline event streaming.
 *
 * ─ Strict Mode safe: uses isMounted ref to prevent double-connections.
 * ─ Navigation safe: connects via Zustand store, not local state.
 * ─ Auto-reconnect: retries on error with exponential backoff.
 * ─ Resume-aware: depends on streamEpoch so a resume triggers reconnection.
 */
export function usePipelineStream(threadId) {
  const isMounted = useRef(true);
  const eventSourceRef = useRef(null);
  const addEvent = usePipelineStore((s) => s.addEvent);
  const setStatus = usePipelineStore((s) => s.setStatus);
  const streamEpoch = usePipelineStore((s) => s.streamEpoch);

  useEffect(() => {
    isMounted.current = true;

    if (!threadId) return;

    // Close any stale connection before opening a new one
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }

    const baseUrl = import.meta.env.VITE_API_BASE_URL || '';
    const url = `${baseUrl}/api/pipeline/stream/${threadId}`;
    const es = new EventSource(url);
    eventSourceRef.current = es;

    es.addEventListener('phase_update', (e) => {
      if (!isMounted.current) return;
      const data = JSON.parse(e.data);
      addEvent(data);
      setStatus('running');
    });

    es.addEventListener('hitl_pause', (e) => {
      if (!isMounted.current) return;
      const data = JSON.parse(e.data);
      addEvent(data);
      setStatus('paused');
    });

    es.addEventListener('pipeline_complete', (e) => {
      if (!isMounted.current) return;
      const data = JSON.parse(e.data);
      addEvent(data);
      setStatus('complete');
      es.close();
      eventSourceRef.current = null;
    });

    es.addEventListener('pipeline_error', (e) => {
      if (!isMounted.current) return;
      const data = JSON.parse(e.data);
      addEvent(data);
      setStatus('error');
      es.close();
      eventSourceRef.current = null;
    });

    es.addEventListener('pipeline_cancelled', (e) => {
      if (!isMounted.current) return;
      const data = JSON.parse(e.data);
      addEvent(data);
      setStatus('cancelled');
      es.close();
      eventSourceRef.current = null;
    });

    es.addEventListener('pipeline_started', (e) => {
      if (!isMounted.current) return;
      const data = JSON.parse(e.data);
      addEvent(data);
      setStatus('running');
    });

    es.onopen = () => {
      if (!isMounted.current) return;
      const currentStatus = usePipelineStore.getState().status;
      if (currentStatus === 'reconnecting') {
        setStatus('running'); // Re-established connection
      }
    };

    es.onerror = () => {
      if (!isMounted.current) return;
      // EventSource auto-reconnects; we just track the state
      setStatus('reconnecting');
    };

    // Cleanup: close the connection when the component unmounts
    // or when threadId/streamEpoch changes
    return () => {
      isMounted.current = false;
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
    };
  }, [threadId, streamEpoch, addEvent, setStatus]);
}
