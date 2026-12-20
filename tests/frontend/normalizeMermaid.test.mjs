import assert from 'node:assert/strict';
import test from 'node:test';

import { normalizeMermaidChart } from '../../src/lib/normalizeMermaid.ts';

test('quotes punctuation-bearing flowchart node labels', () => {
  const chart = `graph TD
    A[Client] --> B[MCP Gateway]
    B --> C[MCP Target (Tool/Data Source)]`;

  assert.equal(
    normalizeMermaidChart(chart),
    `graph TD
    A[Client] --> B[MCP Gateway]
    B --> C["MCP Target (Tool/Data Source)"]`,
  );
});

test('converts sequence-style labelled arrows inside flowcharts', () => {
  const chart = `graph TD
    User ->> Gateway: API request
    Gateway -->> User: API response`;

  assert.equal(
    normalizeMermaidChart(chart),
    `graph TD
    User -->|API request| Gateway
    Gateway -.->|API response| User`,
  );
});

test('repairs multiline sequence-style chains inside flowcharts', () => {
  const chart = `graph TD
    Client["Client App"]
      ->> AGW["Agentgateway MCP Gateway"]
      ->> MCP_Target["MCP Target (Tool/Source)"]
      ->> AGW
      ->> Client

    AGW -->|Policies| PolicyEngine["Policy Engine"]`;

  assert.equal(
    normalizeMermaidChart(chart),
    `graph TD
    Client["Client App"] --> AGW["Agentgateway MCP Gateway"] --> MCP_Target["MCP Target (Tool/Source)"] --> AGW --> Client

    AGW -->|Policies| PolicyEngine["Policy Engine"]`,
  );
});

test('normalizes bare flowchart arrows but leaves valid arrows alone', () => {
  const chart = `flowchart TD
    A -> B
    B --> C
    C -.-> D`;
  assert.equal(
    normalizeMermaidChart(chart),
    `flowchart TD
    A --> B
    B --> C
    C -.-> D`,
  );
});

test('does not modify sequence diagrams', () => {
  const chart = `sequenceDiagram
    A->>B: Request
    B-->>A: Response`;
  assert.equal(normalizeMermaidChart(chart), chart);
});

test('normalization is idempotent', () => {
  const chart = `graph TD
    A --> B[Thing (safe)]
    B ->> C: Call`;
  const once = normalizeMermaidChart(chart);
  assert.equal(normalizeMermaidChart(once), once);
});
