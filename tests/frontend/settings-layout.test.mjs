import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

test('settings groups advanced MCP and collection controls behind progressive disclosure', async () => {
  const source = await readFile(new URL('../../src/app/settings/page.tsx', import.meta.url), 'utf8');

  assert.match(source, /<details/);
  assert.match(source, /Manage access keys/);
  assert.match(source, /Advanced MCP settings/);
  assert.match(source, /data-testid="collection-create-tab"/);
  assert.match(source, /data-testid="collection-attach-tab"/);
  assert.match(source, /<details[^>]*data-testid=\{`collection-row-/);
});
