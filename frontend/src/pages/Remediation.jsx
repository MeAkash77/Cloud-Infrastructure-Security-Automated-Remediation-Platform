import { useEffect, useState } from 'react';
import { Download, FileText, RefreshCw } from 'lucide-react';
import { fetchRemediationFiles, fetchRemediationFile } from '../api/client';
import { usePipelineStore } from '../store/pipelineStore';

export default function Remediation() {
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState('');
  const [content, setContent] = useState('');
  const [viewLoading, setViewLoading] = useState(false);
  const [error, setError] = useState('');

  const loadFiles = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await fetchRemediationFiles();
      const fileList = Array.isArray(data?.files) ? data.files : [];
      setFiles(fileList);

      if (!selected && fileList.length > 0) {
        setSelected(fileList[0].name);
      }
      if (selected && !fileList.some((f) => f.name === selected)) {
        setSelected(fileList.length > 0 ? fileList[0].name : '');
      }
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to load remediation artifacts.');
    } finally {
      setLoading(false);
    }
  };

  const loadFileContent = async (filename) => {
    if (!filename) {
      setContent('');
      return;
    }
    setViewLoading(true);
    setError('');
    try {
      const text = await fetchRemediationFile(filename);
      setContent(typeof text === 'string' ? text : String(text || ''));
    } catch (err) {
      setContent('');
      setError(err?.response?.data?.detail || 'Failed to load selected remediation file.');
    } finally {
      setViewLoading(false);
    }
  };

  const status = usePipelineStore((s) => s.status);

  useEffect(() => {
    loadFiles();
    let id;
    if (status === 'running') {
      id = setInterval(loadFiles, 5000);
    }
    return () => {
      if (id) clearInterval(id);
    };
  }, [status]);

  useEffect(() => {
    loadFileContent(selected);
  }, [selected]);

  const artifactBase = import.meta.env.VITE_API_BASE_URL || '';

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-base font-semibold text-white">Remediation Artifacts</h3>
          <p className="text-sm text-slate-400 mt-1">
            Generated Terraform and markdown remediation outputs.
          </p>
        </div>
        <button
          onClick={loadFiles}
          className="flex items-center gap-2 px-3 py-2 text-xs font-medium rounded-lg bg-white/5 text-slate-300 hover:bg-white/10 transition-colors"
        >
          <RefreshCw size={13} /> Refresh
        </button>
      </div>

      {error && (
        <div className="text-xs text-[var(--color-critical)] bg-[var(--color-critical)]/10 border border-[var(--color-critical)]/30 rounded-lg px-3 py-2">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[320px_1fr] gap-4">
        <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">Files</h4>
          {loading ? (
            <p className="text-sm text-slate-500 animate-pulse">Loading artifacts...</p>
          ) : files.length === 0 ? (
            <p className="text-sm text-slate-500">No remediation artifacts generated yet.</p>
          ) : (
            <div className="space-y-2">
              {files.map((file) => (
                <button
                  key={file.name}
                  onClick={() => setSelected(file.name)}
                  className={`w-full text-left px-3 py-2 rounded-lg border transition-colors ${
                    selected === file.name
                      ? 'border-[var(--color-primary)]/60 bg-[var(--color-primary)]/10 text-white'
                      : 'border-[var(--color-border)] bg-[var(--color-bg-deep)] text-slate-300 hover:border-[var(--color-primary)]/30'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <FileText size={14} className="text-slate-400" />
                      <span className="text-xs truncate">{file.name}</span>
                    </div>
                    <span className="text-[10px] text-slate-500 whitespace-nowrap">{file.size_bytes ?? 0} B</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl p-4">
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Preview</h4>
            {selected && (
              <a
                href={`${artifactBase}/api/artifacts/remediation/${encodeURIComponent(selected)}`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--color-primary)]/15 text-[var(--color-primary)] hover:bg-[var(--color-primary)]/25"
              >
                <Download size={12} /> Open
              </a>
            )}
          </div>

          {!selected ? (
            <p className="text-sm text-slate-500">Select a remediation artifact to preview.</p>
          ) : viewLoading ? (
            <p className="text-sm text-slate-500 animate-pulse">Loading file content...</p>
          ) : (
            <pre className="text-xs text-slate-300 bg-[var(--color-bg-deep)] border border-[var(--color-border)] rounded-lg p-4 overflow-auto max-h-[65vh] whitespace-pre-wrap break-words">
              {content || 'No content.'}
            </pre>
          )}
        </section>
      </div>
    </div>
  );
}
