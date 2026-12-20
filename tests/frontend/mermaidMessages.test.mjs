import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const locales = ['en', 'ja', 'zh', 'zh-tw', 'es', 'kr', 'vi', 'pt-br', 'fr', 'ru'];
const keys = ['displayTitle', 'renderError', 'syntaxError', 'rendering', 'sourceTitle'];

for (const locale of locales) {
  test(`${locale} defines every Mermaid UI message`, async () => {
    const raw = await readFile(new URL(`../../src/messages/${locale}.json`, import.meta.url), 'utf8');
    const messages = JSON.parse(raw);
    for (const key of keys) {
      assert.equal(typeof messages.mermaid?.[key], 'string', `missing mermaid.${key}`);
      assert.ok(messages.mermaid[key].trim(), `empty mermaid.${key}`);
    }
  });
}
