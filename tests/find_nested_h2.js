import fs from 'fs';
import path from 'path';
import { JSDOM } from 'jsdom';
import katex from 'katex';
import { marked } from 'marked';

const dom = new JSDOM('<!DOCTYPE html><html><body><div id="note-container"></div></body></html>');
global.window = dom.window;
global.document = dom.window.document;
window.katex = katex;
window.marked = marked;

const renderer = new marked.Renderer();
renderer.heading = function(...args) {
  let headingText = '';
  let headingLevel = 1;
  let headingRaw = '';

  if (args[0] && typeof args[0] === 'object') {
    headingText = args[0].text || '';
    headingLevel = args[0].depth || 1;
    headingRaw = args[0].raw || headingText;
  } else {
    headingText = typeof args[0] === 'string' ? args[0] : String(args[0] || '');
    headingLevel = args[1] || 1;
    headingRaw = typeof args[2] === 'string' ? args[2] : headingText;
  }

  if (/^\s*@@OBS_CALLOUT_BLOCK_\d+@@\s*$/.test(headingText) || /^\s*@@OBS_CALLOUT_BLOCK_\d+@@\s*$/.test(headingRaw)) {
    return (headingText || headingRaw).trim();
  }

  const plainHeading = String(headingRaw || headingText || '')
    .replace(/@@[A-Z0-9_]+@@/g, '')
    .replace(/<[^>]+>/g, '')
    .trim();

  const slug = plainHeading
    .toLowerCase()
    .replace(/[^\w\s-]/g, '')
    .replace(/\s+/g, '-')
    .replace(/^-+|-+$/g, '') || `heading-${headingLevel}`;

  const safeDataHeading = plainHeading.replace(/"/g, '&quot;');
  return `<h${headingLevel} id="${slug}" data-heading="${safeDataHeading}">${headingText}</h${headingLevel}>`;
};
marked.use({ renderer });

eval(fs.readFileSync('site-lib/scripts/extended-markdown-features.js', 'utf8'));
eval(fs.readFileSync('site-lib/scripts/math-renderer.js', 'utf8'));
eval(fs.readFileSync('site-lib/scripts/callout-renderer.js', 'utf8'));

// Full app-reader emulation using the actual files on disk
function renderFile(rawMarkdown) {
  let text = rawMarkdown;
  if (text.startsWith('---')) {
    const fmEnd = text.indexOf('\n---', 3);
    if (fmEnd !== -1) {
      text = text.substring(fmEnd + 4).trim();
    }
  }

  if (window.ObsidianCallouts) text = window.ObsidianCallouts.autoHealCallouts(text);
  if (window.ObsidianExtendedMarkdown) text = window.ObsidianExtendedMarkdown.preprocess(text);
  text = text.replace(/^(#{1,6})([^ \s#\n\r].*?\s+.*)$/gm, '$1 $2');
  text = text.replace(/([^\n\r])\r?\n(>[ \t]*[^\n\r]+)/g, '$1\n\n$2');
  text = text.replace(/([^\n\r])\r?\n([ \t]*\|[^\n\r]+\|\r?\n[ \t]*\|[\s\-:|]+\|)/g, '$1\n\n$2');
  text = text.replace(/([^\n\r])\r?\n(>[ \t]*\|[^\n\r]+\|\r?\n>[ \t]*\|[\s\-:|]+\|)/g, '$1\n\n$2');

  window.ObsidianMathRenderer.reset();
  window.ObsidianCallouts.reset();

  const codeBlocksMap = new Map();
  let codeBlockIdx = 0;
  text = text.replace(/```[\s\S]*?```/g, (match) => {
    const token = `@@OBS_FENCED_BLOCK_${codeBlockIdx++}@@`;
    codeBlocksMap.set(token, match);
    return token;
  });
  text = text.replace(/`[^`\n\r]+`/g, (match) => {
    const token = `@@OBS_INLINE_CODE_${codeBlockIdx++}@@`;
    codeBlocksMap.set(token, match);
    return token;
  });

  if (window.ObsidianCallouts) {
    text = window.ObsidianCallouts.processCallouts(text, codeBlocksMap);
    text = text.replace(/(@@OBS_CALLOUT_BLOCK_\d+@@)\r?\n([ \t]*[-=*_]{2,}[ \t]*$)/gm, '$1\n\n$2');
  }

  if (window.ObsidianMathRenderer) {
    text = window.ObsidianMathRenderer.extractAndTokenize(text);
  }

  for (const [token, codeContent] of codeBlocksMap.entries()) {
    text = text.replaceAll(token, codeContent);
  }

  let renderedHtml = marked.parse(text);

  if (window.ObsidianCallouts) {
    renderedHtml = window.ObsidianCallouts.postprocessHtml(renderedHtml);
  }
  if (window.ObsidianMathRenderer) {
    renderedHtml = window.ObsidianMathRenderer.restoreTokens(renderedHtml);
  }
  if (window.ObsidianExtendedMarkdown) {
    renderedHtml = window.ObsidianExtendedMarkdown.postprocess(renderedHtml);
  }

  const seenHeadingIds = new Map();
  renderedHtml = renderedHtml.replace(/<h([1-6])([^>]*)id="([^"]*)"([^>]*)>([\s\S]*?)<\/h\1>/gi, (match, level, before, id, after, innerText) => {
    let cleanId = id.replace(/-?katex_(inline|block)_\d+/gi, '').replace(/-+$/, '').replace(/^-+/, '');
    if (!cleanId || cleanId === `heading-${level}`) {
      const textOnly = innerText
        .replace(/<annotation[\s\S]*?<\/annotation>/gi, '')
        .replace(/<[^>]+>/g, '')
        .trim()
        .toLowerCase()
        .replace(/[^\w\s-]/g, '')
        .replace(/\s+/g, '-')
        .replace(/^-+|-+$/g, '');
      cleanId = textOnly ? `heading-${level}-${textOnly}` : `heading-${level}`;
    }
    let uniqueId = cleanId;
    const count = seenHeadingIds.get(cleanId) || 0;
    seenHeadingIds.set(cleanId, count + 1);
    if (count > 0) {
      uniqueId = `${cleanId}-${count}`;
    }
    return `<h${level}${before}id="${uniqueId}"${after}>${innerText}</h${level}>`;
  });

  return renderedHtml;
}

function findNotes(dir) {
  let res = [];
  for (const f of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, f.name);
    if (f.isDirectory()) res.push(...findNotes(full));
    else if (f.name.endsWith('.md')) res.push(full);
  }
  return res;
}

const notes = findNotes('note-res');
console.log(`Scanning ${notes.length} notes for h2 containing div/ul...`);

let badNotesCount = 0;
let duplicateIdsCount = 0;

for (const n of notes) {
  const content = fs.readFileSync(n, 'utf8');
  const html = renderFile(content);
  dom.window.document.body.innerHTML = `
    <main>
      <section>
        <div id="note-viewport">
          <div id="note-container">
            <article class="markdown-rendered" id="note-article">
              ${html}
            </article>
          </div>
        </div>
      </section>
    </main>
  `;

  // Check if any heading contains block elements (div, ul, ol, table)
  const nestedInHeadings = dom.window.document.querySelectorAll('article#note-article h1 div, article#note-article h2 div, article#note-article h3 div, article#note-article h1 ul, article#note-article h2 ul, article#note-article h3 ul');
  if (nestedInHeadings.length > 0) {
    badNotesCount++;
    console.log(`\n!!! FOUND NOTE WITH NESTED HEADING CONTENT: ${n}`);
    console.log(`Nested elements in headings count: ${nestedInHeadings.length}`);
  }

  // Check for duplicate heading IDs
  const headings = dom.window.document.querySelectorAll('article#note-article h1, article#note-article h2, article#note-article h3, article#note-article h4, article#note-article h5, article#note-article h6');
  const ids = new Set();
  headings.forEach(h => {
    if (h.id) {
      if (ids.has(h.id)) {
        duplicateIdsCount++;
        console.log(`Duplicate heading id found in ${n}: "${h.id}"`);
      }
      ids.add(h.id);
    }
  });
}

console.log(`\nScan complete! Notes with nested heading corruption: ${badNotesCount}`);
console.log(`Duplicate heading IDs found: ${duplicateIdsCount}`);
