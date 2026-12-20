'use client';

import Link from 'next/link';
import { FormEvent, useCallback, useEffect, useState } from 'react';
import ThemeToggle from '@/components/theme-toggle';

type MCPSettings = {
  enabled: boolean;
  anonymous_read: boolean;
  max_request_body_bytes: number;
  allowed_hosts: string[];
  allowed_origins: string[];
  read_key_count: number;
  write_key_count: number;
  endpoint: string;
};

type DocumentationSource = {
  id: string;
  url: string;
  document_count: number;
  last_ingested_at?: string;
  last_error?: string;
  use_docling: boolean;
};

type DoclingStatus = { configured: boolean; healthy: boolean; version?: string | null };

type Collection = {
  id: string;
  name: string;
  description: string;
  index_state: string;
  repository?: { url: string; repo_type: string } | null;
  documentation: DocumentationSource[];
};

async function api<T>(url: string, init?: RequestInit): Promise<T> {
  const adminCode = typeof window !== 'undefined' ? sessionStorage.getItem('deepwikiAdminCode') : null;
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

export default function SettingsPage() {
  const [settings, setSettings] = useState<MCPSettings | null>(null);
  const [collections, setCollections] = useState<Collection[]>([]);
  const [docling, setDocling] = useState<DoclingStatus | null>(null);
  const [generatedKey, setGeneratedKey] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [repositoryUrl, setRepositoryUrl] = useState('');
  const [repositoryType, setRepositoryType] = useState('github');
  const [documentationUrl, setDocumentationUrl] = useState('');
  const [maxPages, setMaxPages] = useState(200);
  const [maxDepth, setMaxDepth] = useState(6);
  const [useDocling, setUseDocling] = useState(false);
  const [attachCollectionId, setAttachCollectionId] = useState('');
  const [attachDocumentationUrl, setAttachDocumentationUrl] = useState('');
  const [attachMaxPages, setAttachMaxPages] = useState(200);
  const [attachMaxDepth, setAttachMaxDepth] = useState(6);
  const [attachUseDocling, setAttachUseDocling] = useState(false);
  const [collectionPanel, setCollectionPanel] = useState<'create' | 'attach'>('create');
  const [language, setLanguage] = useState('en');
  const [provider, setProvider] = useState('google');
  const [model, setModel] = useState('');
  const [adminCode, setAdminCode] = useState(() =>
    typeof window === 'undefined' ? '' : sessionStorage.getItem('deepwikiAdminCode') || '',
  );

  const refresh = useCallback(async () => {
    const [mcp, items, doclingStatus] = await Promise.all([
      api<MCPSettings>('/api/mcp/settings'),
      api<Collection[]>('/api/collections'),
      api<DoclingStatus>('/api/collections/docling/status'),
    ]);
    setSettings(mcp);
    setCollections(items);
    setDocling(doclingStatus);
    setUseDocling(doclingStatus.configured && doclingStatus.healthy);
    setAttachUseDocling(doclingStatus.configured && doclingStatus.healthy);
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      refresh().catch((error) => setMessage(error.message));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [refresh]);

  const run = async (operation: () => Promise<void>) => {
    setBusy(true);
    setMessage('');
    try {
      await operation();
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Operation failed');
    } finally {
      setBusy(false);
    }
  };

  const saveSettings = () => run(async () => {
    if (!settings) return;
    await api('/api/mcp/settings', { method: 'PUT', body: JSON.stringify(settings) });
    setMessage('MCP settings saved.');
  });

  const createKey = (role: 'read' | 'write') => run(async () => {
    const result = await api<{ key: string }>('/api/mcp/settings/keys', {
      method: 'POST', body: JSON.stringify({ role }),
    });
    setGeneratedKey(result.key);
    setMessage('Copy this key now; only its hash is stored.');
  });

  const revokeKeys = (role: 'read' | 'write') => run(async () => {
    await api(`/api/mcp/settings/keys/${role}`, { method: 'DELETE' });
    setGeneratedKey('');
    setMessage(`All ${role} keys revoked.`);
  });

  const createCollection = (event: FormEvent) => {
    event.preventDefault();
    return run(async () => {
      const payload: Record<string, unknown> = { name, description, language, provider, model: model || null };
      if (repositoryUrl.trim()) {
        payload.repository = { url: repositoryUrl.trim(), repo_type: repositoryType };
      }
      const collection = await api<Collection>('/api/collections', {
        method: 'POST', body: JSON.stringify(payload),
      });
      if (documentationUrl.trim()) {
        const source = await api<DocumentationSource>(`/api/collections/${collection.id}/documentation`, {
          method: 'POST',
          body: JSON.stringify({ url: documentationUrl.trim(), max_pages: maxPages, max_depth: maxDepth, use_docling: useDocling }),
        });
        await api(`/api/collections/${collection.id}/documentation/${source.id}/ingest`, { method: 'POST' });
      }
      setName(''); setDescription(''); setRepositoryUrl(''); setDocumentationUrl('');
      setMessage('Collection created.');
    });
  };

  const attachDocumentation = () => run(async () => {
    if (!attachCollectionId || !attachDocumentationUrl.trim()) return;
    const source = await api<DocumentationSource>(`/api/collections/${attachCollectionId}/documentation`, {
      method: 'POST',
      body: JSON.stringify({ url: attachDocumentationUrl.trim(), max_pages: attachMaxPages, max_depth: attachMaxDepth, use_docling: attachUseDocling }),
    });
    await api(`/api/collections/${attachCollectionId}/documentation/${source.id}/ingest`, { method: 'POST' });
    setAttachDocumentationUrl('');
    setMessage('Documentation attached and ingested.');
  });

  return (
    <div className="min-h-screen paper-texture p-4 md:p-8 text-[var(--foreground)]">
      <div className="max-w-5xl mx-auto space-y-6">
        <header className="flex items-center justify-between bg-[var(--card-bg)] border border-[var(--border-color)] rounded-lg p-4 shadow-custom">
          <div>
            <Link href="/" className="text-sm text-[var(--accent-primary)] hover:underline">← Home</Link>
            <h1 className="text-2xl font-bold mt-1">Collections &amp; MCP</h1>
            <p className="text-sm text-[var(--muted)]">Combine repositories with external documentation and expose them through DeepWiki’s native MCP server.</p>
          </div>
          <ThemeToggle />
        </header>

        {message && <div className="rounded-lg border border-[var(--accent-primary)]/30 bg-[var(--accent-primary)]/10 p-3 text-sm">{message}</div>}

        <section className="bg-[var(--card-bg)] border border-[var(--border-color)] rounded-lg p-5 shadow-custom space-y-4">
          <div className="flex items-start justify-between gap-4">
            <div><h2 className="text-lg font-semibold">MCP server</h2><p className="text-sm text-[var(--muted)]">Streamable HTTP endpoint: <code>{settings?.endpoint || '/mcp'}</code>. Read tools can be anonymous; writes require a key.</p></div>
            {settings && <span className={`text-xs px-2 py-1 rounded-full ${settings.enabled ? 'bg-emerald-500/15 text-emerald-300' : 'bg-[var(--background)] text-[var(--muted)]'}`}>{settings.enabled ? 'Enabled' : 'Disabled'}</span>}
          </div>
          {settings && <>
            <div className="grid md:grid-cols-2 gap-3">
              <label className="flex items-center gap-2"><input type="checkbox" checked={settings.enabled} onChange={e => setSettings({...settings, enabled: e.target.checked})} /> Enabled</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={settings.anonymous_read} onChange={e => setSettings({...settings, anonymous_read: e.target.checked})} /> Allow anonymous read tools</label>
              <label className="text-sm md:col-span-2">DeepWiki authorization code<input type="password" className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" value={adminCode} onChange={e => { setAdminCode(e.target.value); sessionStorage.setItem('deepwikiAdminCode', e.target.value); }} /></label>
            </div>
            <div className="flex flex-wrap items-center gap-3"><button disabled={busy} onClick={saveSettings} className="btn-japanese px-4 py-2 rounded">Save settings</button><span className="text-xs text-[var(--muted)]">Keys: {settings.read_key_count} read / {settings.write_key_count} write</span></div>
            <details className="border-t border-[var(--border-color)] pt-3"><summary className="cursor-pointer text-sm font-medium">Manage access keys</summary><div className="flex flex-wrap gap-2 pt-3"><button disabled={busy} onClick={() => createKey('read')} className="px-3 py-1.5 text-sm rounded border border-[var(--border-color)]">Generate read key</button><button disabled={busy} onClick={() => createKey('write')} className="px-3 py-1.5 text-sm rounded border border-[var(--border-color)]">Generate write key</button><button disabled={busy || !settings.read_key_count} onClick={() => revokeKeys('read')} className="px-3 py-1.5 text-sm rounded border border-red-500/50 text-red-400">Revoke read keys</button><button disabled={busy || !settings.write_key_count} onClick={() => revokeKeys('write')} className="px-3 py-1.5 text-sm rounded border border-red-500/50 text-red-400">Revoke write keys</button>{generatedKey && <div className="w-full rounded bg-[var(--background)] border border-[var(--border-color)] p-3"><div className="text-xs text-[var(--muted)] mb-1">New API key (shown once)</div><code className="break-all select-all">{generatedKey}</code></div>}</div></details>
            <details className="border-t border-[var(--border-color)] pt-3"><summary className="cursor-pointer text-sm font-medium">Advanced MCP settings</summary><div className="grid md:grid-cols-2 gap-3 pt-3"><label className="text-sm">Maximum request bytes<input className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" type="number" min={65536} value={settings.max_request_body_bytes} onChange={e => setSettings({...settings, max_request_body_bytes: Number(e.target.value)})} /></label><label className="text-sm">Allowed Host patterns<input className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" value={settings.allowed_hosts.join(', ')} onChange={e => setSettings({...settings, allowed_hosts: e.target.value.split(',').map(item => item.trim()).filter(Boolean)})} /></label><label className="text-sm md:col-span-2">Allowed browser origins<input className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" placeholder="https://deepwiki.example.com" value={settings.allowed_origins.join(', ')} onChange={e => setSettings({...settings, allowed_origins: e.target.value.split(',').map(item => item.trim()).filter(Boolean)})} /></label></div></details>
          </>}
        </section>

        <section className="bg-[var(--card-bg)] border border-[var(--border-color)] rounded-lg p-5 shadow-custom space-y-4">
          <div><h2 className="text-lg font-semibold">Documentation collections</h2><p className="text-sm text-[var(--muted)]">Create a repository collection or attach documentation to one you already have.</p><div className="text-xs text-[var(--muted)] mt-2">Document conversion: {docling === null ? 'Checking…' : docling.healthy ? `Docling connected${docling.version ? ` · v${docling.version}` : ''}` : docling.configured ? 'Docling configured but unavailable' : 'Built-in HTML/Markdown crawler'}</div></div>
          <div className="flex gap-2 border-b border-[var(--border-color)]"><button type="button" data-testid="collection-create-tab" onClick={() => setCollectionPanel('create')} className={`px-3 py-2 text-sm border-b-2 ${collectionPanel === 'create' ? 'border-[var(--accent-primary)] text-[var(--accent-primary)]' : 'border-transparent text-[var(--muted)]'}`}>New collection</button><button type="button" data-testid="collection-attach-tab" disabled={!collections.length} onClick={() => setCollectionPanel('attach')} className={`px-3 py-2 text-sm border-b-2 ${collectionPanel === 'attach' ? 'border-[var(--accent-primary)] text-[var(--accent-primary)]' : 'border-transparent text-[var(--muted)] disabled:opacity-40'}`}>Attach documentation</button></div>
          {collectionPanel === 'create' ? <form onSubmit={createCollection} className="grid md:grid-cols-2 gap-4">
            <label className="text-sm">Name<input required value={name} onChange={e => setName(e.target.value)} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm">Description<input value={description} onChange={e => setDescription(e.target.value)} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm">Content language<input value={language} onChange={e => setLanguage(e.target.value)} placeholder="en" className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm">Model provider<input value={provider} onChange={e => setProvider(e.target.value)} placeholder="google" className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm md:col-span-2">Model override (optional)<input value={model} onChange={e => setModel(e.target.value)} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm">Repository URL or local path (optional)<input value={repositoryUrl} onChange={e => setRepositoryUrl(e.target.value)} placeholder="https://github.com/owner/repo" className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm">Repository type<select value={repositoryType} onChange={e => setRepositoryType(e.target.value)} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-[var(--background)]"><option value="github">GitHub</option><option value="gitlab">GitLab</option><option value="bitbucket">Bitbucket</option><option value="local">Local</option></select></label>
            <label className="text-sm md:col-span-2">Documentation URL (optional)<input type="url" value={documentationUrl} onChange={e => setDocumentationUrl(e.target.value)} placeholder="https://agentgateway.dev/docs/" className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm">Maximum pages<input type="number" min={1} max={2000} value={maxPages} onChange={e => setMaxPages(Number(e.target.value))} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm">Maximum crawl depth<input type="number" min={0} max={20} value={maxDepth} onChange={e => setMaxDepth(Number(e.target.value))} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
            <label className="text-sm md:col-span-2 flex items-start gap-2"><input type="checkbox" className="mt-1" checked={useDocling} disabled={!docling?.healthy} onChange={e => setUseDocling(e.target.checked)} /><span>Use Docling for PDFs and office documents</span></label>
            <button disabled={busy} className="btn-japanese px-4 py-2 rounded md:col-span-2">Create and ingest</button>
          </form> : <div className="bg-[var(--background)]/40 rounded-lg p-4 space-y-3">
            <div>
              <h3 className="font-semibold">Attach documentation to an existing collection</h3>
              <p className="text-sm text-[var(--muted)]">Add another documentation site to a repository-backed or existing collection.</p>
            </div>
            <div className="grid md:grid-cols-2 gap-3">
              <label className="text-sm">Collection<select value={attachCollectionId} onChange={e => setAttachCollectionId(e.target.value)} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-[var(--background)]"><option value="">Select a collection</option>{collections.map(collection => <option key={collection.id} value={collection.id}>{collection.name}</option>)}</select></label>
              <label className="text-sm">Documentation URL<input type="url" value={attachDocumentationUrl} onChange={e => setAttachDocumentationUrl(e.target.value)} placeholder="https://agentgateway.dev/docs/" className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
              <label className="text-sm">Maximum pages<input type="number" min={1} max={2000} value={attachMaxPages} onChange={e => setAttachMaxPages(Number(e.target.value))} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
              <label className="text-sm">Maximum crawl depth<input type="number" min={0} max={20} value={attachMaxDepth} onChange={e => setAttachMaxDepth(Number(e.target.value))} className="block w-full mt-1 p-2 rounded border border-[var(--border-color)] bg-transparent" /></label>
              <label className="text-sm md:col-span-2 flex items-start gap-2"><input type="checkbox" className="mt-1" checked={attachUseDocling} disabled={!docling?.healthy} onChange={e => setAttachUseDocling(e.target.checked)} /><span>Use Docling for PDFs and office documents</span></label>
            </div>
            <button type="button" disabled={busy || !attachCollectionId || !attachDocumentationUrl.trim()} onClick={attachDocumentation} className="btn-japanese px-4 py-2 rounded">Attach and ingest</button>
          </div>}
        </section>

        <section className="space-y-3">
          <h2 className="text-lg font-semibold">Existing collections</h2>
          {collections.length === 0 && <p className="text-sm text-[var(--muted)]">No collections yet.</p>}
          {collections.map(collection => <details key={collection.id} data-testid={`collection-row-${collection.id}`} className="bg-[var(--card-bg)] border border-[var(--border-color)] rounded-lg p-4 shadow-custom">
            <summary className="flex items-center justify-between gap-3 cursor-pointer list-none"><div><h3 className="font-semibold">{collection.name}</h3><p className="text-sm text-[var(--muted)]">{collection.documentation.length} documentation source{collection.documentation.length === 1 ? '' : 's'} · Index: {collection.index_state}</p></div><span className="text-xs text-[var(--muted)]">Expand</span></summary>
            <div className="flex flex-col md:flex-row md:items-start justify-between gap-3 pt-3">
              <div><h3 className="font-semibold">{collection.name}</h3><p className="text-sm text-[var(--muted)]">{collection.description || 'No description'} · Index: {collection.index_state}</p>
                {collection.repository && <div className="text-xs mt-2">Repository: {collection.repository.url}</div>}
                {collection.documentation.map(source => <div key={source.id} className="text-xs mt-1">Docs: {source.url} ({source.document_count} pages{source.use_docling ? ', Docling enabled' : ''})</div>)}
              </div>
              <div className="flex flex-wrap gap-2">
                {collection.documentation.map(source => <button key={source.id} disabled={busy} onClick={() => run(async () => { await api(`/api/collections/${collection.id}/documentation/${source.id}/ingest`, {method:'POST'}); setMessage('Documentation refreshed.'); })} className="px-3 py-1.5 text-sm rounded border border-[var(--border-color)]">Refresh docs</button>)}
                <button disabled={busy} onClick={() => run(async () => { await api(`/api/collections/${collection.id}/index`, {method:'POST'}); setMessage('Collection indexed.'); })} className="px-3 py-1.5 text-sm rounded border border-[var(--border-color)]">Build index</button>
                <button disabled={busy} onClick={() => run(async () => { const result = await api<{task_id:string}>(`/api/collections/${collection.id}/generate`, {method:'POST'}); setMessage(`Wiki generation started: ${result.task_id}`); })} className="px-3 py-1.5 text-sm rounded border border-[var(--border-color)]">Generate wiki</button>
                <button disabled={busy} onClick={() => run(async () => { await api(`/api/collections/${collection.id}`, {method:'DELETE'}); setMessage('Collection deleted.'); })} className="px-3 py-1.5 text-sm rounded border border-red-500/50 text-red-400">Delete</button>
              </div>
            </div>
          </details>)}
        </section>
      </div>
    </div>
  );
}
