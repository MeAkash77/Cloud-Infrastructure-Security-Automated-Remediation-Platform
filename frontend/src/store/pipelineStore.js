import { create } from 'zustand';
import { persist } from 'zustand/middleware';

/**
 * Global pipeline store (Zustand).
 *
 * Survives React Router navigation so the user can start a pipeline
 * on /investigate, navigate to /dashboard, and still see the
 * "Pipeline Running" indicator in the top nav.
 */
export const usePipelineStore = create(
  persist(
    (set) => ({
      // Current pipeline run
      threadId: null,
      status: 'idle',      // idle | running | paused | cancelled | complete | error | reconnecting
      events: [],          // Array of SSE event objects
      findingsCount: 0,
      loopCount: 0,
      currentPhase: '',
      streamEpoch: 0,      // Bumped to force SSE reconnection on resume

      // Actions
      startRun: (threadId) =>
        set((state) => ({ threadId, status: 'running', events: [], findingsCount: 0, loopCount: 0, currentPhase: '', streamEpoch: state.streamEpoch + 1 })),

      attachToRun: (threadId, statusData) => {
        let newStatus = 'running';
        if (statusData.current_phase === 'cancelled') {
          newStatus = 'cancelled';
        } else if (statusData.is_complete) {
          newStatus = 'complete';
        } else if (
          statusData.next_nodes?.includes('hitl_gate') || 
          statusData.next_nodes?.includes('human_escalation')
        ) {
          newStatus = 'paused';
        }

        set({
          threadId,
          status: newStatus,
          events: [],
          findingsCount: statusData.findings_count || 0,
          loopCount: statusData.loop_count || 0,
          currentPhase: statusData.current_phase || '',
        });
      },

      // Refresh status without clearing event history.
      syncFromStatus: (statusData) =>
        set((state) => {
          let newStatus = state.status;
          if (statusData.current_phase === 'cancelled') {
            newStatus = 'cancelled';
          } else if (statusData.is_complete) {
            newStatus = 'complete';
          } else if (
            statusData.next_nodes?.includes('hitl_gate') ||
            statusData.next_nodes?.includes('human_escalation')
          ) {
            newStatus = 'paused';
          } else if (state.threadId) {
            newStatus = 'running';
          }

          return {
            status: newStatus,
            findingsCount: statusData.findings_count ?? state.findingsCount,
            loopCount: statusData.loop_count ?? state.loopCount,
            currentPhase: statusData.current_phase || state.currentPhase,
          };
        }),

      // Resume a cancelled/paused run — bump streamEpoch so the SSE
      // hook re-opens even though threadId hasn't changed.
      resumeRun: () =>
        set((state) => ({ status: 'running', events: [], streamEpoch: state.streamEpoch + 1 })),

      setStatus: (status) => set({ status }),

      addEvent: (event) =>
        set((state) => {
          // Only update currentPhase for phases that represent actual
          // pipeline progress positions.  Meta/control phases like
          // 'cancelled', 'human_escalation', 'resuming' would cause the
          // tracker to jump to a misleading position.
          const META_PHASES = ['cancelled', 'human_escalation', 'resuming', 'resume_requested'];
          const newPhase = event.phase && !META_PHASES.includes(event.phase)
            ? event.phase
            : state.currentPhase;

          return {
            events: [...state.events, event],
            findingsCount: event.findings_count ?? state.findingsCount,
            loopCount: event.loop_count ?? state.loopCount,
            currentPhase: newPhase,
          };
        }),

      reset: () =>
        set({ threadId: null, status: 'idle', events: [], findingsCount: 0, loopCount: 0, currentPhase: '', streamEpoch: 0 }),
    }),
    {
      name: 'acsrf-pipeline-store', // key in localStorage
    }
  )
);
