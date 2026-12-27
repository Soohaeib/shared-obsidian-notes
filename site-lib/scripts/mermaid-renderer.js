/**
 * ============================================================================
 * Obsidian Dedicated Mermaid Diagram Renderer (mermaid-renderer.js)
 * ============================================================================
 * Authentic native Mermaid & Mindmap rendering pipeline.
 * Defers parsing to Mermaid.js natively, avoiding brittle regex mutations,
 * while wrapping diagrams in a responsive UI card with zoom/pan and lightbox integration.
 */

(function() {
  'use strict';

  class MermaidRenderer {
    constructor() {
      this._loadingPromise = null;
      this._idCounter = 0;
    }

    async ensureMermaid() {
      if (window.mermaid) return window.mermaid;
      if (this._loadingPromise) return this._loadingPromise;

      this._loadingPromise = new Promise((resolve) => {
        if (window.mermaid) return resolve(window.mermaid);
        const existingScript = document.querySelector('script[src*="mermaid"]');
        if (existingScript) {
          existingScript.addEventListener('load', () => resolve(window.mermaid || null));
          existingScript.addEventListener('error', () => resolve(null));
          return;
        }

        const script = document.createElement('script');
        script.src = 'https://cdn.jsdelivr.net/npm/mermaid@12.1.0/dist/mermaid.min.js';
        script.onload = () => resolve(window.mermaid || null);
        script.onerror = () => resolve(null);
        document.head.appendChild(script);
      });

      return this._loadingPromise;
    }

    detectDiagramType(code) {
      if (!code) return 'FLOWCHART';
      const clean = code.trim().toLowerCase();
      if (/^flowchart\b|^graph\b/.test(clean)) return 'FLOWCHART';
      if (/^mindmap\b/.test(clean)) return 'MINDMAP';
      if (/^sequencediagram\b/.test(clean)) return 'SEQUENCE';
      if (/^classdiagram\b/.test(clean)) return 'CLASS';
      if (/^statediagram\b/.test(clean)) return 'STATE';
      if (/^erdiagram\b/.test(clean)) return 'ENTITY-RELATION';
      if (/^gantt\b/.test(clean)) return 'GANTT';
      if (/^pie\b/.test(clean)) return 'PIE CHART';
      if (/^gitgraph\b/.test(clean)) return 'GIT GRAPH';
      if (/^timeline\b/.test(clean)) return 'TIMELINE';
      if (/^architecture\b/.test(clean)) return 'ARCHITECTURE';
      return 'DIAGRAM';
    }

    escapeHtml(str) {
      return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
    }

    /**
     * Clean HTML entities that markdown parsers sometimes mistakenly inject into code blocks
     */
    unescapeMarkdownEntities(rawText) {
      if (!rawText) return '';
      return rawText.trim()
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&amp;/g, '&');
    }

    sanitizeSvg(svgText) {
      if (!svgText || typeof svgText !== 'string') return '';
      // Strip <script> tags and any contents
      let clean = svgText.replace(/<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>/gi, '');
      // Strip on* event handlers (e.g. onclick, onerror, onload, onmouseover)
      clean = clean.replace(/\s+on[a-zA-Z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '');
      // Neutralize javascript: protocol links
      clean = clean.replace(/(?:href|xlink:href)\s*=\s*["']\s*javascript:[^"']*["']/gi, 'href="#"');
      return clean;
    }

    applySvgSizing(svgEl) {
      if (!svgEl) return;
      svgEl.style.display = 'block';
      svgEl.style.margin = '0 auto';
      svgEl.style.height = 'auto';
      svgEl.style.maxHeight = 'none';
      svgEl.style.shapeRendering = 'geometricPrecision';
      svgEl.style.textRendering = 'geometricPrecision';

      const vb = svgEl.viewBox && svgEl.viewBox.baseVal;
      if (vb && vb.width > 0 && vb.height > 0) {
        const naturalW = Math.round(vb.width);
        // Let very wide flowcharts stay readable inside the scrollable card body instead of shrinking to tiny blurry text
        const minReadableW = Math.min(naturalW, Math.round(naturalW * 0.72));
        svgEl.setAttribute('width', String(naturalW));
        svgEl.setAttribute('height', String(Math.round(vb.height)));
        svgEl.style.width = `${naturalW}px`;
        svgEl.style.maxWidth = '100%';
        if (naturalW > 900) {
          svgEl.style.maxWidth = 'none';
          svgEl.style.minWidth = `${Math.max(680, minReadableW)}px`;
        }
        svgEl.style.aspectRatio = `${vb.width} / ${vb.height}`;
      } else {
        svgEl.style.maxWidth = '100%';
        svgEl.style.width = 'auto';
      }
    }

    initializeMermaid(mermaid, isDark = true) {
      try {
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: 'antiscript',
          theme: 'base',
          flowchart: {
            htmlLabels: false,
            useMaxWidth: false,
            curve: 'basis',
            padding: 16
          },
          sequence: {
            useMaxWidth: false
          },
          themeVariables: isDark ? {
            darkMode: true,
            background: '#16161a',
            mainBkg: '#23232a',
            primaryColor: '#252333',
            primaryTextColor: '#ededf0',
            primaryBorderColor: '#a882ff',
            secondaryColor: '#2a2838',
            secondaryTextColor: '#ededf0',
            secondaryBorderColor: '#c4b5fd',
            tertiaryColor: '#1c1c22',
            tertiaryTextColor: '#d6d6e0',
            tertiaryBorderColor: '#525264',
            lineColor: '#9c86d6',
            textColor: '#ededf0',
            border1: '#a882ff',
            border2: '#c4b5fd',
            arrowheadColor: '#c4b5fd',
            fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
            fontSize: '14px',
            nodeBorder: '#a882ff',
            clusterBkg: 'rgba(168, 130, 255, 0.06)',
            clusterBorder: 'rgba(168, 130, 255, 0.35)',
            defaultLinkColor: '#9c86d6',
            titleColor: '#d6c8ff',
            edgeLabelBackground: '#1c1c22',
            nodeTextColor: '#f4f4f8',
            actorBkg: '#252333',
            actorBorder: '#a882ff',
            actorTextColor: '#f4f4f8',
            actorLineColor: '#9c86d6',
            signalColor: '#c4b5fd',
            signalTextColor: '#f4f4f8',
            labelBoxBkgColor: '#252333',
            labelBoxBorderColor: '#a882ff',
            labelTextColor: '#f4f4f8',
            loopTextColor: '#d6c8ff',
            noteBkgColor: '#2a2838',
            noteBorderColor: '#c4b5fd',
            noteTextColor: '#f4f4f8',
            activationBkgColor: 'rgba(168, 130, 255, 0.18)',
            activationBorderColor: '#a882ff',
            classText: '#f4f4f8',
            stateBkg: '#252333',
            stateBorder: '#a882ff',
            stateLabelColor: '#f4f4f8',
            altBackground: '#1c1c22'
          } : {
            darkMode: false,
            background: '#faf9fd',
            mainBkg: '#ffffff',
            primaryColor: '#f3effd',
            primaryTextColor: '#1b1926',
            primaryBorderColor: '#6d28d9',
            secondaryColor: '#ede9fe',
            secondaryTextColor: '#1b1926',
            secondaryBorderColor: '#7c3aed',
            tertiaryColor: '#f5f3ff',
            tertiaryTextColor: '#3b3650',
            tertiaryBorderColor: '#c4b5fd',
            lineColor: '#5b21b6',
            textColor: '#1b1926',
            border1: '#6d28d9',
            border2: '#7c3aed',
            arrowheadColor: '#5b21b6',
            fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
            fontSize: '14px',
            nodeBorder: '#6d28d9',
            clusterBkg: 'rgba(109, 40, 217, 0.045)',
            clusterBorder: 'rgba(109, 40, 217, 0.30)',
            defaultLinkColor: '#5b21b6',
            titleColor: '#4c1d95',
            edgeLabelBackground: '#faf9fd',
            nodeTextColor: '#1b1926',
            actorBkg: '#ffffff',
            actorBorder: '#6d28d9',
            actorTextColor: '#1b1926',
            actorLineColor: '#6d28d9',
            signalColor: '#5b21b6',
            signalTextColor: '#1b1926',
            labelBoxBkgColor: '#ffffff',
            labelBoxBorderColor: '#6d28d9',
            labelTextColor: '#1b1926',
            loopTextColor: '#4c1d95',
            noteBkgColor: '#f5f3ff',
            noteBorderColor: '#7c3aed',
            noteTextColor: '#3b0764',
            activationBkgColor: 'rgba(109, 40, 217, 0.10)',
            activationBorderColor: '#6d28d9',
            classText: '#1b1926',
            stateBkg: '#ffffff',
            stateBorder: '#6d28d9',
            stateLabelColor: '#1b1926',
            altBackground: '#f5f3ff'
          },
          fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
        });
      } catch (e) {
        console.warn('Mermaid initialize warning:', e);
      }
    }

    isMermaidCodeElement(codeEl) {
      const cls = (codeEl.className || '').toLowerCase();
      if (cls.includes('mermaid') || cls.includes('mindmap')) {
        return true;
      }
      return false;
    }

    getDiagramIconSvg(typeName) {
      switch (typeName) {
        case 'MINDMAP':
          return `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"></circle><path d="M12 9V4M12 15v5M9 12H4M15 12h5"></path></svg>`;
        case 'SEQUENCE':
          return `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 4v16M20 4v16M4 8h16M20 14H4"></path></svg>`;
        case 'CLASS':
        case 'STATE':
        case 'ENTITY-RELATION':
          return `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line></svg>`;
        case 'GIT GRAPH':
          return `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="18" cy="18" r="3"></circle><circle cx="6" cy="6" r="3"></circle><path d="M6 9v12M18 9a9 9 0 0 1-9 9"></path></svg>`;
        default:
          return `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"></rect><rect x="14" y="14" width="7" height="7" rx="1.5"></rect><path d="M10 6.5h4a2 2 0 0 1 2 2v5.5"></path></svg>`;
      }
    }

    buildCardContainer(diagramId, rawCode, typeName) {
      const shell = document.createElement('div');
      shell.className = 'mermaid-diagram-shell';

      const card = document.createElement('div');
      card.className = 'mermaid-diagram-container mermaid-diagram-card';
      card.id = `card_${diagramId}`;
      card.dataset.mermaidRaw = rawCode;
      card.dataset.diagramType = typeName;

      const iconSvg = this.getDiagramIconSvg(typeName);

      const toolbar = document.createElement('div');
      toolbar.className = 'mermaid-card-toolbar';
      toolbar.setAttribute('role', 'toolbar');
      toolbar.setAttribute('aria-label', 'Diagram actions');
      toolbar.innerHTML = `
          <div class="mermaid-card-meta">
            <span class="mermaid-status-dot" aria-hidden="true"></span>
            <span class="mermaid-type-badge">${iconSvg}<span>${this.escapeHtml(typeName)}</span></span>
          </div>
          <span class="mermaid-hint">
            <svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
            Click diagram or expand button to open interactive lightbox
          </span>
          <div class="mermaid-card-actions">
            <button type="button" class="mermaid-action-btn mermaid-btn-download" title="Export as SVG" aria-label="Download SVG image">
              <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
            </button>
            <button type="button" class="mermaid-action-btn mermaid-btn-copy" title="Copy Mermaid syntax" aria-label="Copy Mermaid code">
              <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
            </button>
            <button type="button" class="mermaid-action-btn mermaid-btn-expand" title="Open full interactive lightbox" aria-label="Open interactive zoom & pan modal">
              <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 3 21 3 21 9"></polyline><polyline points="9 21 3 21 3 15"></polyline><line x1="21" y1="3" x2="14" y2="10"></line><line x1="3" y1="21" x2="10" y2="14"></line></svg>
            </button>
          </div>
      `;

      card.innerHTML = `
        <div class="mermaid-card-body" role="region" aria-label="Diagram canvas">
          <div class="mermaid-viewport-container">
            <div class="mermaid-loading-skeleton">
              <span>Rendering vector diagram...</span>
            </div>
          </div>
        </div>
      `;

      shell.append(toolbar, card);
      return shell;
    }

    attachCardInteractions(card, rawCode) {
      const shell = card.closest('.mermaid-diagram-shell') || card;
      const btnCopy = shell.querySelector('.mermaid-btn-copy');
      const btnDownload = shell.querySelector('.mermaid-btn-download');
      const btnExpand = shell.querySelector('.mermaid-btn-expand');
      const cardBody = card.querySelector('.mermaid-card-body');
      const viewport = card.querySelector('.mermaid-viewport-container');

      const updateScrollIndicators = () => {
        if (!cardBody) return;
        const maxScroll = cardBody.scrollWidth - cardBody.clientWidth;
        if (maxScroll > 6) {
          cardBody.classList.toggle('has-scroll-left', cardBody.scrollLeft > 6);
          cardBody.classList.toggle('has-scroll-right', cardBody.scrollLeft < maxScroll - 6);
        } else {
          cardBody.classList.remove('has-scroll-left', 'has-scroll-right');
        }
      };

      cardBody?.addEventListener('scroll', updateScrollIndicators, { passive: true });
      window.addEventListener('resize', updateScrollIndicators, { passive: true });
      setTimeout(updateScrollIndicators, 150);

      btnCopy?.addEventListener('click', async (e) => {
        e.stopPropagation();
        try {
          await navigator.clipboard.writeText(rawCode);
          const origContent = btnCopy.innerHTML;
          btnCopy.innerHTML = `<span style="font-size: 11px; font-weight: 700; color: var(--green, #a3be8c);">✓</span>`;
          btnCopy.classList.add('copied');
          setTimeout(() => {
            btnCopy.innerHTML = origContent;
            btnCopy.classList.remove('copied');
          }, 2000);
        } catch (err) {}
      });

      btnDownload?.addEventListener('click', (e) => {
        e.stopPropagation();
        const svgEl = viewport?.querySelector('svg');
        if (!svgEl) return;
        try {
          const svgData = new XMLSerializer().serializeToString(svgEl);
          const blob = new Blob([svgData], { type: 'image/svg+xml;charset=utf-8' });
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          const typeName = (card.dataset.diagramType || 'diagram').toLowerCase().replace(/\s+/g, '-');
          a.href = url;
          a.download = `${typeName}-${Date.now()}.svg`;
          document.body.appendChild(a);
          a.click();
          document.body.removeChild(a);
          URL.revokeObjectURL(url);
        } catch (err) {
          console.warn('Failed to download SVG:', err);
        }
      });

      const openModal = (e) => {
        if (e) { e.stopPropagation(); e.preventDefault(); }
        const svgEl = card.querySelector('.mermaid-viewport-container svg');
        if (!svgEl) return;
        const typeName = card.dataset.diagramType || 'Diagram';
        if (window.ObsidianMediaPreview && typeof window.ObsidianMediaPreview.open === 'function') {
          window.ObsidianMediaPreview.open(svgEl.outerHTML, 'svg', typeName);
        }
      };

      btnExpand?.addEventListener('click', openModal);
      cardBody?.addEventListener('click', (e) => {
        if (window.getSelection && window.getSelection().toString()) return;
        openModal(e);
      });
      if (cardBody) cardBody.style.cursor = 'zoom-in';
    }

    async renderAll(rootElement = document, isDark = true) {
      const candidates = Array.from(rootElement.querySelectorAll('pre code'));
      const diagramCodes = candidates.filter(el => this.isMermaidCodeElement(el));

      if (diagramCodes.length === 0) return;

      const mermaid = await this.ensureMermaid();
      if (!mermaid) return;

      this.initializeMermaid(mermaid, isDark);

      for (let index = 0; index < diagramCodes.length; index++) {
        const codeEl = diagramCodes[index];
        const parent = codeEl.closest('pre');
        if (!parent || !parent.parentNode) continue;

        let rawCode = (codeEl.textContent || codeEl.innerText || '');
        const cleanCode = this.unescapeMarkdownEntities(rawCode); // Only fix HTML entities
        const typeName = this.detectDiagramType(cleanCode);

        const safeId = `mermaid_diag_${Date.now()}_${index}_${++this._idCounter}`;
        const container = this.buildCardContainer(safeId, rawCode, typeName);
        parent.replaceWith(container);

        try {
          // Single, authentic rendering pass. Let Mermaid handle its own syntax.
          const { svg } = await mermaid.render(safeId, cleanCode);
          
          const viewportContainer = container.querySelector('.mermaid-viewport-container');
          viewportContainer.innerHTML = this.sanitizeSvg(svg);

          const svgEl = viewportContainer.querySelector('svg');
          this.applySvgSizing(svgEl);
          this.attachCardInteractions(container, rawCode);
        } catch (err) {
          // If Mermaid fails, it injects a syntax error SVG itself. 
          // We don't hide it behind a fallback, we let the user see their error organically.
          console.warn(`Mermaid render failed for [${safeId}]:`, err);
          const viewportContainer = container.querySelector('.mermaid-viewport-container');
          
          // Mermaid appends an error SVG to the body, we grab it and show it.
          const errorSvg = document.getElementById(safeId);
          if (errorSvg) {
             viewportContainer.innerHTML = '';
             viewportContainer.appendChild(errorSvg);
          } else {
             viewportContainer.innerHTML = `<div class="mermaid-fallback-card" style="padding: 16px; color: var(--orange, #d08770);">Syntax Error in Mermaid. Check console.</div>`;
          }
        }
      }
    }
    
    async rethemeAll(rootElement = document, isDark = true) {
      const cards = Array.from(rootElement.querySelectorAll('.mermaid-diagram-card'));
      if (cards.length === 0) {
        return this.renderAll(rootElement, isDark);
      }

      const mermaid = await this.ensureMermaid();
      if (!mermaid) return;

      this.initializeMermaid(mermaid, isDark);

      for (let index = 0; index < cards.length; index++) {
        const card = cards[index];
        const rawCode = card.dataset.mermaidRaw;
        if (!rawCode) continue;

        const cleanCode = this.unescapeMarkdownEntities(rawCode);
        const safeId = `mermaid_retheme_${Date.now()}_${index}_${++this._idCounter}`;
        const viewportContainer = card.querySelector('.mermaid-viewport-container');
        if (!viewportContainer) continue;

        try {
          const { svg } = await mermaid.render(safeId, cleanCode);
          viewportContainer.innerHTML = this.sanitizeSvg(svg);

          const svgEl = viewportContainer.querySelector('svg');
          this.applySvgSizing(svgEl);
        } catch (err) {
          console.warn(`Mermaid retheme render failed for [${safeId}]:`, err);
        }
      }
    }
  }

  window.ObsidianMermaidRenderer = new MermaidRenderer();
})();