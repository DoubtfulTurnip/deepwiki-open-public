'use client';

import { FormEvent, useState } from 'react';
import { createPortal } from 'react-dom';
import { FaBookOpen, FaTimes } from 'react-icons/fa';
import { attachDocumentationToRepository } from '@/utils/collections';

type DoclingStatus = {
  configured: boolean;
  healthy: boolean;
  version?: string | null;
};

type Props = {
  owner: string;
  repo: string;
  repoType: string;
  language?: string;
  repositoryUrl?: string | null;
  provider?: string;
  model?: string;
  compact?: boolean;
};

function repositoryAddress(owner: string, repo: string, repoType: string): string {
  const hosts: Record<string, string> = {
    github: 'github.com',
    gitlab: 'gitlab.com',
    bitbucket: 'bitbucket.org',
  };
  const host = hosts[repoType];
  return host ? `https://${host}/${owner}/${repo}` : '';
}

async function collectionApi<T>(url: string, init?: RequestInit, adminCode?: string): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(adminCode ? { 'X-DeepWiki-Auth-Code': adminCode } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || payload.error || `Request failed (${response.status})`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export default function AddDocumentation({
  owner,
  repo,
  repoType,
  language = 'en',
  repositoryUrl,
  provider,
  model,
  compact = false,
}: Props) {
  const [open, setOpen] = useState(false);
  const [documentationUrl, setDocumentationUrl] = useState('');
  const [maxPages, setMaxPages] = useState(200);
  const [maxDepth, setMaxDepth] = useState(6);
  const [useDocling, setUseDocling] = useState(false);
  const [docling, setDocling] = useState<DoclingStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [collectionId, setCollectionId] = useState('');
  const [message, setMessage] = useState('');
  const [adminCode, setAdminCode] = useState('');

  const show = async () => {
    setOpen(true);
    setError('');
    setAdminCode(sessionStorage.getItem('deepwikiAdminCode') || '');
    try {
      const status = await collectionApi<DoclingStatus>('/api/collections/docling/status');
      setDocling(status);
      setUseDocling(status.configured && status.healthy);
    } catch {
      setDocling({ configured: false, healthy: false });
      setUseDocling(false);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const resolvedRepositoryUrl = repositoryUrl || repositoryAddress(owner, repo, repoType);
    if (!resolvedRepositoryUrl) {
      setError('This repository does not have a reusable remote URL.');
      return;
    }
    setBusy(true);
    setError('');
    setMessage('Creating collection and ingesting documentation…');
    try {
      const result = await attachDocumentationToRepository(
        {
          name: `${owner}/${repo}`,
          repositoryUrl: resolvedRepositoryUrl,
          repositoryType: repoType,
          language,
          documentationUrl: documentationUrl.trim(),
          useDocling,
          maxPages,
          maxDepth,
          provider,
          model,
        },
        (url, init) => collectionApi(url, init, adminCode),
      );
      setCollectionId(result.collectionId);
      setDocumentationUrl('');
      setMessage('Documentation ingested and the combined collection index is ready.');
    } catch (caught) {
      setMessage('');
      setError(caught instanceof Error ? caught.message : 'Documentation ingestion failed.');
    } finally {
      setBusy(false);
    }
  };

  const generate = async () => {
    setBusy(true);
    setError('');
    try {
      const result = await collectionApi<{ task_id: string }>(
        `/api/collections/${collectionId}/generate`,
        { method: 'POST' },
        adminCode,
      );
      setMessage(`Combined wiki generation started: ${result.task_id}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Wiki generation failed.');
    } finally {
      setBusy(false);
    }
  };

  if (repoType === 'local') return null;

  return (
    <>
      <button
        type="button"
        onClick={show}
        className={compact
          ? 'inline-flex items-center gap-1 text-xs px-2 py-1 rounded border border-[var(--border-color)] text-[var(--accent-primary)] hover:bg-[var(--accent-primary)]/10'
          : 'flex items-center w-full text-xs px-3 py-2 bg-[var(--background)] text-[var(--foreground)] rounded-md hover:bg-[var(--background)]/80 border border-[var(--border-color)] transition-colors'}
        title="Add documentation to this repository"
      >
        <FaBookOpen className={compact ? '' : 'mr-2'} />
        Add documentation
      </button>

      {open && typeof document !== 'undefined' && createPortal(<div className="fixed inset-0 z-[70] bg-black/60 flex items-center justify-center p-4" onClick={() => !busy && setOpen(false)}>
        <div className="w-full max-w-xl rounded-lg border border-[var(--border-color)] bg-[var(--card-bg)] p-5 shadow-xl" onClick={event => event.stopPropagation()}>
          <div className="flex items-start justify-between gap-4 mb-4">
            <div>
              <h2 className="text-lg font-semibold">Add documentation to {owner}/{repo}</h2>
              <p className="text-sm text-[var(--muted)]">This creates or updates a combined repository and documentation collection.</p>
            </div>
            <button type="button" disabled={busy} onClick={() => setOpen(false)} aria-label="Close" className="text-[var(--muted)] hover:text-[var(--foreground)]"><FaTimes /></button>
          </div>

          <form onSubmit={submit} className="space-y-4">
            <label className="block text-sm">Documentation URL
              <input required type="url" value={documentationUrl} onChange={event => setDocumentationUrl(event.target.value)} placeholder="https://agentgateway.dev/docs/" className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" />
            </label>
            <label className="block text-sm">DeepWiki authorization code <span className="text-[var(--muted)]">(only if server authentication is enabled)</span>
              <input type="password" value={adminCode} onChange={event => { setAdminCode(event.target.value); sessionStorage.setItem('deepwikiAdminCode', event.target.value); }} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="text-sm">Maximum pages<input type="number" min={1} max={2000} value={maxPages} onChange={event => setMaxPages(Number(event.target.value))} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
              <label className="text-sm">Crawl depth<input type="number" min={0} max={20} value={maxDepth} onChange={event => setMaxDepth(Number(event.target.value))} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            </div>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={useDocling} disabled={!docling?.configured || !docling.healthy} onChange={event => setUseDocling(event.target.checked)} />
              <span>Use Docling for PDFs and office documents
                <span className="block text-xs text-[var(--muted)]">
                  {!docling ? 'Checking Docling…' : docling.healthy ? `Connected${docling.version ? ` · v${docling.version}` : ''}` : docling.configured ? 'Configured but unavailable' : 'Not configured'}
                </span>
              </span>
            </label>
            {message && <p className="text-sm text-[var(--accent-primary)]">{message}</p>}
            {error && <p className="text-sm text-red-400">{error}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              {collectionId && <button type="button" disabled={busy} onClick={generate} className="px-4 py-2 rounded border border-[var(--border-color)]">Generate combined wiki</button>}
              <button type="submit" disabled={busy || !documentationUrl.trim()} className="btn-japanese px-4 py-2 rounded">{busy ? 'Working…' : 'Attach and build index'}</button>
            </div>
          </form>
        </div>
      </div>, document.body)}
    </>
  );
}
