/**
 * ============================================================================
 * Beyond-Obsidian Extended Markdown & Exam Formatting Engine
 * (extended-markdown-features.js)
 * 
 * Standalone module dedicated to Beyond-Obsidian formatting extensions:
 * 1. Sublist Marker Engine: Alphanumeric and Roman numeral sub-lists
 *    (- i., - ii., - (a), - (b), - 1), - a., - I., etc.) converted to
 *    bullet-free custom markers with typography alignment.
 * 2. Exam Directives & Section Headers: (**Required:**, **Instructions:**,
 *    **Data:**, **Scenario:**, **Requirements:**, **Note:**) styled as
 *    structured visual badges/section headers.
 * 3. Exam Mark Badges: (**[03]**, **[05]**, **[15]**) transformed into
 *    modern exam score badges.
 * 4. Line Break & Indentation Boundary Reconciler: Eliminates paragraph
 *    conflation and prevents accidental indented <pre><code> blocks after
 *    LaTeX array tables or math blocks.
 * ============================================================================
 */

(function() {
  'use strict';

  class ExtendedMarkdownEngine {
    constructor() {
      this.enabled = true;
    }

    /**
     * Preprocesses raw Markdown text before marked.parse
     * Reconciles line breaks, prevents accidental code blocks, protects currency values, and prepares sublists.
     */
    preprocess(text) {
      if (!text || typeof text !== 'string') return text;

      // 1. Separate directives (**Required:**, **Instructions:**, **Data:**, etc.) from preceding lines
      text = text.replace(/([^\n\r])\r?\n([ \t]*\*\*(?:Required|Instructions|Requirements|Data|Scenario|Note|Additional Information|Given|Case):\*\*)/gi, '$1\n\n  $2');

      // 2. Prevent 4-space indented lists, directives, or stems from becoming unintended <pre><code> blocks
      text = text.replace(/^([ \t]{4,})(\*\*(?:Required|Instructions|Requirements|Data|Scenario|Note|Additional Information|Given|Case):\*\*)/gim, '  $2');
      text = text.replace(/([^\n\r])\r?\n[ \t]{4,}(\*\*(?:Required|Instructions|Requirements|Data|Scenario|Note|Additional Information|Given|Case):\*\*)/gi, '$1\n\n  $2');
      text = text.replace(/^([ \t]{4,})([*+-]|\d+[\.\)]|[a-zA-Z][\.\)]|[ivxlcdmIVXLCDM]+[\.\)])\s+/gm, '  $2 ');
      text = text.replace(/([^\n\r])\r?\n[ \t]{4,}([*+-]|\d+[\.\)]|[a-zA-Z][\.\)]|[ivxlcdmIVXLCDM]+[\.\)])\s+/g, '$1\n\n  $2 ');

      // 3. Normalize listing symbols directly beside math ($ or $$)
      text = text.replace(/^([ \t]*>?[ \t]*)([*+-]|\d+[\.\)]|[a-zA-Z][\.\)]|[ivxlcdmIVXLCDM]+[\.\)]|\([a-zA-Z0-9ivxlcdmIVXLCDM]+\))\s*(\${1,2})(?!\$)/gm, '$1$2 $3');

      // 4. Ensure list items directly attached to paragraph text start on their own list block
      text = text.replace(/([^\n\r])\r?\n([ \t]*[-*+]\s+[^\n\r]+)/g, '$1\n\n$2');
      text = text.replace(/([^\n\r])\r?\n([ \t]*\d+[\.\)]\s+[^\n\r]+)/g, '$1\n\n$2');
      text = text.replace(/([^\n\r])\r?\n([ \t]*[a-zA-Z][\.\)]\s+[^\n\r]+)/g, '$1\n\n$2');
      text = text.replace(/([^\n\r])\r?\n([ \t]*[ivxlcdmIVXLCDM]+[\.\)]\s+[^\n\r]+)/g, '$1\n\n$2');

      // 5. Ensure non-list text following a list item starts on its own paragraph block
      text = text.replace(/([ \t]*(?:[-*+]|\d+[\.\)]|[a-zA-Z][\.\)]|[ivxlcdmIVXLCDM]+[\.\)])\s+[^\n\r]+)\r?\n([^\s\-*+\d>#`~|][^\n\r]*)/g, '$1\n\n$2');

      // 6. Ensure markdown tables have clean blank lines before and after without ever splitting rows
      text = this.ensureTableBoundaries(text);

      return text;
    }

    /**
     * Line-by-line Markdown table boundary normalizer.
     * Adds a blank line before a table header and after the last table row when
     * attached directly to non-table text, while NEVER splitting header, separator,
     * or body rows apart (works for both leading-pipe and bare-pipe GFM tables).
     */
    ensureTableBoundaries(text) {
      if (!text || typeof text !== 'string') return text;
      const lines = text.split(/\r?\n/);
      const isSeparator = (line) => /^\s*(?:>\s*)?\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{0,}:?\s*\|?\s*$/.test(line) && line.includes('-');
      const isTableRow = (line) => {
        const trimmed = line.replace(/^\s*>\s*/, '').trim();
        return trimmed.length > 0 && trimmed.includes('|') && !/^```|^~~~/.test(trimmed);
      };

      const out = [];
      let i = 0;
      let inFence = false;

      while (i < lines.length) {
        const cur = lines[i];
        if (/^\s*(?:`{3,}|~{3,})/.test(cur)) {
          inFence = !inFence;
          out.push(cur);
          i++;
          continue;
        }
        if (inFence) {
          out.push(cur);
          i++;
          continue;
        }

        // Detect genuine table start: current line has '|', next line is a GFM separator row
        if (i + 1 < lines.length && isTableRow(cur) && isSeparator(lines[i + 1])) {
          const prev = out.length > 0 ? out[out.length - 1] : '';
          const curIsQuote = /^\s*>/.test(cur);
          const prevIsQuote = /^\s*>/.test(prev);
          if (prev.trim() !== '' && !(curIsQuote && prevIsQuote && prev.replace(/^\s*>\s*/, '').trim() === '')) {
            out.push(curIsQuote && prevIsQuote ? '>' : '');
          }
          // Emit header + separator + all contiguous body rows untouched
          out.push(lines[i]);
          out.push(lines[i + 1]);
          i += 2;
          while (i < lines.length && isTableRow(lines[i])) {
            const rowIsQuote = /^\s*>/.test(lines[i]);
            if (curIsQuote !== rowIsQuote) break;
            out.push(lines[i]);
            i++;
          }
          // Ensure a blank line after the table if followed directly by non-empty prose
          if (i < lines.length && lines[i].trim() !== '') {
            const nextIsQuote = /^\s*>/.test(lines[i]);
            if (curIsQuote && nextIsQuote) {
              if (lines[i].replace(/^\s*>\s*/, '').trim() !== '') {
                out.push('>');
              }
            } else if (!curIsQuote) {
              out.push('');
            }
          }
          continue;
        }

        out.push(cur);
        i++;
      }

      return out.join('\n');
    }

    /**
     * Postprocesses rendered HTML after marked.parse and KaTeX restoration
     */
    postprocess(html) {
      if (!html || typeof html !== 'string') return html;

      // 1. Transform sub-list items starting with (a), **(a)**, a., i., I., **I.**, **i)**, 1), (1), etc. into styled list items
      const sublistMarkerRegex = /<li>(\s*(?:<p>\s*)?)(?:<(?:strong|b)>)?((?:\([a-zA-Z0-9ivxlcdmIVXLCDM]+\)|(?:[a-zA-Z]|\d+|[ivxlcdmIVXLCDM]+)[\.\)])(?:\s*[-–—]\s*)?)(?:<\/(?:strong|b)>)?[ \t]*/g;
      html = html.replace(sublistMarkerRegex, (match, pTag, marker) => {
        const cleanMarker = marker.trim().replace(/[-–—]$/, '').trim();
        return `<li class="sublist-item">${pTag || ''}<span class="sublist-marker">${cleanMarker}</span> `;
      });

      // 2. Identify and style question section headers (**Required:**, **Instructions:**, **Data:**, etc.)
      const labelRegex = /<strong>(Required|Instructions|Requirements|Data|Scenario|Note|Additional Information|Given|Case):<\/strong>/gi;
      html = html.replace(labelRegex, (match, label) => {
        const slug = label.toLowerCase().replace(/[^a-z0-9]+/g, '-');
        return `<strong class="question-label label-${slug}">${label}:</strong>`;
      });

      // 3. Transform mark allocations like <strong>[05]</strong>, <strong>[15]</strong>, <strong>[03 Marks]</strong> into styled exam mark badges
      html = html.replace(/<strong>\[(\d{1,2}(?:\s*(?:marks?|pts?|points?))?)\]<\/strong>/gi, (match, marks) => {
        return `<span class="exam-mark-badge" title="Marks: ${marks}">[${marks}]</span>`;
      });

      return html;
    }
  }

  window.ObsidianExtendedMarkdown = new ExtendedMarkdownEngine();
})();
