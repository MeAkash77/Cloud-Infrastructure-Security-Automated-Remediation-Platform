import { useEffect } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import Sidebar from './components/layout/Sidebar';
import Header from './components/layout/Header';
import Dashboard from './pages/Dashboard';
import Graph from './pages/Graph';
import Investigate from './pages/Investigate';
import Review from './pages/Review';
import Query from './pages/Query';
import Settings from './pages/Settings';
import History from './pages/History';
import Remediation from './pages/Remediation';
import { usePipelineStore } from './store/pipelineStore';
import { usePipelineStream } from './api/sse';
import { fetchPipelineStatus } from './api/client';

export default function App() {
  const threadId = usePipelineStore((s) => s.threadId);
  const status = usePipelineStore((s) => s.status);
  const setStatus = usePipelineStore((s) => s.setStatus);
  const syncFromStatus = usePipelineStore((s) => s.syncFromStatus);

  // Keep SSE connection alive regardless of current route.
  usePipelineStream(threadId);

  // Poll status as a safety net for transient SSE disconnects.
  useEffect(() => {
    if (!threadId || status === 'idle') return;

    const poll = async () => {
      try {
        const data = await fetchPipelineStatus(threadId);
        syncFromStatus(data);
      } catch {
        if (usePipelineStore.getState().status === 'running') {
          setStatus('reconnecting');
        }
      }
    };

    poll();
    const id = setInterval(poll, 5000);
    return () => clearInterval(id);
  }, [threadId, status, setStatus, syncFromStatus]);

  return (
    <BrowserRouter>
      <div className="flex min-h-screen">
        <Sidebar />
        <div className="flex-1 ml-[220px] flex flex-col">
          <Header />
          <main className="flex-1 p-6 overflow-y-auto">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/graph" element={<Graph />} />
              <Route path="/investigate" element={<Investigate />} />
              <Route path="/review" element={<Review />} />
              <Route path="/query" element={<Query />} />
              <Route path="/history" element={<History />} />
              <Route path="/remediation" element={<Remediation />} />
              <Route path="/settings" element={<Settings />} />
            </Routes>
          </main>
        </div>
      </div>
    </BrowserRouter>
  );
}
