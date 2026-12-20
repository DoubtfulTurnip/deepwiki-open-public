const FLOWCHART_HEADER = /^(?:graph|flowchart)\s+(?:TB|TD|BT|RL|LR)\b/i;
const NODE_WITH_PUNCTUATION = /\b([A-Za-z_][\w-]*)\[([^\]"\n]*[()][^\]"\n]*)\]/g;
const SEQUENCE_STYLE_EDGE = /^(\s*)(\S+)\s+(->>|-->>)\s+(\S+)\s*:\s*(.+?)\s*$/;
const SEQUENCE_STYLE_CONTINUATION = /^\s*(->>|-->>)\s+(.+?)\s*$/;

/**
 * Repair only common, unambiguous model mistakes in flowcharts.
 * Other Mermaid diagram types are returned byte-for-byte unchanged.
 */
export function normalizeMermaidChart(chart: string): string {
  const lines = chart.split('\n');
  const header = lines.find((line) => {
    const trimmed = line.trim();
    return trimmed && !trimmed.startsWith('%%');
  });

  if (!header || !FLOWCHART_HEADER.test(header.trim())) {
    return chart;
  }

  const normalizedLines: string[] = [];
  for (const line of lines) {
    const continuation = line.match(SEQUENCE_STYLE_CONTINUATION);
    if (continuation && normalizedLines.length > 0) {
      const [, arrow, target] = continuation;
      const flowArrow = arrow === '-->>' ? '-.->' : '-->';
      normalizedLines[normalizedLines.length - 1] += ` ${flowArrow} ${target}`;
      continue;
    }

    const sequenceEdge = line.match(SEQUENCE_STYLE_EDGE);
    let normalized = line;
    if (sequenceEdge) {
      const [, indent, from, arrow, to, label] = sequenceEdge;
      const flowArrow = arrow === '-->>' ? '-.->' : '-->';
      normalized = `${indent}${from} ${flowArrow}|${label}| ${to}`;
    } else {
      normalized = normalized.replace(/\s+->\s+/g, ' --> ');
    }
    normalized = normalized.replace(
      NODE_WITH_PUNCTUATION,
      (_match, id: string, label: string) => `${id}["${label}"]`,
    );
    normalizedLines.push(normalized);
  }
  return normalizedLines.join('\n');
}
