export type RepositoryDocumentationInput = {
  name: string;
  repositoryUrl: string;
  repositoryType: string;
  language: string;
  documentationUrl: string;
  useDocling: boolean;
  maxPages?: number;
  maxDepth?: number;
  provider?: string;
  model?: string;
};

type ApiCall = <T = unknown>(url: string, init?: RequestInit) => Promise<T>;

export async function attachDocumentationToRepository(
  input: RepositoryDocumentationInput,
  api: ApiCall,
): Promise<{ collectionId: string; sourceId: string }> {
  const collection = await api<{ id: string }>('/api/collections', {
    method: 'POST',
    body: JSON.stringify({
      name: input.name,
      language: input.language,
      ...(input.provider ? { provider: input.provider } : {}),
      ...(input.model ? { model: input.model } : {}),
      repository: {
        url: input.repositoryUrl,
        repo_type: input.repositoryType,
      },
    }),
  });
  const source = await api<{ id: string }>(
    `/api/collections/${collection.id}/documentation`,
    {
      method: 'POST',
      body: JSON.stringify({
        url: input.documentationUrl,
        max_pages: input.maxPages ?? 200,
        max_depth: input.maxDepth ?? 6,
        use_docling: input.useDocling,
      }),
    },
  );
  await api(`/api/collections/${collection.id}/documentation/${source.id}/ingest`, {
    method: 'POST',
  });
  await api(`/api/collections/${collection.id}/index`, { method: 'POST' });
  return { collectionId: collection.id, sourceId: source.id };
}
