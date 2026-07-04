import axios from 'axios';

/** Axios instance pre-configured for the ACSRF API.
 *  In dev, Vite proxies /api → http://localhost:8000/api.
 *  In production, set VITE_API_BASE_URL to the real backend origin.
 *  The X-API-KEY header is required for authentication.
 */
const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '',
  headers: { 
    'Content-Type': 'application/json',
    // API key is set dynamically in the security middleware
  },
  timeout: 120_000, // 2 min — some endpoints (enum, LLM) are slow
});

// Set API key from environment variable
const apiKey = import.meta.env.VITE_API_KEY;
if (apiKey) {
  api.defaults.headers.common['X-API-KEY'] = apiKey;
}

// ── Health ──────────────────────────────────────────────────
export const fetchHealth = () => api.get('/api/health').then(r => r.data);

// ── Graph ───────────────────────────────────────────────────
export const fetchGraphSummary = () => api.get('/api/graph/summary').then(r => r.data);
export const fetchGraphNodes = () => api.get('/api/graph/nodes').then(r => r.data);
export const fetchGraphSchema = () => api.get('/api/graph/schema').then(r => r.data);
export const runGraphQuery = (cypher) => api.post('/api/graph/query', { cypher }).then(r => r.data);
export const searchGraphNodes = (query) =>
  api.get('/api/graph/nodes/search', { params: { q: query } }).then(r => r.data);
export const findShortestPath = (sourceId, targetId, maxDepth = 5) =>
  api.post('/api/graph/pathfind', {
    source_id: sourceId,
    target_id: targetId,
    max_depth: maxDepth,
  }).then(r => r.data);

// ── Pipeline ────────────────────────────────────────────────
export const startPipeline = (question, deepAnalysis = false) =>
  api.post('/api/pipeline/start', { question, deep_analysis: deepAnalysis }).then(r => r.data);

export const fetchPipelineStatus = (threadId) =>
  api.get(`/api/pipeline/status/${threadId}`).then(r => r.data);

export const fetchPipelineHistory = () =>
  api.get('/api/pipeline/history').then(r => r.data);

export const fetchHistoricPipeline = (threadId) =>
  api.get(`/api/pipeline/history/${threadId}`).then(r => r.data);

export const clearPipelineHistory = () =>
  api.delete('/api/pipeline/history').then(r => r.data);

export const resumePipeline = (threadId, body = {}) =>
  api.post(`/api/pipeline/resume/${threadId}`, body).then(r => r.data);

export const cancelPipeline = (threadId) =>
  api.post(`/api/pipeline/cancel/${threadId}`).then(r => r.data);

// ── Findings ────────────────────────────────────────────────
export const fetchFindings = (threadId) =>
  api.get('/api/findings', { params: threadId ? { thread_id: threadId } : {} }).then(r => r.data);

export const approveFinding = (findingId, threadId) =>
  api.post(`/api/findings/${findingId}/approve`, null, { params: { thread_id: threadId } }).then(r => r.data);

export const rejectFinding = (findingId, threadId) =>
  api.post(`/api/findings/${findingId}/reject`, null, { params: { thread_id: threadId } }).then(r => r.data);

export const explainFinding = (findingId, threadId) =>
  api.post(`/api/findings/${findingId}/explain`, null, { params: threadId ? { thread_id: threadId } : {} }).then(r => r.data);

export const verifyFinding = (findingId, threadId) =>
  api.post(`/api/findings/${findingId}/verify`, null, { params: threadId ? { thread_id: threadId } : {} }).then(r => r.data);

export const submitBusinessContext = (findingId, threadId, context) =>
  api.post(`/api/findings/${findingId}/business-context`, { context }, { params: { thread_id: threadId } }).then(r => r.data);

// ── NL2Cypher ───────────────────────────────────────────────
export const runNL2Cypher = (question, summarize = true) =>
  api.post('/api/nl2cypher', { question, summarize }).then(r => r.data);

// ── Artifacts ───────────────────────────────────────────────
export const fetchAuditLog = () => api.get('/api/artifacts/audit-log').then(r => r.data);
export const fetchEnumData = (variant = 'normalized') =>
  api.get('/api/artifacts/enum-data', { params: { variant } }).then(r => r.data);
export const fetchRemediationFiles = () =>
  api.get('/api/artifacts/remediation').then(r => r.data);
export const fetchRemediationFile = (filename) =>
  api.get(`/api/artifacts/remediation/${encodeURIComponent(filename)}`, { responseType: 'text' }).then(r => r.data);

// ── Operations ──────────────────────────────────────────────
export const runEnumeration = () => api.post('/api/enum/run').then(r => r.data);
export const initDatabase = () => api.post('/api/db/init').then(r => r.data);
export const wipeDatabase = () => api.post('/api/db/wipe').then(r => r.data);

export default api;
