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

      // 1. Separate directives (**Required:**, **Requirement:**, **Instructions:**, **Data:**, etc.) from preceding lines
      text = text.replace(/([^\n\r])\r?\n([ \t]*\*\*(?:Required|Requirements?|Instructions|Data|Scenario|Note|Additional Information|Given|Case):\*\*)/gi, '$1\n\n  $2');

      // 2. Prevent 4-space indented lists, directives, or stems from becoming unintended <pre><code> blocks
      text = text.replace(/^([ \t]{4,})(\*\*(?:Required|Requirements?|Instructions|Data|Scenario|Note|Additional Information|Given|Case):\*\*)/gim, '  $2');
      text = text.replace(/([^\n\r])\r?\n[ \t]{4,}(\*\*(?:Required|Requirements?|Instructions|Data|Scenario|Note|Additional Information|Given|Case):\*\*)/gi, '$1\n\n  $2');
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

      // 7. Unindent accidental 4-space prose lines after tables/blockquotes so strict CommonMark never wraps them in <pre><code>
      text = this.unindentAccidentalCodeBlocks(text);

      return text;
    }

    /**
     * Prevents prose paragraphs indented 4+ spaces directly after tables or blockquotes
     * (outside fenced code blocks) from being misparsed as indented <pre><code> blocks.
     */
    unindentAccidentalCodeBlocks(text) {
      if (!text || typeof text !== 'string') return text;
      const lines = text.split(/\r?\n/);
      const out = [];
      let inFence = false;
      let lastNonEmpty = '';

      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        if (/^\s*(?:`{3,}|~{3,})/.test(line)) {
          inFence = !inFence;
          out.push(line);
          lastNonEmpty = line.trim();
          continue;
        }
        if (inFence) {
          out.push(line);
          continue;
        }

        if (/^[ ]{4,}[^\s\-*+>|]/.test(line)) {
          const prevRaw = i > 0 ? lines[i - 1] : '';
          const prevIsBlank = prevRaw.trim() === '';
          const afterTableOrQuote = /^\|/.test(lastNonEmpty) || lastNonEmpty.includes('|') || /^>/.test(lastNonEmpty);
          const looksLikeDirective = /^\s*\*\*[A-Za-z][A-Za-z ]*:\*\*/.test(line);
          if ((prevIsBlank && afterTableOrQuote) || /^\|/.test(prevRaw.trim()) || looksLikeDirective) {
            const unindented = '  ' + line.trimStart();
            out.push(unindented);
            lastNonEmpty = unindented.trim();
            continue;
          }
        }

        out.push(line);
        if (line.trim() !== '') lastNonEmpty = line.trim();
      }

      return out.join('\n');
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

      // 1. Transform sub-list items ONLY inside <ul> (never <ol>), so numbered bibliographies
      //    and syllabus lists (e.g. "2. G.M. Meier", "3. M. Gillis") keep their real numbers.
      const markerAtStartRe = /^(?:<(?:strong|b)>)?((?:\([a-zA-Z0-9ivxlcdmIVXLCDM]+\)|(?:[a-zA-Z]|\d+|[ivxlcdmIVXLCDM]+)[\.\)])(?:\s*[-–—]\s*)?)(?:<\/(?:strong|b)>)?([ \t]+)/;
      const listStack = [];
      html = html.replace(/<\/?(?:ul|ol)\b[^>]*>|<li>(\s*(?:<p>\s*)?)([^\n<]*(?:<(?:strong|b)>[^<]*<\/(?:strong|b)>)?[^\n<]*)/gi, (match, pTag, afterLi) => {
        const lower = match.toLowerCase();
        if (lower.startsWith('<ul')) {
          listStack.push('ul');
          return match;
        }
        if (lower.startsWith('<ol')) {
          listStack.push('ol');
          return match;
        }
        if (lower.startsWith('</ul') || lower.startsWith('</ol')) {
          listStack.pop();
          return match;
        }
        // Only apply custom sublist badges inside unordered <ul> lists
        if (listStack[listStack.length - 1] !== 'ul') {
          return match;
        }
        const m = (afterLi || '').match(markerAtStartRe);
        if (!m) return match;
        const rawMarker = m[1];
        const cleanMarker = rawMarker.trim().replace(/[-–—]$/, '').trim();
        const remainder = (afterLi || '').slice(m[0].length);
        // Guard against single uppercase author initial followed by another initial (e.g. "M. P. Todaro")
        if (/^[A-Z]\.$/.test(cleanMarker) && /^[A-Z]\.\s/.test(remainder)) {
          return match;
        }
        return `<li class="sublist-item">${pTag || ''}<span class="sublist-marker">${cleanMarker}</span> ${remainder}`;
      });

      // 2. Identify and style question section headers (**Required:**, **Requirement:**, **Instructions:**, **Data:**, etc.)
      const labelRegex = /<strong>(Required|Requirements?|Instructions|Data|Scenario|Note|Additional Information|Given|Case):<\/strong>/gi;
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

    /**
     * Groups 1–4 consecutive bold-only title lines directly preceding a Markdown
     * table (.table-scroll-wrapper) or LaTeX array table (.accounting-table-wrapper)
     * into a centered, print-safe <figure class="financial-table-block">.
     * Works for both blank-line-separated <p><strong>...</strong></p> blocks and
     * <br>-separated bold lines within a single <p>.
     */
    groupFinancialTableHeaders(root) {
      if (!root || typeof root.querySelectorAll !== 'function') return 0;
      const tableWrappers = root.querySelectorAll('.table-scroll-wrapper, .accounting-table-wrapper, .math-block[data-math-raw*="\\\\begin{array}"], .math-block[data-math-raw*="\\begin{array}"], .math-block[data-math-raw*="\\begin{tabular}"], .math-block[data-latex-table="true"]');
      const statementKeywordRe = /\b(statement|balance\s*sheet|income|trial\s*balance|cash\s*flow|retained\s*earnings|equity|financial\s*position|comparative|schedule|ledger|summary|portfolio)\b/i;
      const periodKeywordRe = /\b(for\s+the\s+(?:year|month|period|quarter)|as\s+(?:of|at)|ended|ending|december|january|february|march|april|may|june|july|august|september|october|november|\d{1,2}\/\d{1,2}\/\d{2,4}|(?:19|20)\d{2})\b/i;
      const directiveRe = /^(required|requirements?|instructions|data|scenario|note|additional\s+information|given|case|prepare|tracking\s+ref|institution|department|program|standard\s+instructions)\b/i;

      const extractBoldLinesFromP = (el) => {
        if (!el || el.tagName !== 'P') return null;
        if (el.querySelector('.question-label, .exam-mark-badge, table, img, svg, .katex-display, .math-block')) return null;

        const lines = [];
        let current = '';
        for (const node of el.childNodes) {
          if (node.nodeType === 3) {
            if (node.textContent.trim() !== '') return null; // non-bold prose text present
          } else if (node.nodeType === 1) {
            const tag = node.tagName;
            if (tag === 'BR') {
              const t = current.trim();
              if (t) lines.push(t);
              current = '';
            } else if (tag === 'STRONG' || tag === 'B') {
              const text = node.textContent.replace(/\s+/g, ' ').trim();
              if (!text) continue;
              current = current ? `${current} ${text}` : text;
            } else {
              return null;
            }
          }
        }
        const tail = current.trim();
        if (tail) lines.push(tail);
        if (lines.length === 0) return null;

        // Exclude directive headers (ending in ':') or boilerplate metadata
        for (const line of lines) {
          if (line.endsWith(':') || directiveRe.test(line)) return null;
          if (/^\[\d{1,2}/.test(line)) return null;
        }
        return lines;
      };

      let groupedCount = 0;
      tableWrappers.forEach((wrapper) => {
        if (wrapper.closest('.financial-table-block, .callout')) return;

        const matchedParagraphs = [];
        const allLines = [];
        let prev = wrapper.previousElementSibling;
        while (prev && matchedParagraphs.length < 4) {
          const boldLines = extractBoldLinesFromP(prev);
          if (!boldLines) break;
          if (allLines.length + boldLines.length > 4) break;
          matchedParagraphs.unshift(prev);
          allLines.unshift(...boldLines);
          prev = prev.previousElementSibling;
        }

        if (matchedParagraphs.length === 0 || allLines.length === 0) return;

        // Require either 2+ bold title lines OR a clear financial statement/period keyword
        const hasStatementSignal = allLines.some((l) => statementKeywordRe.test(l) || periodKeywordRe.test(l));
        if (allLines.length < 2 && !hasStatementSignal) return;

        const doc = wrapper.ownerDocument || document;
        const figure = doc.createElement('figure');
        figure.className = 'financial-table-block';

        const header = doc.createElement('div');
        header.className = 'financial-table-header';

        allLines.forEach((lineText, idx) => {
          const lineEl = doc.createElement('div');
          lineEl.className = 'financial-title-line';
          if (allLines.length === 1) {
            lineEl.classList.add('is-statement');
          } else if (allLines.length === 2) {
            if (idx === 0) {
              lineEl.classList.add(statementKeywordRe.test(lineText) && periodKeywordRe.test(allLines[1]) ? 'is-statement' : 'is-entity');
            } else {
              lineEl.classList.add(periodKeywordRe.test(lineText) && !statementKeywordRe.test(lineText) ? 'is-period' : 'is-statement');
            }
          } else {
            if (idx === 0) lineEl.classList.add('is-entity');
            else if (idx === allLines.length - 1 && periodKeywordRe.test(lineText)) lineEl.classList.add('is-period');
            else lineEl.classList.add('is-statement');
          }
          lineEl.textContent = lineText;
          header.appendChild(lineEl);
        });

        wrapper.parentNode.insertBefore(figure, matchedParagraphs[0]);
        figure.appendChild(header);
        matchedParagraphs.forEach((p) => p.remove());
        figure.appendChild(wrapper);
        groupedCount++;
      });

      return groupedCount;
    }
  }

  window.ObsidianExtendedMarkdown = new ExtendedMarkdownEngine();
})();
