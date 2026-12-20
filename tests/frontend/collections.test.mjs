import assert from 'node:assert/strict';
import test from 'node:test';

test('attaching repository documentation creates, ingests, and indexes a collection', async () => {
  const module = await import('../../src/utils/collections.ts').catch(() => ({}));
  const attach = module.attachDocumentationToRepository;
  assert.equal(typeof attach, 'function', 'collection attachment helper is missing');

  const calls = [];
  const api = async (url, init = {}) => {
    calls.push([url, init.method || 'GET', init.body ? JSON.parse(init.body) : null]);
    if (url === '/api/collections') return { id: 'collection-1' };
    if (url === '/api/collections/collection-1/documentation') return { id: 'source-1' };
    return {};
  };

  const result = await attach(
    {
      name: 'agentgateway',
      repositoryUrl: 'https://github.com/agentgateway/agentgateway',
      repositoryType: 'github',
      language: 'en',
      documentationUrl: 'https://agentgateway.dev/docs/',
      useDocling: true,
    },
    api,
  );

  assert.deepEqual(result, { collectionId: 'collection-1', sourceId: 'source-1' });
  assert.deepEqual(calls.map(([url, method]) => [url, method]), [
    ['/api/collections', 'POST'],
    ['/api/collections/collection-1/documentation', 'POST'],
    ['/api/collections/collection-1/documentation/source-1/ingest', 'POST'],
    ['/api/collections/collection-1/index', 'POST'],
  ]);
  assert.equal(calls[1][2].use_docling, true);
  assert.equal('provider' in calls[0][2], false);
  assert.equal('model' in calls[0][2], false);
});
