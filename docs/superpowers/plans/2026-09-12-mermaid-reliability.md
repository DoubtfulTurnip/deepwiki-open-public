# Mermaid Reliability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Localize Mermaid UI states and recover the common malformed flowcharts already present in DeepWiki caches.

**Architecture:** A pure TypeScript normalizer performs a small diagram-type-aware rewrite before Mermaid parses a chart. The component uses existing language messages for UI text, while generation prompts explicitly distinguish flowchart and sequence syntax.

**Tech Stack:** TypeScript 5, React 19, Mermaid 11.16, Node test runner, Next.js 15.

**Spec:** `docs/superpowers/specs/2026-09-12-native-mcp-document-ingestion-design.md`

## Global Constraints

- Normalization is deterministic, idempotent, and limited to known patterns.
- The original source remains visible when Mermaid still rejects a chart.
- Every supported locale receives Mermaid message keys with English fallback.
- Do not commit or push until the user explicitly authorizes those actions.

---

### Task 1: Pure Mermaid normalizer

**Files:**
- Create: `src/lib/normalizeMermaid.ts`
- Create: `tests/frontend/normalizeMermaid.test.mjs`
- Modify: `package.json`

**Interfaces:**
- Produces `normalizeMermaidChart(chart: string): string`.

- [ ] Write tests for the exact `MCP Target (Tool/Data Source)` failure, flowchart `A ->> B: Label`, dotted response arrows, bare `A -> B`, already-valid graphs, sequence diagrams, comments, and idempotence.
- [ ] Run `npm run test:mermaid` and verify missing-module failure.
- [ ] Implement line-oriented, diagram-type-aware normalization without touching sequence, class, state, ER, or other diagram types.
- [ ] Re-run the normalizer tests and validate normalized fixtures with installed Mermaid 11.16.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 2: Localized Mermaid component

**Files:**
- Modify: `src/components/Mermaid.tsx`
- Modify: `src/messages/en.json`
- Modify: `src/messages/ja.json`
- Modify: `src/messages/zh.json`
- Modify: `src/messages/zh-tw.json`
- Modify: `src/messages/es.json`
- Modify: `src/messages/kr.json`
- Modify: `src/messages/vi.json`
- Modify: `src/messages/pt-br.json`
- Modify: `src/messages/fr.json`
- Modify: `src/messages/ru.json`
- Test: `tests/frontend/mermaidMessages.test.mjs`

**Interfaces:**
- Consumes `normalizeMermaidChart` and `useLanguage()`.
- Adds `mermaid.displayTitle`, `renderError`, `syntaxError`, `rendering`, and `sourceTitle` message keys.

- [ ] Write a test that loads every locale and asserts all Mermaid keys are non-empty.
- [ ] Run the test and verify missing-key failures.
- [ ] Add translations and English fallback lookup in the component.
- [ ] Normalize before `mermaid.render`, while retaining the original chart in the error source block.
- [ ] Re-run locale and normalizer tests.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 3: Generation prompt guardrails

**Files:**
- Modify: `api/services/wiki/prompts.py`
- Modify: `api/prompts.py`
- Create: `tests/backend/services/test_mermaid_prompts.py`

**Interfaces:**
- Flowchart prompts require `-->` or `-.->`, pipe labels, and quoted punctuation-bearing node text.
- Sequence prompts retain `->>`, `-->>`, and colon message labels.

- [ ] Write tests asserting both prompt families contain correct positive and negative examples.
- [ ] Run focused pytest and verify missing-instruction failures.
- [ ] Add concise syntax rules and examples to wiki and codemap prompts.
- [ ] Re-run prompt tests.
- [ ] Review checkpoint; do not commit without explicit user authorization.

### Task 4: Frontend verification

**Files:**
- No production files beyond Tasks 1-3.

**Interfaces:**
- Verifies browser bundle compatibility and type safety.

- [ ] Install locked frontend dependencies.
- [ ] Run `npm run test:mermaid`.
- [ ] Run `npx tsc --noEmit`.
- [ ] Run `npm run build`.
- [ ] Re-run the live failing diagram fixture through Mermaid 11.16 and verify it parses after normalization.
- [ ] Review checkpoint; do not commit without explicit user authorization.
