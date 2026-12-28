/**
 * ============================================================================
 * Obsidian Vault Reader Engine (app-reader.js)
 * Modular orchestrator for note rendering, workspace preferences,
 * sidebars, interactive outline TOC, graph view, search, and diagnostics.
 * ============================================================================
 */

(function() {
  'use strict';

  class ObsidianVaultApp {
    constructor() {
      this.currentFolder = document.body.dataset.vaultFolder || this.detectCurrentFolder();
      this.allNotes = [];
      this.graphData = { nodes: [], links: [] };
      this.currentPath = null;
      this.noteContents = new Map();
      this.activePrefetches = new Map();
      this.idlePrefetchQueue = [];
      this.isIdleScheduled = false;
      this.healthIssuesByFile = new Map();
      this.vaultLookup = {};
      this.nameMap = {};
      this.manifest = [];

      // Reading preferences
      this.isFullWidth = localStorage.getItem('obsidian_full_width') === 'true';
      try { localStorage.removeItem('obsidian_font_scale'); } catch (e) {}
      this.fontSize = parseInt(localStorage.getItem('obsidian_font_size') || '16', 10);
      this.themeFamily = localStorage.getItem('obsidian_theme_family') || 'nord';
      this.themeMode = localStorage.getItem('obsidian_theme_mode') || localStorage.getItem('obsidian_theme') || 'dark';
      this.theme = this.themeMode;

      // Local-only, privacy-safe performance hint (no tracking or storage)
      const navConn = (typeof navigator !== 'undefined') ? (navigator.connection || navigator.mozConnection || navigator.webkitConnection) : null;
      this.isLowEndOrSaveData = (typeof navigator !== 'undefined') && (
        (typeof navigator.deviceMemory === 'number' && navigator.deviceMemory <= 4) ||
        (typeof navigator.hardwareConcurrency === 'number' && navigator.hardwareConcurrency <= 4) ||
        Boolean(navConn && navConn.saveData)
      );
      if (this.isLowEndOrSaveData && typeof document !== 'undefined' && document.documentElement) {
        document.documentElement.classList.add('perf-lite');
      }

      // Active note state
      this.activeNoteTitle = '';
      this.activeNotePath = '';
      this.activeNoteRawMarkdown = '';
      this.activeNoteOriginalName = '';

      // Sidebar states (floating panels stay closed by default unless viewport fits them cleanly beside the article)
      const isWideViewport = typeof window !== 'undefined' && window.innerWidth >= 1480;
      const savedLeft = localStorage.getItem('obsidian_left_open');
      const savedRight = localStorage.getItem('obsidian_right_open');
      this.isLeftOpen = isWideViewport ? (savedLeft !== 'false') : (savedLeft === 'true');
      this.isRightOpen = isWideViewport ? (savedRight !== 'false') : (savedRight === 'true');

      // Right-panel accordion states (graph & backlinks collapsed by default, TOC expanded)
      const savedGraphPanel = localStorage.getItem('obsidian_panel_graph_open');
      const savedTocPanel = localStorage.getItem('obsidian_panel_toc_open');
      const savedBacklinksPanel = localStorage.getItem('obsidian_panel_backlinks_open');
      this.panelStates = {
        graph: savedGraphPanel === 'true',
        toc: savedTocPanel !== 'false',
        backlinks: savedBacklinksPanel === 'true'
      };

      // Graph state
      this.graphMode = localStorage.getItem('obsidian_graph_mode') || 'local';
      this.sidebarGraph = null;
      this.modalGraph = null;

      // Hover preview state
      this._previewReqId = 0;
      this._hideLinkPreview = null;

      // Pipeline & Render Cache
      this.rendererVersion = '2027.01.07.audit-fixes-v7';

      this.init();
    }

    detectCurrentFolder(discoveredFiles = []) {
      if (document.body && document.body.dataset && document.body.dataset.vaultFolder) {
        return document.body.dataset.vaultFolder;
      }

      const knownFolders = new Set();
      if (Array.isArray(discoveredFiles)) {
        for (const f of discoveredFiles) {
          const seg = f.split('/')[0];
          if (seg && !seg.endsWith('.md')) {
            knownFolders.add(seg);
          }
        }
      }

      const currentHref = decodeURIComponent(window.location.href);
      const currentPath = decodeURIComponent(window.location.pathname);

      for (const folder of knownFolders) {
        if (currentHref.includes(`/${folder}/`) || currentHref.endsWith(`/${folder}`) || currentPath.includes(`/${folder}/`) || currentPath.endsWith(`/${folder}`)) {
          return folder;
        }
      }

      const cleanPath = currentPath.replace(/\/index\.html?$/i, '').replace(/\/+$/, '');
      const segments = cleanPath.split('/').filter(Boolean);
      if (segments.length > 0) {
        const lastSeg = segments[segments.length - 1];
        if (knownFolders.size === 0 || knownFolders.has(lastSeg)) {
          return lastSeg;
        }
      }

      if (knownFolders.size > 0) {
        return Array.from(knownFolders)[0];
      }

      return '5th-semester';
    }

    // ==========================================
    // Client-Side Cache & Speculative Prefetcher
    // ==========================================
    getNoteFromCache(path) {
      if (!path) return null;
      if (this.noteContents.has(path)) {
        return this.noteContents.get(path);
      }
      try {
        const cached = sessionStorage.getItem(`obsidian_cache_${path}`);
        if (cached) {
          this.noteContents.set(path, cached);
          return cached;
        }
      } catch (e) {}
      return null;
    }

    setNoteToCache(path, content) {
      if (!path || !content) return;
      this.noteContents.set(path, content);
      try {
        sessionStorage.setItem(`obsidian_cache_${path}`, content);
      } catch (e) {}
    }

    computeContentHash(str) {
      if (!str) return 'empty';
      let hash = 5381;
      for (let i = 0; i < str.length; i++) {
        hash = ((hash << 5) + hash) + str.charCodeAt(i);
        hash = hash & hash;
      }
      return `${str.length}_${Math.abs(hash).toString(36)}`;
    }

    getRenderCache(relPath, contentHash) {
      if (!relPath || !contentHash) return null;
      const isPreview = (typeof window !== 'undefined') && 
        (window.location.search.includes('preview=true') || window.location.search.includes('no-cache'));
      if (isPreview) return null;

      try {
        const raw = sessionStorage.getItem(`obsidian_render_cache_${relPath}`);
        if (!raw) return null;
        const entry = JSON.parse(raw);
        if (entry && entry.version === this.rendererVersion && entry.hash === contentHash) {
          return entry;
        }
      } catch (e) {}
      return null;
    }

    setRenderCache(relPath, contentHash, data) {
      if (!relPath || !contentHash || !data) return;
      try {
        const payload = {
          version: this.rendererVersion,
          hash: contentHash,
          timestamp: Date.now(),
          ...data
        };
        sessionStorage.setItem(`obsidian_render_cache_${relPath}`, JSON.stringify(payload));
      } catch (e) {}
    }

    invalidateRenderCache(relPath) {
      if (relPath) {
        try { sessionStorage.removeItem(`obsidian_render_cache_${relPath}`); } catch (e) {}
      } else {
        try {
          const keys = Object.keys(sessionStorage).filter(k => k.startsWith('obsidian_render_cache_'));
          keys.forEach(k => sessionStorage.removeItem(k));
        } catch (e) {}
      }
    }

    prefetchNote(path) {
      if (!path) return Promise.resolve(null);
      let cleanPath = String(path).replaceAll('\\', '/').replace(/^\.?\/+/, '');
      cleanPath = cleanPath.replace(/^note-res\//i, '');
      if (this.currentFolder && cleanPath.toLowerCase().startsWith(this.currentFolder.toLowerCase() + '/')) {
        cleanPath = cleanPath.slice(this.currentFolder.length + 1);
      }

      const cached = this.getNoteFromCache(cleanPath) || this.getNoteFromCache(path);
      if (cached) return Promise.resolve(cached);

      if (this.activePrefetches.has(cleanPath)) {
        return this.activePrefetches.get(cleanPath);
      }

      const urlsToTry = [
        `./${cleanPath}`,
        `../../note-res/${this.currentFolder}/${cleanPath}`,
        `../../${this.currentFolder}/${cleanPath}`,
        `/${cleanPath}`
      ];

      const tryFetch = async () => {
        for (const fetchUrl of urlsToTry) {
          try {
            const res = await fetch(fetchUrl);
            if (res.ok) {
              const text = await res.text();
              this.setNoteToCache(cleanPath, text);
              this.setNoteToCache(path, text);
              this.activePrefetches.delete(cleanPath);
              return text;
            }
          } catch (e) {}
        }
        this.activePrefetches.delete(cleanPath);
        return null;
      };

      const p = tryFetch();
      this.activePrefetches.set(cleanPath, p);
      return p;
    }

    enqueueIdlePrefetch(notePaths) {
      if (this.isLowEndOrSaveData) return;
      if (!Array.isArray(notePaths) || notePaths.length === 0) return;
      const pending = notePaths.filter(p => !this.noteContents.has(p) && !this.activePrefetches.has(p));
      if (pending.length === 0) return;

      this.idlePrefetchQueue = [...new Set([...this.idlePrefetchQueue, ...pending])];
      this.scheduleIdlePrefetch();
    }

    scheduleIdlePrefetch() {
      if (this.isIdleScheduled || this.idlePrefetchQueue.length === 0) return;
      this.isIdleScheduled = true;

      const runQueue = (deadline) => {
        this.isIdleScheduled = false;
        const hasTime = () => deadline ? deadline.timeRemaining() > 8 : true;

        let processedInBatch = 0;
        while (this.idlePrefetchQueue.length > 0 && hasTime() && processedInBatch < 3) {
          const nextPath = this.idlePrefetchQueue.shift();
          if (nextPath && !this.noteContents.has(nextPath)) {
            this.prefetchNote(nextPath);
            processedInBatch++;
          }
        }

        if (this.idlePrefetchQueue.length > 0) {
          this.scheduleIdlePrefetch();
        }
      };

      if (typeof window.requestIdleCallback === 'function') {
        window.requestIdleCallback(runQueue, { timeout: 3000 });
      } else {
        setTimeout(() => runQueue(null), 200);
      }
    }

    async init() {
      if (!document.getElementById('note-container') && !document.querySelector('.obsidian-workspace')) {
        return;
      }

      if (typeof marked !== 'undefined') {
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

          const plainHeading = String(headingRaw || headingText || '')
            .replace(/@@[A-Z0-9_]+@@/g, '')
            .replace(/<[^>]+>/g, '')
            .replace(/^#{1,6}[ \t]+/, '')
            .replace(/[ \t]+#+[ \t]*$/, '')
            .trim();

          const baseSlug = plainHeading
            .toLowerCase()
            .replace(/[^\w\s-]/g, '')
            .replace(/\s+/g, '-')
            .replace(/^-+|-+$/g, '') || `heading-${headingLevel}`;

          if (!this._headingSlugCounts) this._headingSlugCounts = new Map();
          const seenCount = this._headingSlugCounts.get(baseSlug) || 0;
          this._headingSlugCounts.set(baseSlug, seenCount + 1);
          const slug = seenCount === 0 ? baseSlug : `${baseSlug}-${seenCount + 1}`;

          const safeDataHeading = plainHeading.replace(/"/g, '&quot;');
          return `<h${headingLevel} id="${slug}" data-heading="${safeDataHeading}">${headingText}</h${headingLevel}>`;
        };

        renderer.link = (href, title, text) => {
          let linkHref = '';
          let linkTitle = '';
          let linkText = '';
          if (href && typeof href === 'object') {
            linkHref = href.href || '';
            linkTitle = href.title || '';
            linkText = href.text || '';
          } else {
            linkHref = href || '';
            linkTitle = title || '';
            linkText = text || '';
          }
          const cleanHref = decodeURIComponent(linkHref).replace(/\.md$/i, '').trim();
          const stem = cleanHref.split('/').pop();
          const textIsSlug = !linkText || linkText === linkHref || linkText.toLowerCase() === cleanHref.toLowerCase() || linkText.replace(/[-_]/g, ' ').toLowerCase() === stem.replace(/[-_]/g, ' ').toLowerCase();

          if (textIsSlug && window.ObsidianWikiLinks) {
            const smartLabel = window.ObsidianWikiLinks.resolveSmartLabel(stem, null, null, this.manifest, this.nameMap, this.vaultLookup);
            if (smartLabel && smartLabel !== stem) {
              linkText = smartLabel;
            }
          }
          return `<a href="${linkHref}" ${linkTitle ? `title="${linkTitle}"` : ''}>${linkText}</a>`;
        };

        marked.setOptions({
          gfm: true,
          breaks: true,
          renderer: renderer
        });
      }

      this.applyPreferences();
      this.setupUIEventListeners();

      if (document.body.dataset.vaultLocked === 'true' && sessionStorage.getItem('vault_unlocked_' + this.currentFolder) !== 'true') {
        const style = document.createElement('style');
        style.id = 'vault-lock-blur-styles';
        style.innerHTML = `
          .obsidian-workspace, .obsidian-app-header {
            filter: blur(20px) grayscale(0.5);
            opacity: 0.25;
            pointer-events: none !important;
            user-select: none !important;
            transition: filter 0.5s ease, opacity 0.5s ease;
          }
        `;
        document.head.appendChild(style);

        const expectedToken = document.body.dataset.vaultToken || 'NOTES_CURATED';
        this.triggerGatekeeper(expectedToken, async () => {
          sessionStorage.setItem('vault_unlocked_' + this.currentFolder, 'true');
          document.getElementById('vault-lock-blur-styles')?.remove();

          await this.loadVaultNotes();
          this.buildFileTree();
          this.setupHoverLinkPreviews();
          this.setupMediaPreview();
          this.setupGraph();
          this.handleRoute();
          this.loadVaultHealth();
        });
      } else {
        await this.loadVaultNotes();
        this.buildFileTree();
        this.setupHoverLinkPreviews();
        this.setupMediaPreview();
        this.setupGraph();
        this.handleRoute();
        this.loadVaultHealth();
      }

      window.addEventListener('hashchange', () => {
        this.hideLinkPreview();
        this.handleRoute();
      });
      window.addEventListener('popstate', () => {
        this.hideLinkPreview();
        this.handleRoute();
      });
    }

    applyPreferences() {
      const root = document.documentElement;
      const body = document.body;
      root.setAttribute('data-theme', 'cosmic');
      root.setAttribute('data-theme-mode', this.themeMode);
      body.setAttribute('data-theme', 'cosmic');
      body.setAttribute('data-theme-mode', this.themeMode);

      const modeClass = this.themeMode === 'light' ? 'theme-light' : 'theme-dark';
      root.className = modeClass;
      body.className = modeClass;

      const btnDark = document.getElementById('opt-btn-mode-dark');
      const btnLight = document.getElementById('opt-btn-mode-light');
      if (btnDark && btnLight) {
        if (this.themeMode === 'dark') {
          btnDark.classList.add('active');
          btnLight.classList.remove('active');
        } else {
          btnDark.classList.remove('active');
          btnLight.classList.add('active');
        }
      }

      const leftSidebar = document.getElementById('sidebar-left');
      const rightSidebar = document.getElementById('sidebar-right');
      const btnLeft = document.getElementById('btn-toggle-left');
      const btnRight = document.getElementById('btn-toggle-right');

      if (leftSidebar && btnLeft) {
        if (!this.isLeftOpen) {
          leftSidebar.classList.add('collapsed');
          btnLeft.classList.remove('active');
        } else {
          leftSidebar.classList.remove('collapsed');
          btnLeft.classList.add('active');
        }
        btnLeft.setAttribute('aria-expanded', String(this.isLeftOpen));
        leftSidebar.toggleAttribute('inert', !this.isLeftOpen);
      }

      if (rightSidebar && btnRight) {
        if (!this.isRightOpen) {
          rightSidebar.classList.add('collapsed');
          btnRight.classList.remove('active');
        } else {
          rightSidebar.classList.remove('collapsed');
          btnRight.classList.add('active');
        }
        btnRight.setAttribute('aria-expanded', String(this.isRightOpen));
        rightSidebar.toggleAttribute('inert', !this.isRightOpen);
      }

      const noteContainer = document.getElementById('note-container');
      const btnWidth = document.getElementById('btn-toggle-width');

      if (noteContainer) {
        if (this.isFullWidth) {
          noteContainer.classList.add('full-width-mode');
          noteContainer.classList.remove('readable-line-length');
          if (btnWidth) {
            btnWidth.classList.add('active');
            btnWidth.setAttribute('aria-pressed', 'true');
            btnWidth.setAttribute('title', 'Switch to Readable Column Width');
          }
        } else {
          noteContainer.classList.remove('full-width-mode');
          noteContainer.classList.add('readable-line-length');
          if (btnWidth) {
            btnWidth.classList.remove('active');
            btnWidth.setAttribute('aria-pressed', 'false');
            btnWidth.setAttribute('title', 'Switch to Full Width Layout');
          }
        }
        noteContainer.style.fontSize = '';
      }

      if (this.sidebarGraph) this.sidebarGraph.updateTheme(this.themeMode);
      if (this.modalGraph) this.modalGraph.updateTheme(this.themeMode);

      if (window.ObsidianMermaidRenderer && typeof window.ObsidianMermaidRenderer.rethemeAll === 'function') {
        window.ObsidianMermaidRenderer.rethemeAll(document.getElementById('note-article') || document, this.themeMode === 'dark');
      }

      this.typesetMathJax();

      const mobileBackdrop = document.getElementById('mobile-sidebar-backdrop');
      if (mobileBackdrop) {
        if (window.innerWidth <= 768 && (this.isLeftOpen || this.isRightOpen)) {
          mobileBackdrop.classList.add('is-active');
          mobileBackdrop.setAttribute('aria-hidden', 'false');
        } else {
          mobileBackdrop.classList.remove('is-active');
          mobileBackdrop.setAttribute('aria-hidden', 'true');
        }
      }
    }

    setupUIEventListeners() {
      const mobileBackdrop = document.getElementById('mobile-sidebar-backdrop');
      if (mobileBackdrop) {
        mobileBackdrop.addEventListener('click', () => {
          this.isLeftOpen = false;
          this.isRightOpen = false;
          localStorage.setItem('obsidian_left_open', 'false');
          localStorage.setItem('obsidian_right_open', 'false');
          this.applyPreferences();
        });
      }

      document.getElementById('btn-toggle-left')?.addEventListener('click', (e) => {
        if (e) { e.preventDefault(); e.stopPropagation(); }
        this.isLeftOpen = !this.isLeftOpen;
        if (window.innerWidth <= 768 && this.isLeftOpen) this.isRightOpen = false;
        localStorage.setItem('obsidian_left_open', this.isLeftOpen);
        this.applyPreferences();
      });

      document.getElementById('btn-toggle-right')?.addEventListener('click', (e) => {
        if (e) { e.preventDefault(); e.stopPropagation(); }
        this.isRightOpen = !this.isRightOpen;
        if (window.innerWidth <= 768 && this.isRightOpen) this.isLeftOpen = false;
        localStorage.setItem('obsidian_right_open', this.isRightOpen);
        this.applyPreferences();
        if (this.isRightOpen && this.panelStates.graph && this.sidebarGraph) {
          setTimeout(() => {
            this.sidebarGraph.resize();
            this.sidebarGraph.render();
          }, 260);
        }
      });

      const btnOptions = document.getElementById('btn-workspace-options');
      const optionsMenu = document.getElementById('workspace-options-menu');

      const toggleOptions = (forceState) => {
        if (!optionsMenu) return;
        const isOpen = forceState !== undefined ? forceState : !optionsMenu.classList.contains('is-open');
        if (isOpen) {
          optionsMenu.classList.add('is-open');
          btnOptions?.classList.add('active');
          btnOptions?.setAttribute('aria-expanded', 'true');
        } else {
          optionsMenu.classList.remove('is-open');
          btnOptions?.classList.remove('active');
          btnOptions?.setAttribute('aria-expanded', 'false');
        }
      };

      if (btnOptions) {
        btnOptions.addEventListener('click', (e) => { e.stopPropagation(); toggleOptions(); });
      }

      document.addEventListener('click', (e) => {
        if (optionsMenu && optionsMenu.classList.contains('is-open')) {
          const wrapper = document.querySelector('.options-menu-wrapper');
          if (wrapper && !wrapper.contains(e.target)) toggleOptions(false);
        }
      });

      document.getElementById('opt-btn-mode-dark')?.addEventListener('click', () => {
        this.themeMode = 'dark'; this.theme = 'dark';
        localStorage.setItem('obsidian_theme_mode', 'dark');
        this.applyPreferences();
        this.showToast('Dark mode activated');
      });

      document.getElementById('opt-btn-mode-light')?.addEventListener('click', () => {
        this.themeMode = 'light'; this.theme = 'light';
        localStorage.setItem('obsidian_theme_mode', 'light');
        this.applyPreferences();
        this.showToast('Crisp light mode activated');
      });

      document.getElementById('opt-btn-download-md')?.addEventListener('click', () => {
        toggleOptions(false);
        if (this.activeNoteRawMarkdown && this.getActiveNoteRawUrl()) {
          this.downloadMarkdownFile(this.activeNoteTitle, this.activeNotePath, this.activeNoteRawMarkdown);
        } else {
          this.showToast('No note from this site is currently selected.');
        }
      });

      document.getElementById('opt-btn-copy-raw-link')?.addEventListener('click', () => {
        toggleOptions(false);
        this.copyActiveNoteShareLink();
      });

      document.getElementById('btn-toggle-width')?.addEventListener('click', () => {
        this.isFullWidth = !this.isFullWidth;
        localStorage.setItem('obsidian_full_width', this.isFullWidth);
        this.applyPreferences();
        this.showToast(this.isFullWidth ? 'Full width layout activated' : 'Readable column width activated');
      });

      document.getElementById('btn-collapse-expand-all')?.addEventListener('click', () => {
        const folders = document.querySelectorAll('.nav-folder');
        if (!folders.length) return;
        const allOpen = Array.from(folders).every(f => {
          const ch = f.querySelector('.tree-item-children');
          return ch && !ch.classList.contains('is-hidden');
        });

        folders.forEach(f => {
          const ch = f.querySelector('.tree-item-children');
          const iconEl = f.querySelector('.folder-item .tree-item-icon');
          if (ch) {
            if (allOpen) {
              ch.classList.add('is-hidden');
              iconEl?.classList.add('is-collapsed');
            } else {
              ch.classList.remove('is-hidden');
              iconEl?.classList.remove('is-collapsed');
            }
          }
        });
        this.showToast(allOpen ? 'Collapsed all folders' : 'Expanded all folders');
      });

      const triggerSearch = () => this.openSearchModal();
      document.getElementById('btn-quick-search')?.addEventListener('click', triggerSearch);
      document.getElementById('header-search-bar-trigger')?.addEventListener('click', triggerSearch);
      document.getElementById('header-search-bar-trigger')?.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); triggerSearch(); }
      });

      document.getElementById('btn-vault-health')?.addEventListener('click', () => this.openHealthModal());

      window.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
          e.preventDefault();
          this.openSearchModal();
        }
        if (e.key === 'Escape') {
          this.hideLinkPreview();
          this.closeSearchModal();
          this.closeGraphModal();
        }
      });

      document.getElementById('search-modal-input')?.addEventListener('input', (e) => this.handleSearch(e.target.value));
      document.getElementById('search-scope')?.addEventListener('change', () => this.handleSearch(document.getElementById('search-modal-input')?.value || ''));
      document.getElementById('graph-sidebar-expand')?.addEventListener('click', () => this.openGraphModal());
      document.getElementById('graph-sidebar-global')?.addEventListener('click', () => this.toggleGraphMode());
      document.getElementById('modal-toggle-local-global')?.addEventListener('click', () => this.toggleGraphMode());

      this.setupRightPanelAccordions();
      this.setupTocGlobalControls();

      document.addEventListener('click', (e) => {
        const link = e.target.closest('.internal-link');
        if (link) {
          const href = link.getAttribute('href');
          if (href && href.startsWith('#')) {
            e.preventDefault();
            window.location.hash = href;
          }
        }

        const fnLink = e.target.closest('.footnote-link, .footnote-backref');
        if (fnLink) {
          const hash = fnLink.getAttribute('href');
          if (hash && hash.startsWith('#')) {
            const targetEl = document.getElementById(hash.slice(1));
            if (targetEl) {
              e.preventDefault();
              targetEl.scrollIntoView({ behavior: 'smooth' });
            }
          }
        }

        const heading = e.target.closest('.metadata-properties-heading');
        if (heading) {
          const container = heading.closest('.metadata-container');
          if (container) container.classList.toggle('is-collapsed');
        }
      });
    }

    async handleRoute() {
      if (typeof window !== 'undefined' && window.innerWidth <= 768) {
        if (this.isLeftOpen || this.isRightOpen) {
          this.isLeftOpen = false;
          this.isRightOpen = false;
          this.applyPreferences();
        }
      }

      const rawHash = window.location.hash.slice(1);
      let decodedHash = decodeURIComponent(rawHash).trim();
      let headingAnchor = '';
      if (decodedHash.includes('#')) {
        const parts = decodedHash.split('#');
        decodedHash = parts[0];
        headingAnchor = parts[1];
      }

      let targetNote = decodedHash;
      if (!targetNote) {
        const planetHome = this.allNotes.find(n => n.isHome && !n.path.includes('/'))
                        || this.allNotes.find(n => !n.path.includes('/'))
                        || this.allNotes[0];
        targetNote = planetHome ? planetHome.path : '';
      } else {
        // Strip leading slashes and redundant path prefixes
        targetNote = targetNote.replaceAll('\\', '/').replace(/^\.?\/+/, '');
        targetNote = targetNote.replace(/^note-res\//i, '');

        // Check if hash targets another workspace folder
        const allKnownFolders = ['5th-semester', '4th-semester'];
        if (Array.isArray(this.manifest)) {
          this.manifest.forEach(i => { if (i.planetSlug && !allKnownFolders.includes(i.planetSlug)) allKnownFolders.push(i.planetSlug); });
        }
        const targetParts = targetNote.split('/');
        if (targetParts.length > 1 && allKnownFolders.includes(targetParts[0]) && targetParts[0] !== this.currentFolder) {
          const destFolder = targetParts[0];
          const destRel = targetParts.slice(1).join('/');
          window.location.href = `../${destFolder}/#${encodeURIComponent(destRel)}${headingAnchor ? '#' + headingAnchor : ''}`;
          return;
        }

        if (this.currentFolder && targetNote.toLowerCase().startsWith(this.currentFolder.toLowerCase() + '/')) {
          targetNote = targetNote.slice(this.currentFolder.length + 1);
        }

        // Resilient lookup across all available notes
        const targetClean = targetNote.toLowerCase();
        const targetWithMd = targetClean.endsWith('.md') ? targetClean : `${targetClean}.md`;
        const targetStem = targetClean.replace(/\.md$/i, '').split('/').pop();

        const found = this.allNotes.find(n => {
          const np = (n.path || '').toLowerCase();
          const nStem = (n.fileNameWithoutExt || '').toLowerCase();
          const nOrig = (n.originalName || '').toLowerCase();
          const nTitle = (n.title || '').toLowerCase();
          const nSlug = (n.slugPath || '').toLowerCase();
          return np === targetClean ||
                 np === targetWithMd ||
                 np.endsWith('/' + targetClean) ||
                 np.endsWith('/' + targetWithMd) ||
                 nStem === targetStem ||
                 nOrig === targetStem ||
                 nTitle === targetStem ||
                 nSlug.endsWith('/' + targetClean);
        });

        if (found) {
          targetNote = found.path;
        }
      }

      this.currentPath = targetNote;
      this.highlightActiveTreeItem();
      await this.loadNote(targetNote, headingAnchor);
    }

    async loadNote(relPath, headingAnchor = '') {
      this.hideLinkPreview();
      const container = document.getElementById('note-container');
      if (!container) return;

      container.innerHTML = `
        <div style="display: flex; align-items: center; justify-content: center; height: 300px; color: var(--text-muted); gap: 10px;">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="spin-animation">
            <circle cx="12" cy="12" r="10" stroke-opacity="0.25"></circle>
            <path d="M12 2a10 10 0 0 1 10 10"></path>
          </svg>
          <span>Loading note...</span>
        </div>
      `;

      try {
        let rawMarkdown = this.getNoteFromCache(relPath);
        if (!rawMarkdown) {
          rawMarkdown = await this.prefetchNote(relPath);
          if (!rawMarkdown) throw new Error(`Could not fetch ${relPath}`);
        }

        this.renderMarkdownNote(rawMarkdown, relPath);

        if (headingAnchor) {
          setTimeout(() => {
            const el = document.getElementById(headingAnchor);
            if (el) el.scrollIntoView({ behavior: 'smooth' });
          }, 100);
        }
      } catch (err) {
        this.activeNoteTitle = '';
        this.activeNotePath = '';
        this.activeNoteRawMarkdown = '';
        const homeNote = this.allNotes.find(n => n.isHome) || this.allNotes[0];
        const homeHash = homeNote ? `#${encodeURIComponent(homeNote.path)}` : '#';
        container.innerHTML = `
          <div style="padding: 40px; text-align: center; color: var(--red);">
            <h2>Note Not Found</h2>
            <p style="color: var(--text-muted); margin: 12px 0 24px 0;">Could not locate document: <code>${relPath}</code></p>
            <a href="${homeHash}" class="tool-btn active">Return to Overview</a>
          </div>
        `;
      }
    }

    renderMarkdownNote(rawMarkdown, relPath) {
      this.hideLinkPreview();
      const container = document.getElementById('note-container');
      if (!container) return;

      let frontmatterStr = '';
      let bodyMarkdown = rawMarkdown;

      if (rawMarkdown.startsWith('---')) {
        const fmEnd = rawMarkdown.indexOf('\n---', 3);
        if (fmEnd !== -1) {
          frontmatterStr = rawMarkdown.substring(3, fmEnd);
          bodyMarkdown = rawMarkdown.substring(fmEnd + 4).trim();
        }
      }

      const passMatch = frontmatterStr.match(/pass:\s*(.+)/);
      if (passMatch) {
        const expectedToken = passMatch[1].trim();
        const sessionKey = `gatekeeper_unlocked_${relPath}`;
        if (sessionStorage.getItem(sessionKey) !== 'true') {
          this.triggerGatekeeper(expectedToken, () => {
            sessionStorage.setItem(sessionKey, 'true');
            this.renderMarkdownNote(rawMarkdown, relPath);
          });
          return;
        }
      }

      const frontmatterData = this.parseYamlFrontmatter(frontmatterStr);
      
      const contentHash = this.computeContentHash(bodyMarkdown);
      const cachedRender = this.getRenderCache(relPath, contentHash);

      let contentTitle = '';
      let realFileName = '';
      let propertiesBlockHtml = '';
      let renderedHtml = '';
      let words = 0;
      let readingTime = 1;

      if (cachedRender) {
        contentTitle = cachedRender.contentTitle;
        realFileName = cachedRender.realFileName;
        propertiesBlockHtml = cachedRender.propertiesBlockHtml;
        renderedHtml = cachedRender.renderedHtml;
        words = cachedRender.words;
        readingTime = cachedRender.readingTime;
      } else {
        const noteObj = this.allNotes.find(n => n.path === relPath);
        if (noteObj) {
          contentTitle = noteObj.title; 
        } else if (window.ObsidianWikiLinks) {
          contentTitle = window.ObsidianWikiLinks.resolveSmartLabel(relPath.split('/').pop().replace(/\.md$/i, ''), null, null, this.manifest, this.nameMap, this.vaultLookup);
        } else {
          contentTitle = relPath.split('/').pop().replace(/\.md$/i, '').replace(/-/g, ' ');
        }
        realFileName = noteObj ? noteObj.originalName : contentTitle;

        propertiesBlockHtml = this.renderPropertiesBlock(frontmatterData);
        words = bodyMarkdown.trim().split(/\s+/).length;
        readingTime = Math.ceil(words / 200);

        let processed = this.preprocessObsidianMarkdown(bodyMarkdown);
        this._headingSlugCounts = new Map();
        renderedHtml = marked.parse(processed);
        renderedHtml = this.postprocessObsidianHtml(renderedHtml);

        this.setRenderCache(relPath, contentHash, {
          contentTitle,
          realFileName,
          propertiesBlockHtml,
          renderedHtml,
          words,
          readingTime
        });
      }

      this.activeNoteTitle = contentTitle;
      this.activeNotePath = relPath;
      this.activeNoteRawMarkdown = rawMarkdown;
      this.activeNoteBodyMarkdown = bodyMarkdown;
      this.activeNoteOriginalName = realFileName;

      const rtVal = document.getElementById('reading-time-val');
      if (rtVal) rtVal.textContent = `${readingTime} min read`;
      const wcVal = document.getElementById('word-count-val');
      if (wcVal) wcVal.textContent = `${words.toLocaleString()} words`;
      const floatingMeta = document.getElementById('floating-note-meta');
      if (floatingMeta) {
        floatingMeta.style.display = 'inline-flex';
        floatingMeta.classList.add('is-visible');
      }

      container.innerHTML = `
        <article class="markdown-rendered" id="note-article">
          <div class="note-real-filename" style="font-family: var(--font-mono); color: var(--text-muted); font-size: 0.85rem; margin-bottom: 8px;">${this.escapeHtml(realFileName)}</div>
          <h1 class="inline-title">${this.escapeHtml(contentTitle)}</h1>
          ${propertiesBlockHtml}
          ${renderedHtml}
        </article>
      `;

      this.setupReadingTimeTracking(readingTime, words);
      this.wrapMarkdownTables();
      this.initInteractiveWidgets();
      this.typesetMathJax();
      this.buildTableOfContents();
      this.enhancePyqTools(relPath, bodyMarkdown);
      this.buildBacklinks(relPath);
      
      this.updateBreadcrumbs(this.formatFolderTitle(this.currentFolder), realFileName);
      if (this.sidebarGraph) this.sidebarGraph.updateFocus(relPath, this.graphMode);
    }

    wrapMarkdownTables() {
      const article = document.getElementById('note-article');
      if (!article) return;
      article.querySelectorAll('table').forEach(table => {
        if (table.closest('.table-scroll-wrapper, .accounting-table-wrapper, .latex-table-wrapper')) return;
        const wrapper = document.createElement('div');
        wrapper.className = 'table-scroll-wrapper';
        table.parentNode.insertBefore(wrapper, table);
        wrapper.appendChild(table);
      });
      if (window.ObsidianExtendedMarkdown && typeof window.ObsidianExtendedMarkdown.groupFinancialTableHeaders === 'function') {
        window.ObsidianExtendedMarkdown.groupFinancialTableHeaders(article);
      }
    }

    setupRightPanelAccordions() {
      const configs = [
        { key: 'graph', sectionId: 'graph-section', btnId: 'btn-panel-graph', storageKey: 'obsidian_panel_graph_open' },
        { key: 'toc', sectionId: 'outline', btnId: 'btn-panel-toc', storageKey: 'obsidian_panel_toc_open' },
        { key: 'backlinks', sectionId: 'backlinks-section', btnId: 'btn-panel-backlinks', storageKey: 'obsidian_panel_backlinks_open' }
      ];

      configs.forEach(({ key, sectionId, btnId, storageKey }) => {
        const section = document.getElementById(sectionId);
        const btn = document.getElementById(btnId);
        if (!section || !btn) return;

        const applyState = (isOpen) => {
          section.classList.toggle('is-collapsed', !isOpen);
          btn.setAttribute('aria-expanded', String(isOpen));
          if (key === 'graph' && this.sidebarGraph) {
            this.sidebarGraph.setPaused(!isOpen);
            if (isOpen && this.isRightOpen) {
              requestAnimationFrame(() => {
                this.sidebarGraph.resize();
                this.sidebarGraph.updateFocus(this.currentPath, this.graphMode);
              });
            }
          }
        };

        applyState(Boolean(this.panelStates[key]));

        if (!btn._accordionBound) {
          btn._accordionBound = true;
          btn.addEventListener('click', () => {
            const next = !this.panelStates[key];
            this.panelStates[key] = next;
            localStorage.setItem(storageKey, String(next));
            applyState(next);
          });
        }
      });
    }

    hideLinkPreview() {
      if (typeof this._hideLinkPreview === 'function') {
        this._hideLinkPreview();
        return;
      }
      this._previewReqId = (this._previewReqId || 0) + 1;
      const previewEl = document.getElementById('obsidian-hover-preview');
      if (previewEl) {
        previewEl.classList.remove('is-visible', 'is-pinned');
        previewEl.style.display = 'none';
      }
    }

    typesetMathJax() {
      const article = document.getElementById('note-article');
      if (!article) return;

      // Strictly isolate: target ONLY unrendered MathJax elements
      // Never touches code blocks, inline code, Mermaid diagrams, already-rendered KaTeX, or native LaTeX tables
      const mathElements = Array.from(article.querySelectorAll('.math-mathjax:not([data-mathjax-rendered="true"]):not([data-latex-table="true"])'));
      if (mathElements.length === 0) return;

      // Explicit failure check
      if (!window.MathJax || typeof window.MathJax.typesetPromise !== 'function' || window.__MATHJAX_FAILED__) {
        if (window.ObsidianMathRenderer && typeof window.ObsidianMathRenderer.handleMathJaxFailure === 'function') {
          window.ObsidianMathRenderer.handleMathJaxFailure(article, 'MathJax unavailable');
        }
        return;
      }

      const t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : 0;
      window.MathJax.typesetPromise(mathElements).then(() => {
        mathElements.forEach(el => el.setAttribute('data-mathjax-rendered', 'true'));
        if (t0 > 0) {
          const elapsed = Math.round((performance.now() - t0) * 10) / 10;
          // Performance diagnostics without exposing raw user content
          console.debug(`[Math Engine] Typeset ${mathElements.length} MathJax formula(s) in ${elapsed}ms`);
        }
      }).catch((error) => {
        // Safe diagnostics on error without leaking user content
        console.warn(`[Math Engine] MathJax typeset encountered an issue on ${mathElements.length} formula(s):`, error?.message || 'Syntax error');
        if (window.ObsidianMathRenderer && typeof window.ObsidianMathRenderer.handleMathJaxFailure === 'function') {
          window.ObsidianMathRenderer.handleMathJaxFailure(article, error?.message || 'Typeset error');
        }
      });
    }

    healListBlockquotes(text) {
      if (!text || typeof text !== 'string') return text;
      const lines = text.split('\n');
      const result = [];

      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        // Matches list items that are part markers alone on a line: e.g. - (c), - **(a)**, - 1., - i.
        const parentListMatch = line.match(/^([ \t]*[-*+]\s+(?:\*\*)?(?:\([a-zA-Z0-9]+\)|[a-zA-Z0-9]+[\.\)])(?:\*\*)?\s*)$/);

        if (parentListMatch) {
          result.push(line);
          let j = i + 1;
          // If followed immediately by an unindented blockquote line (> ...)
          if (j < lines.length && /^[ \t]*>/.test(lines[j])) {
            while (j < lines.length) {
              const nextLine = lines[j];
              // If next line is a sibling root list item with content, stop
              if (/^[ \t]*[-*+]\s+(?:\*\*)?(?:\([a-zA-Z0-9]+\)|[a-zA-Z0-9]+[\.\)])(?:\*\*)?\s+[^\n]/.test(nextLine) && !nextLine.startsWith('    ')) {
                break;
              }
              if (/^#{1,6}\s+/.test(nextLine) || /^---/.test(nextLine)) {
                break;
              }

              if (/^[ \t]*>/.test(nextLine)) {
                result.push('  ' + nextLine.trimStart());
                j++;
              } else if (/^[ \t]{2,}[-*+]/.test(nextLine) || /^[ \t]*[-*+]\s+[ivxlcdmIVXLCDM0-9]+[\.\)]/.test(nextLine)) {
                result.push('  ' + nextLine.trimStart());
                j++;
              } else if (nextLine.trim() === '') {
                result.push('');
                j++;
              } else {
                break;
              }
            }
            i = j - 1;
          }
          continue;
        }
        result.push(line);
      }

      return result.join('\n');
    }

    preprocessObsidianMarkdown(text) {
      if (window.ObsidianMathRenderer) window.ObsidianMathRenderer.reset();
      if (window.ObsidianCallouts) window.ObsidianCallouts.reset();
      if (window.ObsidianWikiLinks) window.ObsidianWikiLinks.reset();

      // Isolate fenced code blocks (``` or ~~~, including empty fences) and inline code before any Markdown/math mutations
      const codeBlocksMap = new Map();
      let codeBlockIdx = 0;
      {
        const lines = text.split('\n');
        const shielded = [];
        let i = 0;
        while (i < lines.length) {
          const open = lines[i].replace(/\r$/, '').match(/^([ \t]*)(`{3,}|~{3,})(.*)$/);
          if (open) {
            const fenceChar = open[2][0];
            const minLen = open[2].length;
            const block = [lines[i++]];
            const closeRe = new RegExp(`^[ \\t]*${fenceChar}{${minLen},}[ \\t]*$`);
            while (i < lines.length) {
              const cur = lines[i++];
              block.push(cur);
              if (closeRe.test(cur.replace(/\r$/, ''))) break;
            }
            const token = `@@OBS_FENCED_BLOCK_${codeBlockIdx++}@@`;
            codeBlocksMap.set(token, block.join('\n'));
            shielded.push(token);
          } else {
            shielded.push(lines[i++]);
          }
        }
        text = shielded.join('\n');
      }
      text = text.replace(/`[^`\n\r]+`/g, (match) => {
        const token = `@@OBS_INLINE_CODE_${codeBlockIdx++}@@`;
        codeBlocksMap.set(token, match);
        return token;
      });

      if (window.ObsidianCallouts) text = window.ObsidianCallouts.autoHealCallouts(text);

      // Heal list items that have attached unindented blockquotes and sub-items (e.g. - (c) followed by > quote and - i. sublist)
      text = this.healListBlockquotes(text);

      // Apply extended markdown preprocessor (Required/Instructions spacing, outline lists, etc.)
      if (window.ObsidianExtendedMarkdown) {
        text = window.ObsidianExtendedMarkdown.preprocess(text);
      }

      // Require whitespace later in the heading line to avoid corrupting single-token Obsidian tags (e.g. #review)
      text = text.replace(/^(#{1,6})([^ \s#\n\r].*?\s+.*)$/gm, '$1 $2');

      // Ensure blockquotes and callouts following paragraphs start on their own block
      text = text.replace(/([^\n\r])\r?\n(>[ \t]*[^\n\r]+)/g, '$1\n\n$2');

      // Table boundaries are normalized safely line-by-line in ExtendedMarkdown.ensureTableBoundaries
      if (!window.ObsidianExtendedMarkdown) {
        text = text.replace(/([^\n\r|])\r?\n([ \t]*\|[^\n\r]+\|\r?\n[ \t]*\|[\s\-:|]+\|)/g, '$1\n\n$2');
        text = text.replace(/([^\n\r|])\r?\n(>[ \t]*\|[^\n\r]+\|\r?\n>[ \t]*\|[\s\-:|]+\|)/g, '$1\n\n$2');
      }

      text = text.replace(/%%[\s\S]*?%%/g, '');

      if (window.ObsidianCallouts) {
        text = window.ObsidianCallouts.processCallouts(text, codeBlocksMap);
      }

      if (window.ObsidianMathRenderer) {
        text = window.ObsidianMathRenderer.extractAndTokenize(text);
      }

      if (window.ObsidianWikiLinks) {
        text = window.ObsidianWikiLinks.extractFootnotes(text);
        text = window.ObsidianWikiLinks.processMarkdownFeatures(text, {
          currentFolder: this.currentFolder,
          currentPath: this.currentPath,
          manifest: this.manifest,
          vaultLookup: this.vaultLookup,
          nameMap: this.nameMap,
          allNotes: this.allNotes
        });
      }

      for (const [token, codeContent] of codeBlocksMap.entries()) {
        text = text.replaceAll(token, () => codeContent);
      }

      return text;
    }

    postprocessObsidianHtml(html) {
      if (window.ObsidianCallouts) {
        html = window.ObsidianCallouts.postprocessHtml(html);
      }

      if (window.ObsidianMathRenderer) {
        html = window.ObsidianMathRenderer.restoreTokens(html);
      }

      if (window.ObsidianWikiLinks) {
        html += window.ObsidianWikiLinks.renderFootnotesHtml();
      }

      if (window.ObsidianExtendedMarkdown) {
        html = window.ObsidianExtendedMarkdown.postprocess(html);
      }

      html = html.replace(/<h([1-6])([^>]*)id="([^"]*)"([^>]*)>/gi, (match, level, before, id, after) => {
        let cleanId = id.replace(/-?katex_(inline|block)_\d+/gi, '').replace(/-+$/, '').replace(/^-+/, '');
        if (!cleanId) cleanId = `heading-${level}`;
        return `<h${level}${before}id="${cleanId}"${after}>`;
      });

      html = html.replaceAll('&#36;', '$');
      return html;
    }

    async initInteractiveWidgets() {
      document.querySelectorAll('#note-container a.internal-link, #note-container a[href^="#"]').forEach(link => {
        const href = link.getAttribute('href');
        if (href && href.startsWith('#') && !href.startsWith('#fn-') && !href.startsWith('#fnref-')) {
          const rawTarget = decodeURIComponent(href.slice(1)).split('#')[0];
          if (rawTarget) {
            link.addEventListener('mouseenter', () => this.prefetchNote(rawTarget), { passive: true });
            link.addEventListener('touchstart', () => this.prefetchNote(rawTarget), { passive: true });
          }
        }
      });

      if (window.ObsidianCallouts) {
        window.ObsidianCallouts.initInteractions(document.getElementById('note-article') || document);
      }

      if (window.ObsidianMermaidRenderer && typeof window.ObsidianMermaidRenderer.renderAll === 'function') {
        window.ObsidianMermaidRenderer.renderAll(document.getElementById('note-article') || document, this.themeMode === 'dark');
      }

      if (window.ObsidianMediaPreview) {
        window.ObsidianMediaPreview.attachCornerButtons(document.getElementById('note-article') || document);
      }
    }

    async buildBacklinks(currentRelPath) {
      const backlinksContainer = document.getElementById('backlinks-container');
      const backlinksSection = document.getElementById('backlinks-section');
      if (!backlinksContainer) return;
      if (backlinksSection) backlinksSection.style.display = 'block';

      const stem = currentRelPath.replace(/\.md$/i, '').split('/').pop().toLowerCase();
      const currentNoteObj = this.allNotes.find(n => n.path === currentRelPath);
      const currentTitle = (currentNoteObj?.title || stem).toLowerCase();
      const backlinks = [];

      for (const note of this.allNotes) {
        if (note.path === currentRelPath) continue;
        const content = this.getNoteFromCache(note.path);

        if (content) {
          const lower = content.toLowerCase();
          const matchesStem = lower.includes(`[[${stem}`) || lower.includes(`[[${stem.replace(/-/g, ' ')}`);
          const matchesTitle = lower.includes(`[[${currentTitle}`);
          const matchesRel = lower.includes(currentRelPath.toLowerCase());

          if (matchesStem || matchesTitle || matchesRel) {
            let snippet = '';
            const matchKeyword = matchesStem ? stem : (matchesTitle ? currentTitle : currentRelPath.toLowerCase());
            const idx = lower.indexOf(matchKeyword);
            if (idx !== -1) {
              const start = Math.max(0, idx - 40);
              const end = Math.min(content.length, idx + 80);
              snippet = (start > 0 ? '...' : '') + content.substring(start, end).replace(/[#*`_\[\]]/g, '').trim() + '...';
            }
            backlinks.push({
              note: note,
              snippet: snippet || 'Linked in note'
            });
          }
        }
      }

      const backlinksBadge = document.getElementById('backlinks-count-badge');
      if (backlinksBadge) {
        backlinksBadge.textContent = backlinks.length > 0 ? String(backlinks.length) : '';
      }

      if (backlinks.length === 0) {
        backlinksContainer.innerHTML = '<div class="backlinks-empty">No linked references to this note yet.</div>';
      } else {
        backlinksContainer.innerHTML = backlinks.map(b => `
          <a href="#${encodeURIComponent(b.note.path)}" class="backlink-item" data-note-path="${this.escapeHtml(b.note.path)}">
            <div class="backlink-title">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path>
                <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path>
              </svg>
              <span>${this.escapeHtml(b.note.title)}</span>
            </div>
            <div class="backlink-snippet">${this.escapeHtml(b.snippet)}</div>
          </a>
        `).join('');

        backlinksContainer.querySelectorAll('.backlink-item').forEach(el => {
          const p = el.dataset.notePath;
          if (p) {
            el.addEventListener('mouseenter', () => this.prefetchNote(p), { passive: true });
            el.addEventListener('touchstart', () => this.prefetchNote(p), { passive: true });
          }
        });
      }
    }

    setupTocGlobalControls() {
      const btnToggleAll = document.getElementById('btn-toc-collapse-expand-all');
      if (btnToggleAll && !btnToggleAll._bound) {
        btnToggleAll._bound = true;
        btnToggleAll.addEventListener('click', () => {
          const allChildren = document.querySelectorAll('#toc-container .toc-children');
          const allTwists = document.querySelectorAll('#toc-container .toc-twisty-btn');
          if (!allChildren.length) return;

          const allOpen = Array.from(allChildren).every(el => !el.classList.contains('is-collapsed'));
          allChildren.forEach(el => el.classList.toggle('is-collapsed', allOpen));
          allTwists.forEach(btn => {
            btn.classList.toggle('is-collapsed', allOpen);
            btn.setAttribute('aria-expanded', !allOpen);
          });
          this.showToast(allOpen ? 'Collapsed all subsections' : 'Expanded all subsections');
        });
      }

      const btnSearchToggle = document.getElementById('btn-toc-search-toggle');
      const searchBar = document.getElementById('toc-search-bar');
      const filterInput = document.getElementById('toc-filter-input');
      const filterClear = document.getElementById('btn-toc-filter-clear');

      if (btnSearchToggle && searchBar && !btnSearchToggle._bound) {
        btnSearchToggle._bound = true;
        btnSearchToggle.addEventListener('click', () => {
          searchBar.classList.toggle('is-hidden');
          btnSearchToggle.classList.toggle('active', !searchBar.classList.contains('is-hidden'));
          if (!searchBar.classList.contains('is-hidden')) filterInput?.focus();
          else if (filterInput) {
            filterInput.value = '';
            this.filterTocHeadings('');
          }
        });
      }

      if (filterInput && !filterInput._bound) {
        filterInput._bound = true;
        filterInput.addEventListener('input', (e) => this.filterTocHeadings(e.target.value));
      }

      if (filterClear && filterInput && !filterClear._bound) {
        filterClear._bound = true;
        filterClear.addEventListener('click', () => {
          filterInput.value = '';
          this.filterTocHeadings('');
          filterInput.focus();
        });
      }
    }

    filterTocHeadings(query) {
      const q = (query || '').trim().toLowerCase();
      const tocNodes = document.querySelectorAll('#toc-container .toc-node');
      if (!tocNodes.length) return;

      if (!q) {
        tocNodes.forEach(node => {
          node.classList.remove('is-filtered-out');
          const link = node.querySelector(':scope > .toc-node-self > .toc-link');
          const labelEl = link?.querySelector('.toc-link-text') || link;
          if (labelEl && link?._rawText) labelEl.textContent = link._rawText;
        });
        return;
      }

      tocNodes.forEach(node => {
        const link = node.querySelector(':scope > .toc-node-self > .toc-link');
        if (!link) return;
        const labelEl = link.querySelector('.toc-link-text') || link;
        if (!link._rawText) link._rawText = labelEl.textContent;
        const text = link._rawText;
        const matches = text.toLowerCase().includes(q);

        if (matches) {
          node.classList.remove('is-filtered-out');
          const safeText = this.escapeHtml(text);
          const safeQ = this.escapeHtml(q).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
          const reg = new RegExp(`(${safeQ})`, 'gi');
          labelEl.innerHTML = safeText.replace(reg, '<mark class="toc-match">$1</mark>');
          let parent = node.parentElement;
          while (parent && parent.id !== 'toc-container') {
            if (parent.classList.contains('toc-children')) {
              parent.classList.remove('is-collapsed');
              const parentTwist = parent.parentElement?.querySelector(':scope > .toc-node-self > .toc-twisty-btn');
              if (parentTwist) {
                parentTwist.classList.remove('is-collapsed');
                parentTwist.setAttribute('aria-expanded', 'true');
              }
            }
            if (parent.classList.contains('toc-node')) parent.classList.remove('is-filtered-out');
            parent = parent.parentElement;
          }
        } else {
          const childMatches = Array.from(node.querySelectorAll('.toc-link')).some(cl => {
            const clLabel = cl.querySelector('.toc-link-text') || cl;
            const cText = cl._rawText || clLabel.textContent;
            return cText.toLowerCase().includes(q);
          });
          if (childMatches) {
            node.classList.remove('is-filtered-out');
            labelEl.textContent = text;
          } else {
            node.classList.add('is-filtered-out');
            labelEl.textContent = text;
          }
        }
      });
    }

    buildTableOfContents() {
      const tocContainer = document.getElementById('toc-container');
      const tocBadge = document.getElementById('toc-count-badge');
      const article = document.getElementById('note-article');
      if (!tocContainer || !article) return;

      const allHeadings = Array.from(article.querySelectorAll('h1, h2, h3, h4, h5, h6'))
        .filter(h => !h.closest('.callout, blockquote'));
      const nonTitleHeadings = allHeadings.filter(h => !h.classList.contains('inline-title'));
      const headings = nonTitleHeadings.length > 0 ? nonTitleHeadings : allHeadings;

      if (tocBadge) {
        tocBadge.textContent = headings.length > 0 ? String(headings.length) : '';
      }

      if (this._tocScrollCleanup) {
        this._tocScrollCleanup();
        this._tocScrollCleanup = null;
      }

      if (headings.length === 0) {
        tocContainer.innerHTML = '<div style="padding: 8px 4px; font-size: 0.78rem; color: var(--text-faint);">No headings in this document.</div>';
        return;
      }

      const root = { depth: 0, children: [] };
      const stack = [root];

      const seenIds = new Map();
      const nodeById = new Map();
      headings.forEach((h, index) => {
        const headingText = (h.getAttribute('data-heading') || h.innerText || '')
          .replace(/^#{1,6}[ \t]+/, '')
          .replace(/[ \t]+#+[ \t]*$/, '')
          .replace(/\s+/g, ' ')
          .trim();
        const rawId = h.id || `heading-${index}-${headingText.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')}`;
        const count = seenIds.get(rawId) || 0;
        seenIds.set(rawId, count + 1);
        const uniqueId = count === 0 ? rawId : `${rawId}-${count + 1}`;
        h.id = uniqueId;
        const depth = parseInt(h.tagName.substring(1), 10);
        const node = { id: uniqueId, text: headingText, depth: depth, element: h, children: [] };
        nodeById.set(uniqueId, node);

        while (stack.length > 1 && stack[stack.length - 1].depth >= depth) stack.pop();
        stack[stack.length - 1].children.push(node);
        stack.push(node);
      });

      const renderTocNodes = (nodes) => {
        let html = '';
        nodes.forEach(node => {
          const hasChildren = node.children && node.children.length > 0;
          html += `<div class="toc-node" data-depth="${node.depth}" data-heading-id="${this.escapeHtml(node.id)}">`;
          html += `<div class="toc-node-self">`;
          if (hasChildren) {
            html += `
              <button type="button" class="toc-twisty-btn" title="Toggle subsection" aria-expanded="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                  <polyline points="6 9 12 15 18 9"></polyline>
                </svg>
              </button>
            `;
          } else {
            html += `<span class="toc-twist-spacer" aria-hidden="true"></span>`;
          }
          const hashes = '#'.repeat(Math.min(6, Math.max(1, node.depth)));
          html += `<a href="#${encodeURIComponent(node.id)}" data-heading-id="${this.escapeHtml(node.id)}" data-depth="${node.depth}" class="toc-link depth-${node.depth}" title="${this.escapeHtml(node.text)}"><span class="toc-hash-indicator depth-${node.depth}" aria-hidden="true">${hashes}</span><span class="toc-link-text">${this.escapeHtml(node.text)}</span></a>`;
          html += `</div>`;
          if (hasChildren) html += `<div class="toc-children">${renderTocNodes(node.children)}</div>`;
          html += `</div>`;
        });
        return html;
      };

      tocContainer.innerHTML = `<nav class="toc-nav" aria-label="Table of contents">${renderTocNodes(root.children)}</nav>`;

      tocContainer.querySelectorAll('.toc-twisty-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          const parentNode = btn.closest('.toc-node');
          const childrenContainer = parentNode?.querySelector(':scope > .toc-children');
          if (childrenContainer) {
            const isCollapsed = childrenContainer.classList.toggle('is-collapsed');
            btn.classList.toggle('is-collapsed', isCollapsed);
            btn.setAttribute('aria-expanded', String(!isCollapsed));
          }
        });
      });

      const tocLinks = Array.from(tocContainer.querySelectorAll('.toc-link'));
      const setActiveLink = (activeId, scrollSidebar = false) => {
        let activeEl = null;
        tocLinks.forEach(link => {
          const isMatch = link.getAttribute('data-heading-id') === activeId;
          link.classList.toggle('is-active', isMatch);
          if (isMatch) activeEl = link;
        });

        if (activeEl && scrollSidebar && this.isRightOpen && this.panelStates.toc) {
          const scroller = document.getElementById('right-sidebar-scrollable');
          if (scroller) {
            const scrollerRect = scroller.getBoundingClientRect();
            const linkRect = activeEl.getBoundingClientRect();
            if (linkRect.top < scrollerRect.top + 36 || linkRect.bottom > scrollerRect.bottom - 36) {
              activeEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
            }
          }
        }
      };

      tocLinks.forEach(link => {
        const labelEl = link.querySelector('.toc-link-text') || link;
        link._rawText = labelEl.textContent;
        const headingId = link.getAttribute('data-heading-id');
        link._targetEl = nodeById.get(headingId)?.element || null;
        link.addEventListener('click', (e) => {
          e.preventDefault();
          const targetEl = link._targetEl || document.getElementById(headingId);
          if (targetEl) {
            setActiveLink(headingId, false);
            targetEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
            if (typeof window !== 'undefined' && window.innerWidth <= 768) {
              this.isRightOpen = false;
              this.applyPreferences();
            }
          }
        });
      });

      const filterInput = document.getElementById('toc-filter-input');
      if (filterInput && filterInput.value) this.filterTocHeadings(filterInput.value);

      if (this._tocObserver) {
        this._tocObserver.disconnect();
        this._tocObserver = null;
      }

      const viewport = document.getElementById('note-viewport');
      let lastActiveId = '';
      let rafPending = false;

      const updateActiveHeading = (scrollSidebar = true) => {
        rafPending = false;
        const vpTop = viewport ? viewport.getBoundingClientRect().top : 0;
        const threshold = vpTop + 110;
        let activeId = headings[0].id;

        for (const h of headings) {
          const rect = h.getBoundingClientRect();
          if (rect.top <= threshold) {
            activeId = h.id;
          } else {
            break;
          }
        }

        if (activeId !== lastActiveId) {
          lastActiveId = activeId;
          setActiveLink(activeId, scrollSidebar);
        }
      };

      const onScroll = () => {
        if (!rafPending) {
          rafPending = true;
          requestAnimationFrame(() => updateActiveHeading(true));
        }
      };

      if (viewport) viewport.addEventListener('scroll', onScroll, { passive: true });
      window.addEventListener('scroll', onScroll, { passive: true });
      window.addEventListener('resize', onScroll, { passive: true });

      this._tocScrollCleanup = () => {
        if (viewport) viewport.removeEventListener('scroll', onScroll);
        window.removeEventListener('scroll', onScroll);
        window.removeEventListener('resize', onScroll);
      };

      requestAnimationFrame(() => updateActiveHeading(false));
    }

    setupHoverLinkPreviews() {
      let previewEl = document.getElementById('obsidian-hover-preview');
      if (!previewEl) {
        previewEl = document.createElement('div');
        previewEl.id = 'obsidian-hover-preview';
        previewEl.style.display = 'none';
        document.body.appendChild(previewEl);
      }

      this.isPreviewPinned = false;
      let hideTimeout = null;
      let dismissTimeout = null;
      let activeLink = null;

      const hideImmediately = () => {
        this._previewReqId = (this._previewReqId || 0) + 1;
        this.isPreviewPinned = false;
        activeLink = null;
        clearTimeout(hideTimeout);
        clearTimeout(dismissTimeout);
        previewEl.classList.remove('is-visible', 'is-pinned');
        previewEl.style.display = 'none';
      };

      this._hideLinkPreview = hideImmediately;

      const showPreview = async (targetPath, linkText, rawHref, e, linkEl) => {
        clearTimeout(hideTimeout);
        if (!targetPath && !rawHref) return;
        const reqId = (this._previewReqId || 0) + 1;
        this._previewReqId = reqId;
        activeLink = linkEl || null;

        const isExternal = Boolean(rawHref && (rawHref.startsWith('http://') || rawHref.startsWith('https://')));
        let title = linkText || 'Embedded Link';
        let bodyHtml = '';

        if (isExternal) {
          let domain = 'external';
          try { domain = new URL(rawHref).hostname.replace(/^www\./, ''); } catch (err) {}
          title = linkText || domain;
          bodyHtml = `
            <div style="font-size: 0.85rem; font-weight: 600; color: var(--text-normal); margin-bottom: 4px;">${this.escapeHtml(title)}</div>
            <div style="font-size: 0.76rem; color: var(--text-muted); word-break: break-all; margin-bottom: 10px;">${this.escapeHtml(rawHref)}</div>
            <a href="${this.escapeHtml(rawHref)}" target="_blank" rel="noopener noreferrer" style="display: inline-flex; align-items: center; gap: 4px; padding: 4px 10px; font-size: 0.76rem; background: var(--interactive-accent-subtle); color: var(--interactive-accent); border-radius: 4px; text-decoration: none; font-weight: 600;">
              <span>Open Link in New Tab</span>
            </a>
          `;
        } else {
          const cleanPath = (targetPath || '').replace(/^#/, '').replace(/^\.\//, '');
          const note = this.allNotes.find(n => {
            const nTitle = n.originalName || n.title || n.fileNameWithoutExt || '';
            return n.path === cleanPath || n.path.endsWith(cleanPath) || nTitle.toLowerCase() === cleanPath.toLowerCase();
          });
          if (note) {
            title = note.title || note.originalName || note.fileNameWithoutExt || cleanPath;
            const content = await this.prefetchNote(note.path);

            // Abort if superseded, closed, navigated away, or pointer left the link
            if (reqId !== this._previewReqId) return;
            if (!activeLink || !document.body.contains(activeLink)) return;
            if (typeof activeLink.matches === 'function' && !activeLink.matches(':hover')) return;

            let snippetHtml = '<p style="color: var(--text-muted); font-size: 0.8rem; margin: 0;">No preview text available.</p>';
            if (content) {
              const body = content.replace(/^---[\s\S]*?---\s*/, '').trim();
              const headParagraphs = body.split(/\n\s*\n/).filter(p => p.trim().length > 0);
              let headSection = headParagraphs.slice(0, 2).join('\n\n');
              if (headSection.length > 300) headSection = headSection.substring(0, 300) + '...';
              headSection = headSection.replace(/\[\[([^|\]]+)(?:\|([^\]]+))?\]\]/g, (_, target, alias) => alias || target);

              if (typeof marked !== 'undefined') {
                try { snippetHtml = marked.parse(headSection); } catch (err) { snippetHtml = `<p>${this.escapeHtml(headSection)}</p>`; }
              } else snippetHtml = `<p>${this.escapeHtml(headSection)}</p>`;
            }

            bodyHtml = `
              <div class="preview-markdown-head" style="margin-bottom: 10px; font-size: 0.82rem; line-height: 1.55; max-height: 140px; overflow: hidden; position: relative;">
                ${snippetHtml}
              </div>
              <a href="#${encodeURIComponent(note.path)}" class="preview-jump-link" style="display: inline-flex; align-items: center; gap: 4px; padding: 4px 10px; font-size: 0.76rem; background: var(--interactive-accent-subtle); color: var(--interactive-accent); border-radius: 4px; text-decoration: none; font-weight: 600;">
                <span>Jump to Note</span>
              </a>
            `;
          } else {
            title = linkText || 'Internal Reference';
            bodyHtml = `<div style="font-size: 0.8rem; color: var(--text-muted);">Reference: ${this.escapeHtml(targetPath || rawHref)}</div>`;
          }
        }

        if (reqId !== this._previewReqId) return;

        previewEl.innerHTML = `
          <div class="preview-popover-header">
            <div class="preview-popover-title">
              <span class="preview-title-text">${this.escapeHtml(title)}</span>
            </div>
            <div class="preview-popover-actions">
              <button class="preview-action-btn preview-close-btn" type="button" aria-label="Close preview">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
              </button>
            </div>
          </div>
          <div class="preview-popover-body">${bodyHtml}</div>
        `;

        previewEl.querySelector('.preview-close-btn')?.addEventListener('click', (ev) => {
          ev.stopPropagation();
          hideImmediately();
        });

        previewEl.querySelectorAll('.preview-popover-body a').forEach(a => {
          a.addEventListener('click', () => hideImmediately());
        });

        const x = Math.min(window.innerWidth - 360, Math.max(16, e.clientX + 14));
        const y = Math.min(window.innerHeight - 260, Math.max(16, e.clientY + 18));
        previewEl.style.left = `${x}px`;
        previewEl.style.top = `${y}px`;
        previewEl.style.display = 'flex';
        previewEl.classList.add('is-visible');

        clearTimeout(dismissTimeout);
        dismissTimeout = setTimeout(() => {
          if (!this.isPreviewPinned) hideImmediately();
        }, 5000);
      };

      const scheduleHide = () => {
        if (this.isPreviewPinned) return;
        this._previewReqId = (this._previewReqId || 0) + 1;
        activeLink = null;
        clearTimeout(hideTimeout);
        hideTimeout = setTimeout(() => {
          if (!this.isPreviewPinned) hideImmediately();
        }, 160);
      };

      document.addEventListener('mouseover', (e) => {
        const noteArticle = document.getElementById('note-article');
        if (!noteArticle || !noteArticle.contains(e.target)) return;
        const link = e.target.closest('a.internal-link, a[href]');
        if (link && link !== activeLink) {
          const rawHref = link.getAttribute('href') || '';
          const targetPath = link.dataset.notePath || link.dataset.target || rawHref;
          const linkText = link.textContent.trim();
          showPreview(targetPath, linkText, rawHref, e, link);
        }
      });

      document.addEventListener('mouseout', (e) => {
        const noteArticle = document.getElementById('note-article');
        if (!noteArticle || !noteArticle.contains(e.target)) return;
        const link = e.target.closest('a.internal-link, a[href]');
        if (link && (!e.relatedTarget || !link.contains(e.relatedTarget))) {
          scheduleHide();
        }
      });

      // Immediately dismiss preview when clicking any link inside the note or preview
      document.addEventListener('click', (e) => {
        if (e.target.closest('#note-article a, #obsidian-hover-preview .preview-popover-body a')) {
          hideImmediately();
        } else if (!previewEl.contains(e.target)) {
          hideImmediately();
        }
      }, true);

      window.addEventListener('blur', hideImmediately);

      previewEl.addEventListener('mouseenter', () => {
        clearTimeout(hideTimeout);
        clearTimeout(dismissTimeout);
      });

      previewEl.addEventListener('mouseleave', () => {
        clearTimeout(dismissTimeout);
        dismissTimeout = setTimeout(() => hideImmediately(), 900);
      });
    }

    setupMediaPreview() {
      if (window.ObsidianMediaPreview) {
        window.ObsidianMediaPreview.setup();
      }
    }

    parseYamlFrontmatter(frontmatterStr) {
      if (!frontmatterStr || !frontmatterStr.trim()) return {};
      const data = {};
      const lines = frontmatterStr.split('\n');
      let currentKey = null;

      for (let line of lines) {
        line = line.trim();
        if (!line || line.startsWith('#')) continue;

        if (line.startsWith('- ') && currentKey) {
          const itemVal = line.substring(2).trim().replace(/^['"]|['"]$/g, '');
          if (!Array.isArray(data[currentKey])) data[currentKey] = [];
          data[currentKey].push(itemVal);
          continue;
        }

        const colonIdx = line.indexOf(':');
        if (colonIdx !== -1) {
          const key = line.substring(0, colonIdx).trim();
          let valStr = line.substring(colonIdx + 1).trim();
          currentKey = key;

          if (!valStr) {
            data[key] = [];
          } else if (valStr.startsWith('[') && valStr.endsWith(']')) {
            const inner = valStr.substring(1, valStr.length - 1).trim();
            if (inner) {
              data[key] = inner.split(',').map(s => s.trim().replace(/^['"]|['"]$/g, '')).filter(Boolean);
            } else {
              data[key] = [];
            }
          } else {
            valStr = valStr.replace(/^['"]|['"]$/g, '');
            data[key] = valStr;
          }
        }
      }
      return data;
    }

    renderPropertiesBlock(frontmatterData) {
      if (!frontmatterData || typeof frontmatterData !== 'object') return '';
      const EXCLUDED_KEYS = new Set(['pass', 'password', 'secret']);
      const keys = Object.keys(frontmatterData).filter(k => !EXCLUDED_KEYS.has(k.toLowerCase()));
      if (keys.length === 0) return '';

      let html = `<div class="metadata-container is-collapsed">`;
      html += `
        <div class="metadata-properties-heading" tabindex="0">
          <span class="metadata-property-icon" style="margin-right: 4px; display: inline-flex; align-items: center;">
            <svg class="collapse-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="transition: transform 0.2s ease;">
              <polyline points="6 9 12 15 18 9"></polyline>
            </svg>
          </span>
          <span>Properties</span>
        </div>
      `;
      html += `<div class="metadata-properties font-ui-small">`;

      for (const key of keys) {
        const rawVal = frontmatterData[key];
        if (rawVal === undefined || rawVal === null || rawVal === '' || (Array.isArray(rawVal) && rawVal.length === 0)) continue;

        let renderedValHtml = '';
        if (Array.isArray(rawVal)) {
          if (key.toLowerCase() === 'tags' || key.toLowerCase() === 'tag') {
            renderedValHtml = rawVal.map(t => `<span class="metadata-tag">#${this.escapeHtml(String(t).replace(/^#/, ''))}</span>`).join(' ');
          } else {
            renderedValHtml = rawVal.map(v => `<span class="metadata-pill">${this.escapeHtml(String(v))}</span>`).join(' ');
          }
        } else if (typeof rawVal === 'string') {
          renderedValHtml = `<span class="metadata-property-value-text">${this.escapeHtml(rawVal)}</span>`;
        } else {
          renderedValHtml = `<span class="metadata-property-value-text">${this.escapeHtml(String(rawVal))}</span>`;
        }

        html += `
          <div class="metadata-property" data-property-key="${this.escapeHtml(key)}">
            <div class="metadata-property-key">
              <span class="metadata-property-key-text">${this.escapeHtml(key)}</span>
            </div>
            <div class="metadata-property-value">${renderedValHtml}</div>
          </div>
        `;
      }

      html += `</div></div>`;
      return html;
    }

    async loadVaultNotes() {
      const manifestPaths = ['../../site-lib/vault-manifest.json', '../site-lib/vault-manifest.json', './site-lib/vault-manifest.json', 'site-lib/vault-manifest.json', '/site-lib/vault-manifest.json'];
      let manifest = [];
      for (const p of manifestPaths) {
        try {
          const res = await fetch(p);
          if (res.ok) { manifest = await res.json(); break; }
        } catch (e) {}
      }
      this.manifest = manifest;

      const nameMap = {};
      manifest.forEach(item => {
        nameMap[item.slugPath] = item.originalName;
        if (item.type === 'file') {
          const stem = item.slugPath.split('/').pop().replace(/\.md$/i, '');
          nameMap[stem] = item.originalName;
          nameMap[item.originalPath] = item.slugPath;
        }
      });
      this.nameMap = nameMap;

      const pathsToTry = ['../../site-lib/vault-index.json', '../site-lib/vault-index.json', './site-lib/vault-index.json', 'site-lib/vault-index.json', '/site-lib/vault-index.json'];
      for (const p of pathsToTry) {
        try {
          const res = await fetch(p);
          if (res.ok) {
            const data = await res.json();
            if (data.lookup) this.vaultLookup = { ...this.vaultLookup, ...data.lookup };
            break;
          }
        } catch (e) {}
      }

      this.allVaultFiles = manifest.filter(i => i.type === 'file').map(i => i.slugPath);
      this.currentFolder = document.body.dataset.vaultFolder || this.detectCurrentFolder(this.allVaultFiles);

      const notes = manifest.filter(item => item.type === 'file' && item.isMarkdown && item.planetSlug === this.currentFolder).map(item => {
        const slugParts = item.slugPath.split('/');
        const relInFolder = slugParts.slice(1).join('/');
        return {
          path: relInFolder,
          folder: item.planetSlug,
          fileName: slugParts.pop(),
          fileNameWithoutExt: item.originalName,
          title: item.title || item.originalName,
          originalName: item.originalName,
          isHome: item.isHome || false,
          originalPath: item.originalPath,
          slugPath: item.slugPath
        };
      });

      this.allNotes = notes;
      this.buildGraphData();
      this.updateWorkspaceBranding();
      this.enqueueIdlePrefetch(notes.map(n => n.path).slice(0, 15));
    }

    updateWorkspaceBranding() {
      const formatted = this.formatFolderTitle(this.currentFolder);
      const sidebarTitle = document.querySelector('.sidebar-title');
      if (sidebarTitle) sidebarTitle.innerText = `${formatted} Notes`;
      if (!document.title.includes(formatted)) document.title = `BBA ${formatted} — BBA Study`;
    }

    updateBreadcrumbs(folder, fileName) {
      const titleBadge = document.getElementById('header-active-note-title');
      if (titleBadge) {
        let displayName = fileName || 'Overview';
        if (displayName.toLowerCase() === 'index') {
          displayName = `${folder || ''} Overview`.trim() || 'Coursework Overview';
        }
        titleBadge.textContent = displayName;
        titleBadge.title = folder ? `${folder} / ${displayName}` : displayName;
      }
    }

    formatFolderTitle(folderKey) {
      if (window.ObsidianWikiLinks) {
        return window.ObsidianWikiLinks.resolveSmartLabel(null, null, folderKey, this.manifest, this.nameMap, this.vaultLookup);
      }
      return folderKey.replace(/[-_]/g, ' ').split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
    }

    buildGraphData() {
      const nodes = [];
      const links = [];
      const nodeMap = new Map();
      const planetHome = this.allNotes.find(n => n.isHome && !n.path.includes('/'))
                      || this.allNotes.find(n => !n.path.includes('/'))
                      || this.allNotes[0];
      const hubPath = planetHome ? planetHome.path : 'index.md';

      for (const note of this.allNotes) {
        const isIndex = Boolean(note.isHome && !note.path.includes('/'));
        const nodeObj = {
          id: note.path,
          title: note.originalName || note.fileNameWithoutExt,
          nodeType: isIndex ? 'hub' : (note.path.includes('pyq') ? 'pyq' : 'note'),
          radius: isIndex ? 9.5 : 5.5
        };
        nodes.push(nodeObj);
        nodeMap.set(note.path, nodeObj);
      }

      const indexNode = nodeMap.get(hubPath);
      if (indexNode) {
        for (const note of this.allNotes) {
          if (note.path !== hubPath) {
            links.push({ source: hubPath, target: note.path });
          }
        }
      } else if (nodes.length > 1) {
        const firstId = nodes[0].id;
        for (let i = 1; i < nodes.length; i++) {
          links.push({ source: firstId, target: nodes[i].id });
        }
      }

      this.graphData = { nodes, links };
    }

    buildFileTree() {
      const container = document.getElementById('file-tree-container');
      if (!container) return;

      const tree = {};
      for (const note of this.allNotes) {
        const parts = note.path.split('/');
        let current = tree;
        for (let i = 0; i < parts.length - 1; i++) {
          const part = parts[i];
          if (!current[part]) {
            current[part] = { _isFolder: true, _children: {} };
          }
          current = current[part]._children;
        }
        const fileName = parts[parts.length - 1];
        current[fileName] = { _isFolder: false, note: note };
      }

      container.innerHTML = this.renderTreeFolder(tree, '');
      this.setupTreeClickHandlers();
      this.highlightActiveTreeItem();
    }

    renderTreeFolder(folderObj, parentPath) {
      let html = '';
      const entries = Object.keys(folderObj).sort((a, b) => {
        const aIsFolder = folderObj[a]._isFolder;
        const bIsFolder = folderObj[b]._isFolder;
        if (aIsFolder && !bIsFolder) return -1;
        if (!aIsFolder && bIsFolder) return 1;
        return a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' });
      });

      for (const key of entries) {
        const item = folderObj[key];
        const itemPath = parentPath ? `${parentPath}/${key}` : key;

        if (item._isFolder) {
          const folderLabel = window.ObsidianWikiLinks ? window.ObsidianWikiLinks.resolveSmartLabel(null, null, key, this.manifest, this.nameMap, this.vaultLookup) : key;
          html += `
            <div class="nav-folder" data-path="${itemPath}">
              <div class="tree-item-self folder-item" data-folder-path="${itemPath}">
                <span class="tree-item-icon is-collapsed">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <polyline points="6 9 12 15 18 9"></polyline>
                  </svg>
                </span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="opacity: 0.8; margin-right: 2px;">
                  <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>
                </svg>
                <span class="tree-item-title">${this.escapeHtml(folderLabel)}</span>
              </div>
              <div class="tree-item-children is-hidden">
                ${this.renderTreeFolder(item._children, itemPath)}
              </div>
            </div>
          `;
        } else {
          const note = item.note;
          let fileLabel = note.originalName;
          if (fileLabel.toLowerCase() === 'index') fileLabel = 'Overview';
          const homeIcon = note.isHome ? `<svg style="margin-left: 6px; color: var(--interactive-accent); vertical-align: text-bottom;" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path><polyline points="9 22 9 12 15 12 15 22"></polyline></svg>` : '';

          html += `
            <div class="nav-file" data-note-path="${note.path}">
              <a href="#${note.path}" class="tree-item-self note-item" data-note-path="${note.path}">
                <span class="tree-item-icon note-health-icon health-pending" role="img" style="opacity: 0.8;">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>
                </span>
                <span class="tree-item-title">${this.escapeHtml(fileLabel)}${homeIcon}</span>
              </a>
            </div>
          `;
        }
      }
      return html;
    }

    setupTreeClickHandlers() {
      document.querySelectorAll('.tree-item-self.folder-item').forEach(el => {
        el.addEventListener('click', () => {
          const folder = el.closest('.nav-folder');
          const children = folder?.querySelector(':scope > .tree-item-children');
          const icon = el.querySelector('.tree-item-icon');
          if (children) {
            const isHidden = children.classList.toggle('is-hidden');
            if (icon) icon.classList.toggle('is-collapsed', isHidden);
          }
        });
      });

      document.querySelectorAll('.tree-item-self.note-item').forEach(el => {
        const notePath = el.dataset.notePath;
        if (notePath) {
          el.addEventListener('mouseenter', () => this.prefetchNote(notePath), { passive: true });
          el.addEventListener('touchstart', () => this.prefetchNote(notePath), { passive: true });
        }
        el.addEventListener('click', () => {
          if (typeof window !== 'undefined' && window.innerWidth <= 768) {
            this.isLeftOpen = false;
            this.applyPreferences();
          }
        });
      });
    }

    highlightActiveTreeItem() {
      document.querySelectorAll('.nav-folder').forEach(folder => {
        folder.querySelector(':scope > .tree-item-children')?.classList.add('is-hidden');
        folder.querySelector(':scope > .folder-item .tree-item-icon')?.classList.add('is-collapsed');
      });

      document.querySelectorAll('.tree-item-self.note-item').forEach(el => el.classList.remove('is-active'));

      const cleanCurrent = (this.currentPath || '').replace(/^\.?\//, '').toLowerCase();
      let matchedEl = null;

      document.querySelectorAll('.tree-item-self.note-item').forEach(el => {
        const notePath = (el.dataset.notePath || '').replace(/^\.?\//, '').toLowerCase();
        if (notePath === cleanCurrent || notePath.endsWith(`/${cleanCurrent}`) || cleanCurrent.endsWith(`/${notePath}`)) {
          matchedEl = el;
        }
      });

      if (matchedEl) {
        matchedEl.classList.add('is-active');
        let parent = matchedEl.closest('.nav-folder');
        while (parent) {
          parent.querySelector(':scope > .tree-item-children')?.classList.remove('is-hidden');
          parent.querySelector(':scope > .folder-item .tree-item-icon')?.classList.remove('is-collapsed');
          parent = parent.parentElement?.closest('.nav-folder');
        }
        setTimeout(() => {
          if (typeof matchedEl.scrollIntoView === 'function') {
            matchedEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
          }
        }, 50);
      }
    }

    setupGraph() {
      const sidebarCanvas = document.getElementById('graph-canvas');
      if (sidebarCanvas) {
        this.sidebarGraph = new ObsidianGraphRenderer(sidebarCanvas, this.graphData, {
          isMini: true,
          theme: this.theme,
          paused: !this.panelStates.graph,
          onNodeClick: (node) => { window.location.hash = `#${node.id}`; }
        });
        if (this.panelStates.graph) this.sidebarGraph.start();
      }

      const modalCanvas = document.getElementById('graph-canvas-modal');
      if (modalCanvas) {
        this.modalGraph = new ObsidianGraphRenderer(modalCanvas, this.graphData, {
          isMini: false, theme: this.theme,
          onNodeClick: (node) => {
            this.closeGraphModal();
            window.location.hash = `#${node.id}`;
          }
        });
      }
      this.updateGraphModeUI();
    }

    toggleGraphMode() {
      this.graphMode = this.graphMode === 'local' ? 'global' : 'local';
      localStorage.setItem('obsidian_graph_mode', this.graphMode);
      this.updateGraphModeUI();

      if (this.sidebarGraph) this.sidebarGraph.updateFocus(this.currentPath, this.graphMode);
      if (this.modalGraph) this.modalGraph.updateFocus(this.currentPath, this.graphMode);
      this.showToast(`Graph mode: ${this.graphMode === 'local' ? 'Local Neighborhood' : 'Global Vault'}`);
    }

    updateGraphModeUI() {
      const btnGlobal = document.getElementById('graph-sidebar-global');
      const label = document.getElementById('graph-mode-label');
      const modalBtn = document.getElementById('modal-toggle-local-global');

      if (btnGlobal) btnGlobal.classList.toggle('is-active', this.graphMode === 'global');
      if (label) label.innerText = this.graphMode === 'local' ? 'Local' : 'Global';
      if (modalBtn) modalBtn.innerText = this.graphMode === 'local' ? 'Switch to Global Graph' : 'Switch to Local Graph';
    }

    openGraphModal() {
      const modal = document.getElementById('graph-modal');
      if (modal) {
        modal.classList.add('is-open');
        if (this.modalGraph) {
          this.modalGraph.setData(this.graphData);
          this.modalGraph.resize();
          this.modalGraph.updateFocus(this.currentPath, this.graphMode);
          this.modalGraph.start();
        }
      }
    }

    closeGraphModal() {
      const modal = document.getElementById('graph-modal');
      if (modal) {
        modal.classList.remove('is-open');
        if (this.modalGraph) this.modalGraph.stop();
      }
    }

    openSearchModal() {
      const modal = document.getElementById('search-modal');
      const input = document.getElementById('search-modal-input');
      if (modal && input) {
        modal.classList.add('is-open');
        input.value = ''; input.focus();
        this.handleSearch('');
      }
    }

    closeSearchModal() {
      document.getElementById('search-modal')?.classList.remove('is-open');
    }

    highlightSearchMatch(text, query) {
      if (!text) return '';
      const safeText = this.escapeHtml(text);
      if (!query) return safeText;
      const cleanQ = this.escapeHtml(query).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const regex = new RegExp(`(${cleanQ})`, 'gi');
      return safeText.replace(regex, '<span class="search-highlight">$1</span>');
    }

    handleSearch(query) {
      const container = document.getElementById('search-modal-results');
      const scopeEl = document.getElementById('search-scope');
      if (!container) return;

      const q = query.toLowerCase().trim();
      const scope = scopeEl ? scopeEl.value : 'global';

      let pool = this.manifest || [];
      if (scope === 'local') {
        pool = pool.filter(item => item.planetSlug === this.currentFolder);
      }

      const matches = pool.filter(item => {
        if (item.type !== 'file' || !item.isMarkdown) return false;
        if (!q) return true;
        const title = item.title || item.originalName || '';
        return title.toLowerCase().includes(q) || item.originalPath.toLowerCase().includes(q) || item.slugPath.toLowerCase().includes(q);
      }).slice(0, 25);

      if (matches.length === 0) {
        container.innerHTML = '<div style="padding: 24px; text-align: center; color: var(--text-faint);">No matching notes found.</div>';
        return;
      }

      let html = '';
      matches.forEach(item => {
        const displayTitle = item.title || item.originalName;
        const highlightedTitle = this.highlightSearchMatch(displayTitle, q);
        const pathParts = item.originalPath.split('/');
        const breadcrumbs = pathParts.slice(0, -1).join(' > ');
        const highlightedPath = this.highlightSearchMatch(breadcrumbs, q);

        let targetUrl = `#${item.slugPath.split('/').slice(1).join('/')}`;
        const isCross = (item.planetSlug !== this.currentFolder);
        if (isCross) {
          targetUrl = `../${item.planetSlug}/${targetUrl}`;
        }

        html += `
          <div class="search-item" data-target-url="${this.escapeHtml(targetUrl)}" data-cross-folder="${isCross ? 'true' : 'false'}">
            <span class="search-item-title">${highlightedTitle}</span>
            <div class="search-item-path" style="font-size:0.75rem; color:var(--text-muted);">${highlightedPath}</div>
          </div>
        `;
      });
      container.innerHTML = html;

      container.querySelectorAll('.search-item').forEach(el => {
        el.addEventListener('click', () => {
          const url = el.dataset.targetUrl;
          const isCross = el.dataset.crossFolder === 'true';
          if (isCross) window.location.href = url;
          else window.location.hash = url;
          this.closeSearchModal();
        });
      });
    }

    showToast(message) {
      const toast = document.getElementById('toast-notification');
      if (!toast) return;
      toast.innerText = message;
      toast.classList.add('is-visible');
      clearTimeout(this._toastTimeout);
      this._toastTimeout = setTimeout(() => { toast.classList.remove('is-visible'); }, 2400);
    }

    escapeHtml(str) {
      if (!str) return '';
      return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#039;');
    }

    async loadVaultHealth() {
      const pathsToTry = ['../../site-lib/vault-health.json', '../site-lib/vault-health.json', './site-lib/vault-health.json', 'site-lib/vault-health.json', '/site-lib/vault-health.json'];
      let data = null;
      for (const p of pathsToTry) {
        try {
          const res = await fetch(p);
          if (res.ok) { data = await res.json(); break; }
        } catch (e) {}
      }

      if (!data) return;
      this.vaultHealthData = data;
      this.healthIssuesByFile = new Map();
      for (const issue of data.issues || []) {
        const rawKey = String(issue.file || '').replaceAll('\\', '/').replace(/^\.?\/+/, '');
        const cleanKey = rawKey.replace(/^note-res\//i, '');
        const relParts = cleanKey.split('/');
        const inFolder = relParts.length > 1 ? relParts.slice(1).join('/') : cleanKey;
        const baseName = relParts[relParts.length - 1];

        [rawKey, cleanKey, inFolder, baseName].forEach(k => {
          if (!k) return;
          const issues = this.healthIssuesByFile.get(k) || [];
          if (!issues.includes(issue)) issues.push(issue);
          this.healthIssuesByFile.set(k, issues);
        });
      }
      this.updateNoteHealthBadges();

      const badge = document.getElementById('vault-health-badge');
      if (badge && data.summary) {
        badge.innerText = `${data.summary.healthScore}%`;
        badge.classList.toggle('has-warnings', data.summary.totalIssues > 0 && data.summary.cleanFiles < data.summary.totalFiles);
      }
    }

    navigateToIssue(filePath, line = 1) {
      if (!filePath) return;
      this.closeHealthModal();

      let decoded = decodeURIComponent(filePath).replaceAll('\\', '/').replace(/^\.?\/+/, '');
      decoded = decoded.replace(/^note-res\//i, '');

      const parts = decoded.split('/');
      const allKnownFolders = ['5th-semester', '4th-semester'];
      if (Array.isArray(this.manifest)) {
        this.manifest.forEach(i => { if (i.planetSlug && !allKnownFolders.includes(i.planetSlug)) allKnownFolders.push(i.planetSlug); });
      }

      let targetFolder = this.currentFolder;
      let relInFolder = decoded;

      if (parts.length > 1 && allKnownFolders.includes(parts[0])) {
        targetFolder = parts[0];
        relInFolder = parts.slice(1).join('/');
      }

      if (targetFolder && targetFolder !== this.currentFolder) {
        window.location.href = `../${targetFolder}/#${encodeURIComponent(relInFolder)}`;
        return;
      }

      window.location.hash = `#${encodeURIComponent(relInFolder)}`;
    }

    updateNoteHealthBadges() {
      document.querySelectorAll('.tree-item-self.note-item').forEach(noteElement => {
        const note = this.allNotes.find(item => item.path === noteElement.dataset.notePath);
        const icon = noteElement.querySelector('.note-health-icon');
        if (!note || !icon) return;

        const key = String(note.fullPath || note.originalPath || note.path).replaceAll('\\', '/').replace(/^\.\//, '');
        const issues = this.healthIssuesByFile.get(key) || [];
        const hasError = issues.some(issue => issue.severity === 'error');
        const status = hasError ? 'error' : issues.length > 0 ? 'warning' : 'clean';
        const label = status === 'clean' ? 'Clean note' : `${issues.length} health issue${issues.length === 1 ? '' : 's'}`;

        icon.classList.remove('health-pending', 'health-clean', 'health-warning', 'health-error');
        icon.classList.add(`health-${status}`);
        icon.setAttribute('aria-label', label);
        icon.setAttribute('title', label);
        noteElement.setAttribute('title', label);
      });
    }

    setupReadingTimeTracking(totalMinutes, totalWords = 0) {
      this.readingStats = {
        totalMinutes: Math.max(1, totalMinutes || 1),
        totalWords: totalWords || 0,
        displayMode: this.readingStats?.displayMode || 'remaining'
      };

      const floatingMeta = document.getElementById('floating-note-meta');
      const rtVal = document.getElementById('reading-time-val');
      const wcVal = document.getElementById('word-count-val');
      const progressBar = document.getElementById('floating-progress-bar');
      const viewport = document.getElementById('note-viewport') || document.documentElement;
      if (!floatingMeta || !rtVal) return;

      if (this._readingScrollHandler && this._readingScrollTarget) {
        this._readingScrollTarget.removeEventListener('scroll', this._readingScrollHandler);
        this._readingScrollTarget.removeEventListener('mousemove', this._readingMouseMoveHandler);
        this._readingScrollTarget.removeEventListener('touchstart', this._readingMouseMoveHandler);
        window.removeEventListener('scroll', this._readingScrollHandler);
        document.removeEventListener('scroll', this._readingScrollHandler);
      }

      let hideTimeout = null;
      let isHovered = false;

      const scheduleAutoHide = (delay = 3200) => {
        clearTimeout(hideTimeout);
        hideTimeout = setTimeout(() => {
          if (!isHovered && floatingMeta) {
            floatingMeta.classList.remove('is-visible');
          }
        }, delay);
      };

      const showPill = (delay = 3200) => {
        if (!floatingMeta) return;
        floatingMeta.style.display = 'inline-flex';
        floatingMeta.classList.add('is-visible');
        scheduleAutoHide(delay);
      };

      const updateStats = () => {
        if (!floatingMeta) return;
        const vEl = document.getElementById('note-viewport');
        const scrollTop = vEl ? vEl.scrollTop : (window.scrollY || document.documentElement.scrollTop || 0);
        const scrollHeight = vEl ? vEl.scrollHeight : (document.documentElement.scrollHeight || 1);
        const clientHeight = vEl ? vEl.clientHeight : (window.innerHeight || 1);
        const maxScroll = Math.max(1, scrollHeight - clientHeight);
        const progress = Math.min(1, Math.max(0, scrollTop / maxScroll));

        const totalW = this.readingStats.totalWords || 0;
        const totalM = this.readingStats.totalMinutes || Math.max(1, Math.ceil(totalW / 200));

        const readWords = Math.min(totalW, Math.round(totalW * progress));
        const remWords = Math.max(0, totalW - readWords);

        // Approximate reading speed: 200 words / min = 3.33 words / sec
        const remainingSeconds = Math.round((remWords / 200) * 60);
        const remMin = Math.floor(remainingSeconds / 60);
        const remSec = remainingSeconds % 60;
        const progressPct = Math.round(progress * 100);

        if (progressBar) {
          progressBar.setAttribute('stroke-dasharray', `${progressPct}, 100`);
        }

        if (this.readingStats.displayMode === 'total') {
          rtVal.textContent = `${totalM} min read`;
          if (wcVal) wcVal.textContent = `${totalW.toLocaleString()} words`;
        } else if (this.readingStats.displayMode === 'progress') {
          rtVal.textContent = `${progressPct}% read`;
          if (wcVal) wcVal.textContent = `${readWords.toLocaleString()} / ${totalW.toLocaleString()} words`;
        } else {
          // Dynamic remaining mode
          if (progress >= 0.98 || remWords <= 5) {
            rtVal.textContent = 'Finished ✓';
            if (wcVal) wcVal.textContent = `${totalW.toLocaleString()} read`;
          } else if (remMin >= 1) {
            if (remSec > 15) {
              rtVal.textContent = `${remMin}m ${remSec}s left`;
            } else {
              rtVal.textContent = `${remMin} min left`;
            }
            if (wcVal) wcVal.textContent = `${remWords.toLocaleString()} words left`;
          } else if (remainingSeconds > 0) {
            rtVal.textContent = `${remainingSeconds}s left`;
            if (wcVal) wcVal.textContent = `${remWords.toLocaleString()} words left`;
          } else {
            rtVal.textContent = '< 1 min left';
            if (wcVal) wcVal.textContent = `${remWords.toLocaleString()} words left`;
          }
        }

        floatingMeta.setAttribute('title', `Reading Stats: ${progressPct}% read • ${readWords.toLocaleString()} of ${totalW.toLocaleString()} words • ${remMin}m ${remSec}s remaining of ${totalM} min total • Click to toggle display`);
      };

      updateStats();
      showPill(3500);

      const onScroll = () => {
        updateStats();
        showPill(2500);
      };

      const onActivity = () => {
        showPill(2800);
      };

      this._readingScrollHandler = onScroll;
      this._readingMouseMoveHandler = onActivity;
      this._readingScrollTarget = viewport;

      if (viewport) {
        viewport.addEventListener('scroll', onScroll, { passive: true });
        viewport.addEventListener('mousemove', onActivity, { passive: true });
        viewport.addEventListener('touchstart', onActivity, { passive: true });
      }
      window.addEventListener('scroll', onScroll, { passive: true });
      document.addEventListener('scroll', onScroll, { passive: true });

      if (!floatingMeta._boundMetaHover) {
        floatingMeta._boundMetaHover = true;

        floatingMeta.addEventListener('mouseenter', () => {
          isHovered = true;
          clearTimeout(hideTimeout);
          floatingMeta.classList.add('is-visible');
        });

        floatingMeta.addEventListener('mouseleave', () => {
          isHovered = false;
          scheduleAutoHide(1800);
        });

        floatingMeta.addEventListener('click', (e) => {
          e.stopPropagation();
          const modes = ['remaining', 'progress', 'total'];
          const currentIdx = modes.indexOf(this.readingStats.displayMode || 'remaining');
          this.readingStats.displayMode = modes[(currentIdx + 1) % modes.length];
          updateStats();
          showPill(3500);
        });
      }
    }

    isPyqNote(relPath = '', bodyMarkdown = '') {
      const lowPath = String(relPath || '').toLowerCase();
      if (/(?:^|\/)(?:pyq-|raw-pyqs?\/|raw-[a-z]{2,4}-\d+)/i.test(lowPath)) {
        return true;
      }
      if (!bodyMarkdown) return false;
      const headings = this.parseRawHeadings(bodyMarkdown);
      const hasSection = headings.some(h => h.level === 2 && /^(?:\d{4}\b|chapter\b)/i.test(h.text));
      const hasQuestion = headings.some(h => h.level === 3 && /^(?:question\s+\d+|\d{4}(?:\s*\([^)]*\))?\s+examination\s*-\s*question\b)/i.test(h.text));
      return hasSection && hasQuestion;
    }

    parseRawHeadings(bodyMarkdown = '') {
      const lines = String(bodyMarkdown || '').replace(/\r\n/g, '\n').split('\n');
      const headings = [];
      let inFence = false;
      let fenceChar = '';
      let fenceLen = 0;

      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const fenceMatch = line.match(/^[ \t]*(`{3,}|~{3,})/);
        if (fenceMatch) {
          const marker = fenceMatch[1];
          if (!inFence) {
            inFence = true;
            fenceChar = marker[0];
            fenceLen = marker.length;
          } else if (marker[0] === fenceChar && marker.length >= fenceLen) {
            inFence = false;
            fenceChar = '';
            fenceLen = 0;
          }
          continue;
        }
        if (inFence) continue;

        const m = line.match(/^(#{1,6})[ \t]+(.+?)[ \t]*$/);
        if (m) {
          headings.push({
            level: m[1].length,
            text: m[2].replace(/[ \t]+#+[ \t]*$/, '').trim(),
            startLine: i
          });
        }
      }

      for (let i = 0; i < headings.length; i++) {
        const current = headings[i];
        let endLine = lines.length;
        for (let j = i + 1; j < headings.length; j++) {
          if (headings[j].level <= current.level) {
            endLine = headings[j].startLine;
            break;
          }
        }
        current.endLine = endLine;
      }

      return headings;
    }

    sliceRawMarkdownSection(bodyMarkdown, level, occurrenceIndex) {
      const lines = String(bodyMarkdown || '').replace(/\r\n/g, '\n').split('\n');
      const sameLevel = this.parseRawHeadings(bodyMarkdown).filter(h => h.level === level);
      const target = sameLevel[occurrenceIndex];
      if (!target) return '';
      return lines.slice(target.startLine, target.endLine).join('\n').trim();
    }

    async copyRawMarkdown(rawSlice, successLabel) {
      if (!rawSlice) {
        this.showToast('No raw Markdown section found to copy');
        return false;
      }
      try {
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
          await navigator.clipboard.writeText(rawSlice);
        } else {
          throw new Error('Clipboard API unavailable');
        }
      } catch (e) {
        const ta = document.createElement('textarea');
        ta.value = rawSlice;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.top = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      this.showToast(successLabel || 'Copied raw Markdown');
      return true;
    }

    getActiveNoteRawUrl() {
      const rawPath = String(this.activeNotePath || '').replaceAll('\\', '/').replace(/^\.?\/+/, '');
      if (!rawPath || !rawPath.toLowerCase().endsWith('.md')) return '';

      let cleanRel = rawPath.replace(/^note-res\//i, '');
      if (this.currentFolder && cleanRel.toLowerCase().startsWith(this.currentFolder.toLowerCase() + '/')) {
        cleanRel = cleanRel.slice(this.currentFolder.length + 1);
      }

      const norm = rawPath.toLowerCase();
      const normRel = cleanRel.toLowerCase();
      const belongsToSite = (Array.isArray(this.allNotes) && this.allNotes.some(n => {
        const np = String(n.path || '').replaceAll('\\', '/').toLowerCase();
        return np === norm || np === normRel || np.endsWith('/' + normRel);
      })) || (Array.isArray(this.manifest) && this.manifest.some(item => {
        if (item.type !== 'file' || !item.isMarkdown) return false;
        const ip = String(item.path || '').replaceAll('\\', '/').toLowerCase();
        const ir = String(item.relativePath || '').replaceAll('\\', '/').toLowerCase();
        return ip === norm || ir === norm || ip === normRel || ir === normRel || ip.endsWith('/' + normRel);
      }));

      if (!belongsToSite) return '';

      const encodedRel = cleanRel.split('/').filter(Boolean).map(seg => encodeURIComponent(seg)).join('/');
      const baseDir = window.location.pathname.replace(/\/[^/]*$/, '/');
      return `${window.location.origin}${baseDir}${encodedRel}`;
    }

    getActiveNoteShareUrl() {
      const rawUrl = this.getActiveNoteRawUrl();
      if (!rawUrl) return '';
      const rawPath = String(this.activeNotePath || '').replaceAll('\\', '/').replace(/^\.?\/+/, '');
      let cleanRel = rawPath.replace(/^note-res\//i, '');
      if (this.currentFolder && cleanRel.toLowerCase().startsWith(this.currentFolder.toLowerCase() + '/')) {
        cleanRel = cleanRel.slice(this.currentFolder.length + 1);
      }
      const relHtml = cleanRel.replace(/\.md$/i, '.html');
      const encodedRel = relHtml.split('/').filter(Boolean).map(seg => encodeURIComponent(seg)).join('/');
      const encodedFolder = encodeURIComponent(this.currentFolder || '');
      const baseDir = window.location.pathname.replace(/\/[^/]*$/, '/');
      const folderSuffix = this.currentFolder ? `/(?:note-res/)?${this.currentFolder.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}/$` : null;
      let siteRoot = baseDir;
      if (folderSuffix) {
        siteRoot = baseDir.replace(new RegExp(folderSuffix, 'i'), '/');
      }
      if (!siteRoot.endsWith('/')) siteRoot += '/';
      return `${window.location.origin}${siteRoot}share/${encodedFolder}/${encodedRel}`;
    }

    async copyActiveNoteShareLink() {
      const shareUrl = this.getActiveNoteShareUrl();
      if (!shareUrl || !this.activeNoteRawMarkdown) {
        this.showToast('No note from this site is currently selected. Please select a note first.');
        return false;
      }
      return this.copyRawMarkdown(shareUrl, 'Copied shareable link');
    }

    async copyActiveNoteRawLink() {
      const rawUrl = this.getActiveNoteRawUrl();
      if (!rawUrl || !this.activeNoteRawMarkdown) {
        this.showToast('No note from this site is currently selected. Please select a note first.');
        return false;
      }
      return this.copyRawMarkdown(rawUrl, 'Copied direct .md link');
    }

    parseRawQuestionParts(rawQuestionSlice = '') {
      const lines = String(rawQuestionSlice || '').replace(/\r\n/g, '\n').split('\n');
      const parts = [];
      let inFence = false;
      let fenceChar = '';
      let fenceLen = 0;

      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const fenceMatch = line.match(/^[ \t]*(`{3,}|~{3,})/);
        if (fenceMatch) {
          const marker = fenceMatch[1];
          if (!inFence) {
            inFence = true;
            fenceChar = marker[0];
            fenceLen = marker.length;
          } else if (marker[0] === fenceChar && marker.length >= fenceLen) {
            inFence = false;
            fenceChar = '';
            fenceLen = 0;
          }
          continue;
        }
        if (inFence) continue;

        const m = line.match(/^[-*+][ \t]+(?:\*\*)?\(([a-z0-9]+)\)(?:\*\*)?(?=\s|$|[.:])/i);
        if (m) {
          parts.push({
            label: m[1].toLowerCase(),
            startLine: i
          });
        }
      }

      for (let i = 0; i < parts.length; i++) {
        let endLine = i + 1 < parts.length ? parts[i + 1].startLine : lines.length;
        // Trim trailing horizontal rules / blank lines
        while (endLine > parts[i].startLine && /^\s*(?:---+|===+|\*\*\*+)?\s*$/.test(lines[endLine - 1])) {
          endLine--;
        }
        parts[i].endLine = endLine;
        parts[i].raw = lines.slice(parts[i].startLine, endLine).join('\n').trim();
      }

      return parts;
    }

    enhancePyqTools(relPath, bodyMarkdown) {
      const article = document.getElementById('note-article');
      if (!article) return;

      const rawBody = bodyMarkdown !== undefined ? bodyMarkdown : (this.activeNoteBodyMarkdown || '');
      if (!this.isPyqNote(relPath, rawBody)) return;

      const copyIconSvg = `
        <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
          <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
        </svg>
      `;
      const checkIconSvg = `
        <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <polyline points="20 6 9 17 4 12"></polyline>
        </svg>
      `;

      const createIconCopyBtn = (className, tooltip, getRawSlice, toastLabel) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = className;
        btn.title = tooltip;
        btn.setAttribute('aria-label', tooltip);
        btn.innerHTML = copyIconSvg;
        btn.addEventListener('click', async (e) => {
          e.preventDefault();
          e.stopPropagation();
          const rawSlice = getRawSlice();
          const ok = await this.copyRawMarkdown(rawSlice, toastLabel);
          if (ok) {
            btn.classList.add('is-copied');
            btn.innerHTML = checkIconSvg;
            clearTimeout(btn._resetTimer);
            btn._resetTimer = setTimeout(() => {
              btn.classList.remove('is-copied');
              btn.innerHTML = copyIconSvg;
            }, 1500);
          }
        });
        return btn;
      };

      const allRawHeadings = this.parseRawHeadings(rawBody);
      const attachForLevel = (level, getTooltipLabel) => {
        const rawList = allRawHeadings.filter(h => h.level === level);
        const domList = Array.from(article.querySelectorAll(`h${level}`))
          .filter(el => !el.closest('.callout, blockquote'));

        domList.forEach((domHeading, idx) => {
          const rawMeta = rawList[idx];
          if (!rawMeta || domHeading.querySelector('.pyq-copy-btn')) return;

          const label = getTooltipLabel(rawMeta.text);
          if (!label) return;

          domHeading.classList.add('pyq-heading-with-action');
          const btn = createIconCopyBtn(
            'pyq-copy-btn',
            `${label} as raw Markdown (preserves LaTeX)`,
            () => this.sliceRawMarkdownSection(rawBody, level, idx),
            `Copied ${label.replace(/^Copy\s+/i, '')} as raw Markdown`
          );
          btn.dataset.headingLevel = String(level);
          btn.dataset.headingIndex = String(idx);
          domHeading.appendChild(btn);

          // Attach icon-only raw Markdown copy button to each top-level (a), (b), (c)... part under this question
          if (level === 3) {
            const rawSlice = this.sliceRawMarkdownSection(rawBody, level, idx);
            const rawParts = this.parseRawQuestionParts(rawSlice);
            if (rawParts.length > 0) {
              const partLis = [];
              let sibling = domHeading.nextElementSibling;
              while (sibling && !/^H[1-3]$/.test(sibling.tagName)) {
                if ((sibling.tagName === 'UL' || sibling.tagName === 'OL') && !sibling.closest('.callout, blockquote')) {
                  Array.from(sibling.children).forEach(child => {
                    if (child.tagName === 'LI') {
                      const leadText = (child.textContent || '').trimStart();
                      const m = leadText.match(/^\(([a-z0-9]+)\)(?=\s|$|[.:])/i);
                      if (m) partLis.push({ el: child, label: m[1].toLowerCase() });
                    }
                  });
                }
                sibling = sibling.nextElementSibling;
              }

              const usedPartIndices = new Set();
              partLis.forEach((domPart, pIdx) => {
                if (domPart.el.querySelector(':scope > .pyq-part-copy-btn')) return;
                let matchIdx = -1;
                if (rawParts[pIdx] && rawParts[pIdx].label === domPart.label && !usedPartIndices.has(pIdx)) {
                  matchIdx = pIdx;
                } else {
                  matchIdx = rawParts.findIndex((rp, rIdx) => !usedPartIndices.has(rIdx) && rp.label === domPart.label);
                }
                if (matchIdx === -1) return;
                usedPartIndices.add(matchIdx);

                const matchedRaw = rawParts[matchIdx];
                domPart.el.classList.add('pyq-part-item');
                const partBtn = createIconCopyBtn(
                  'pyq-part-copy-btn',
                  `Copy part (${matchedRaw.label}) as raw Markdown`,
                  () => matchedRaw.raw,
                  `Copied part (${matchedRaw.label}) as raw Markdown`
                );
                partBtn.dataset.partLabel = matchedRaw.label;
                domPart.el.appendChild(partBtn);
              });
            }
          }
        });
      };

      attachForLevel(2, (text) => {
        if (/^\d{4}\b/.test(text)) return 'Copy Year';
        if (/^chapter\b/i.test(text)) return 'Copy Chapter';
        return null;
      });

      attachForLevel(3, (text) => {
        if (/^(?:question\s+\d+|\d{4}(?:\s*\([^)]*\))?\s+examination\s*-\s*question\b)/i.test(text)) {
          return 'Copy Question';
        }
        return null;
      });
    }

    downloadMarkdownFile(title, path, rawMarkdown) {
      const content = rawMarkdown || this.activeNoteRawMarkdown || '';
      if (!content) {
        this.showToast('No markdown content available to download');
        return;
      }
      
      let displayName = this.activeNoteOriginalName || title || 'Obsidian-Note';
      if (!displayName.toLowerCase().endsWith('.md')) displayName += '.md';
      
      const filename = displayName.replace(/[\\/:*?"<>|]/g, '_').trim();
      const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click();
      setTimeout(() => { document.body.removeChild(a); URL.revokeObjectURL(url); }, 100);
      this.showToast(`Downloaded ${filename}`);
    }

    openHealthModal() {
      const modal = document.getElementById('vault-health-modal');
      if (!modal) return;
      modal.classList.add('is-open');

      if (this.vaultHealthData) {
        const s = this.vaultHealthData.summary || {};
        document.getElementById('metric-health-score').innerText = `${s.healthScore || 100}%`;
        document.getElementById('metric-total-notes').innerText = s.totalFiles || 0;
        document.getElementById('metric-clean-notes').innerText = s.cleanFiles || 0;
        document.getElementById('metric-warning-notes').innerText = s.filesWithWarnings || 0;
        document.getElementById('metric-auto-fixed').innerText = s.autoFixedIssues || 0;

        const issues = this.vaultHealthData.issues || [];
        document.getElementById('count-all').innerText = issues.length;
        document.getElementById('count-math').innerText = issues.filter(i => i.category === 'LaTeX / Math').length;
        document.getElementById('count-links').innerText = issues.filter(i => i.category === 'WikiLink').length;
        document.getElementById('count-media').innerText = issues.filter(i => i.category === 'Media Embed').length;
        document.getElementById('count-callout').innerText = issues.filter(i => i.category === 'Callout' || i.category === 'Markdown Syntax').length;

        this.renderHealthIssues('all');

        modal.querySelectorAll('.health-filter-btn').forEach(btn => {
          btn.onclick = () => {
            modal.querySelectorAll('.health-filter-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            this.renderHealthIssues(btn.getAttribute('data-filter'));
          };
        });
      }
    }

    closeHealthModal() {
      document.getElementById('vault-health-modal')?.classList.remove('is-open');
    }

    renderHealthIssues(filter = 'all') {
      const list = document.getElementById('health-issues-list');
      if (!list) return;

      if (!this.vaultHealthData || !this.vaultHealthData.issues || this.vaultHealthData.issues.length === 0) {
        list.innerHTML = `
          <div style="text-align: center; padding: 40px; color: var(--green, #a3be8c);">
            <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-bottom: 12px;">
              <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path>
              <polyline points="22 4 12 14.01 9 11.01"></polyline>
            </svg>
            <div style="font-size: 1.1rem; font-weight: 600;">Vault is 100% Healthy!</div>
            <div style="font-size: 0.85rem; color: var(--text-muted, #d8dee9); margin-top: 6px;">No syntax errors, broken links, or math delimiter issues found.</div>
          </div>
        `;
        return;
      }

      let issues = this.vaultHealthData.issues;
      if (filter !== 'all') {
        if (filter === 'Callout') issues = issues.filter(i => i.category === 'Callout' || i.category === 'Markdown Syntax');
        else issues = issues.filter(i => i.category === filter);
      }

      if (issues.length === 0) {
        list.innerHTML = `<div style="text-align: center; padding: 30px; color: var(--text-muted, #d8dee9);">No issues in this category.</div>`;
        return;
      }

      let html = '';
      issues.slice(0, 50).forEach(iss => {
        const fileName = iss.file.split('/').pop();
        const badgeClass = iss.category === 'LaTeX / Math' ? 'category-math' :
                           iss.category === 'WikiLink' ? 'category-links' :
                           iss.category === 'Media Embed' ? 'category-media' : 'category-callout';

        html += `
          <div class="issue-card">
            <div class="issue-header">
              <div class="issue-title-group">
                <a class="issue-file-link" onclick="window.ObsidianApp.navigateToIssue('${encodeURIComponent(iss.file)}', ${iss.line || 1}); return false;">
                  ${this.escapeHtml(fileName)}
                </a>
                <span class="issue-line-badge">Line ${iss.line || 1}</span>
              </div>
              <span class="issue-category-badge ${badgeClass}">${this.escapeHtml(iss.category)}</span>
            </div>
            <div class="issue-message">${this.escapeHtml(iss.message)}</div>
            ${iss.snippet ? `<div class="issue-snippet-box">${this.escapeHtml(iss.snippet)}</div>` : ''}
          </div>
        `;
      });

      if (issues.length > 50) html += `<div style="text-align: center; padding: 12px; color: var(--text-muted, #d8dee9); font-size: 0.8rem;">Showing first 50 of ${issues.length} issues.</div>`;
      list.innerHTML = html;
    }

    triggerGatekeeper(expectedToken, onUnlock) {
      document.getElementById('gatekeeper-overlay')?.remove();

      const overlay = document.createElement('div');
      overlay.id = 'gatekeeper-overlay';
      overlay.style.cssText = `
        position: fixed; top: 0; left: 0; width: 100vw; height: 100vh;
        background: rgba(0, 0, 0, 0.6);
        backdrop-filter: blur(6px); -webkit-backdrop-filter: blur(6px);
        z-index: 999999; display: flex; flex-direction: column;
        align-items: center; justify-content: center;
        font-family: var(--font-interface, sans-serif);
      `;

      const modal = document.createElement('div');
      modal.style.cssText = `
        background: var(--background-primary, #1e1e1e);
        padding: 40px; border-radius: 20px; border: 1px solid var(--background-modifier-border, rgba(255,255,255,0.1));
        box-shadow: 0 32px 64px rgba(0,0,0,0.6);
        display: flex; flex-direction: column; align-items: center;
        position: relative; width: 90%; max-width: 400px;
      `;

      const closeBtn = document.createElement('button');
      closeBtn.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>';
      closeBtn.style.cssText = `
        position: absolute; top: 16px; right: 16px;
        width: 32px; height: 32px; border-radius: 50%;
        background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.05);
        color: #b3b3b3; cursor: pointer; display: flex; justify-content: center; align-items: center;
      `;
      closeBtn.onclick = () => overlay.remove();

      const title = document.createElement('h2');
      title.innerText = "Protected Note";
      title.style.cssText = "margin: 0 0 12px 0; font-size: 1.5rem; font-weight: 600; color: var(--text-normal, #e8e8e8);";

      const input = document.createElement('input');
      input.type = "password";
      input.placeholder = "Access Token";
      input.style.cssText = `
        width: 100%; box-sizing: border-box;
        background: var(--background-secondary, rgba(255, 255, 255, 0.05));
        border: 1px solid var(--background-modifier-border, rgba(255, 255, 255, 0.2));
        padding: 14px 18px; border-radius: 10px; color: white; font-size: 1rem;
        text-align: center; outline: none; margin-top: 16px;
      `;

      modal.appendChild(closeBtn);
      modal.appendChild(title);
      modal.appendChild(input);
      overlay.appendChild(modal);
      document.body.appendChild(overlay);

      input.addEventListener('input', (e) => {
        if (e.target.value === expectedToken) {
          overlay.remove();
          if (onUnlock) onUnlock();
        }
      });

      setTimeout(() => input.focus(), 150);
    }
  }

  /**
   * Obsidian Force-Directed Interactive Canvas Graph Renderer
   */
  class ObsidianGraphRenderer {
    constructor(canvas, data, options = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.data = data;
      this.isMini = options.isMini || false;
      this.theme = options.theme || 'dark';
      this.onNodeClick = options.onNodeClick || (() => {});

      this.focusNodeId = null;
      this.mode = 'local';
      this.hoveredNode = null;
      this.draggedNode = null;
      this.paused = Boolean(options.paused);

      this.transform = { x: 0, y: 0, k: 1 };
      this.isPanning = false;
      this.startPan = { x: 0, y: 0 };
      this.hasMoved = false;
      this.downPos = { x: 0, y: 0 };

      this.simNodes = [];
      this.simLinks = [];
      this.isRunning = false;
      this.animFrame = null;
      this.width = 0;
      this.height = 0;
      this.dpr = 2;

      this.initGraphSimulation();
      this.setupEvents();
      this.resize();
      if (typeof ResizeObserver === 'function' && this.canvas.parentElement) {
        this._resizeObserver = new ResizeObserver(() => {
          if (!this.paused) this.resize();
        });
        this._resizeObserver.observe(this.canvas.parentElement);
      }
    }

    setPaused(paused) {
      this.paused = Boolean(paused);
      if (this.paused) this.stop();
    }

    setData(data) {
      this.data = data;
      this.initGraphSimulation();
    }

    updateTheme(theme) {
      this.theme = theme;
      this.render();
    }

    initGraphSimulation() {
      const parent = this.canvas.parentElement;
      const rect = parent ? parent.getBoundingClientRect() : { width: 400, height: 400 };
      const width = rect.width || this.canvas.width || 400;
      const height = rect.height || this.canvas.height || 400;
      this.width = width;
      this.height = height;

      let activeNodes = this.data.nodes || [];
      let activeLinks = this.data.links || [];

      if (this.mode === 'local' && this.focusNodeId) {
        const visited = new Set([this.focusNodeId]);
        const maxNodes = this.isMini ? 18 : 30;

        // 1-hop primary neighbors first
        for (const link of activeLinks) {
          if (visited.size >= maxNodes) break;
          const s = typeof link.source === 'object' ? link.source.id : link.source;
          const t = typeof link.target === 'object' ? link.target.id : link.target;
          if (s === this.focusNodeId) visited.add(t);
          else if (t === this.focusNodeId) visited.add(s);
        }

        activeNodes = this.data.nodes.filter(n => visited.has(n.id));
        activeLinks = this.data.links.filter(l => {
          const s = typeof l.source === 'object' ? l.source.id : l.source;
          const t = typeof l.target === 'object' ? l.target.id : l.target;
          return visited.has(s) && visited.has(t);
        });
      }

      const count = activeNodes.length || 1;
      const baseRadius = this.isMini ? 48 : 110;

      this.simNodes = activeNodes.map((n, i) => {
        const isFocus = n.id === this.focusNodeId;
        const angle = (i / count) * 2 * Math.PI;
        const radius = isFocus ? 0 : (baseRadius * (0.8 + 0.4 * Math.sin(i * 1.7)));
        return {
          ...n,
          radius: isFocus ? (this.isMini ? 7 : 9) : (this.isMini ? 4 : 5.5),
          x: isFocus ? 0 : (Math.cos(angle) * radius),
          y: isFocus ? 0 : (Math.sin(angle) * radius),
          vx: 0,
          vy: 0
        };
      });

      const nodeMap = new Map(this.simNodes.map(n => [n.id, n]));
      this.simLinks = activeLinks
        .map(l => {
          const sId = typeof l.source === 'object' ? l.source.id : l.source;
          const tId = typeof l.target === 'object' ? l.target.id : l.target;
          return { source: nodeMap.get(sId), target: nodeMap.get(tId) };
        })
        .filter(l => l.source && l.target);

      this.transform = { x: width / 2, y: height / 2, k: this.isMini ? 0.95 : 1.0 };
      this.stepCount = 0;
      if (!this.paused) this.start();
    }

    updateFocus(nodeId, mode = 'local') {
      this.focusNodeId = nodeId;
      this.mode = mode;
      this.initGraphSimulation();
    }

    resize() {
      const parent = this.canvas.parentElement;
      if (!parent) return;
      const rect = parent.getBoundingClientRect();
      const cssW = Math.round(rect.width);
      const cssH = Math.round(rect.height);
      if (cssW < 20 || cssH < 20) return;

      const dpr = Math.max(2, Math.min(3, window.devicePixelRatio || 1));
      const targetW = Math.round(cssW * dpr);
      const targetH = Math.round(cssH * dpr);

      if (this.canvas.width !== targetW || this.canvas.height !== targetH || this.dpr !== dpr) {
        this.dpr = dpr;
        this.canvas.width = targetW;
        this.canvas.height = targetH;
        this.canvas.style.width = `${cssW}px`;
        this.canvas.style.height = `${cssH}px`;
      }

      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.width = cssW;
      this.height = cssH;
      this.transform.x = cssW / 2;
      this.transform.y = cssH / 2;
      this.render();
    }

    setupEvents() {
      this.canvas.addEventListener('mousedown', (e) => this.onPointerDown(e));
      window.addEventListener('mousemove', (e) => this.onPointerMove(e));
      window.addEventListener('mouseup', (e) => this.onPointerUp(e));
      this.canvas.addEventListener('wheel', (e) => this.onWheel(e), { passive: false });
      this.canvas.addEventListener('dblclick', () => this.resetView());

      // Touch interaction support (single touch pan, pinch zoom)
      let lastTouchDist = 0;
      this.canvas.addEventListener('touchstart', (e) => {
        if (e.touches.length === 1) {
          const t = e.touches[0];
          this.onPointerDown({ clientX: t.clientX, clientY: t.clientY });
        } else if (e.touches.length === 2) {
          this.isPanning = false;
          this.draggedNode = null;
          lastTouchDist = Math.hypot(
            e.touches[0].clientX - e.touches[1].clientX,
            e.touches[0].clientY - e.touches[1].clientY
          );
        }
      }, { passive: true });

      this.canvas.addEventListener('touchmove', (e) => {
        if (e.touches.length === 1 && (this.isPanning || this.draggedNode)) {
          const t = e.touches[0];
          this.onPointerMove({ clientX: t.clientX, clientY: t.clientY });
        } else if (e.touches.length === 2) {
          const dist = Math.hypot(
            e.touches[0].clientX - e.touches[1].clientX,
            e.touches[0].clientY - e.touches[1].clientY
          );
          if (lastTouchDist > 0) {
            const factor = Math.max(0.9, Math.min(1.1, dist / lastTouchDist));
            const midX = (e.touches[0].clientX + e.touches[1].clientX) / 2;
            const midY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
            this.applyZoom(factor, midX, midY);
          }
          lastTouchDist = dist;
        }
      }, { passive: true });

      this.canvas.addEventListener('touchend', (e) => {
        if (e.touches.length === 0) {
          this.onPointerUp(e);
          lastTouchDist = 0;
        }
      }, { passive: true });
    }

    resetView() {
      this.transform = {
        x: (this.width || 400) / 2,
        y: (this.height || 400) / 2,
        k: this.isMini ? 0.9 : 1.0
      };
      this.render();
    }

    applyZoom(zoomFactor, clientX, clientY) {
      const prevK = this.transform.k;
      const minK = this.isMini ? 0.35 : 0.15;
      const maxK = this.isMini ? 3.0 : 5.0;
      const newK = Math.max(minK, Math.min(maxK, prevK * zoomFactor));

      if (Math.abs(newK - prevK) < 0.0001) return;

      const rect = this.canvas.getBoundingClientRect();
      const mouseX = (clientX !== undefined ? clientX : rect.left + rect.width / 2) - rect.left;
      const mouseY = (clientY !== undefined ? clientY : rect.top + rect.height / 2) - rect.top;

      this.transform.x = mouseX - (mouseX - this.transform.x) * (newK / prevK);
      this.transform.y = mouseY - (mouseY - this.transform.y) * (newK / prevK);
      this.transform.k = newK;
      this.render();
    }

    toWorld(clientX, clientY) {
      const rect = this.canvas.getBoundingClientRect();
      const screenX = clientX - rect.left;
      const screenY = clientY - rect.top;
      return {
        x: (screenX - this.transform.x) / this.transform.k,
        y: (screenY - this.transform.y) / this.transform.k
      };
    }

    findNodeUnderPointer(clientX, clientY) {
      const { x, y } = this.toWorld(clientX, clientY);
      for (let i = this.simNodes.length - 1; i >= 0; i--) {
        const node = this.simNodes[i];
        const dist = Math.hypot(node.x - x, node.y - y);
        if (dist <= node.radius + 6) return node;
      }
      return null;
    }

    onPointerDown(e) {
      const node = this.findNodeUnderPointer(e.clientX, e.clientY);
      if (node) {
        this.draggedNode = node;
        this.hasMoved = false;
        this.downPos = { x: e.clientX, y: e.clientY };
      } else {
        this.isPanning = true;
        this.startPan = { x: e.clientX - this.transform.x, y: e.clientY - this.transform.y };
      }
    }

    onPointerMove(e) {
      if (this.draggedNode) {
        if (!this.hasMoved && Math.hypot(e.clientX - this.downPos.x, e.clientY - this.downPos.y) > 4) {
          this.hasMoved = true;
        }
        const { x, y } = this.toWorld(e.clientX, e.clientY);
        this.draggedNode.x = x;
        this.draggedNode.y = y;
        this.draggedNode.vx = 0;
        this.draggedNode.vy = 0;
        this.render();
        return;
      }

      if (this.isPanning) {
        this.transform.x = e.clientX - this.startPan.x;
        this.transform.y = e.clientY - this.startPan.y;
        this.render();
        return;
      }

      const hovered = this.findNodeUnderPointer(e.clientX, e.clientY);
      if (hovered !== this.hoveredNode) {
        this.hoveredNode = hovered;
        this.canvas.style.cursor = hovered ? 'pointer' : 'grab';
        this.render();
      }
    }

    onPointerUp(e) {
      if (this.draggedNode && !this.hasMoved) {
        this.onNodeClick(this.draggedNode);
      }
      this.draggedNode = null;
      this.isPanning = false;
    }

    onWheel(e) {
      e.preventDefault();

      // Normalize delta across input devices (pixels, lines, pages)
      let delta = e.deltaY;
      if (e.deltaMode === 1) delta *= 16;
      else if (e.deltaMode === 2) delta *= 100;

      // Continuous exponential scaling with clamp to prevent runaway acceleration on precision trackpads
      const sensitivity = this.isMini ? 0.0018 : 0.0015;
      const rawFactor = Math.exp(-delta * sensitivity);
      const zoomFactor = Math.max(0.85, Math.min(1.18, rawFactor));

      this.applyZoom(zoomFactor, e.clientX, e.clientY);
    }

    start() {
      if (!this.isRunning) {
        this.isRunning = true;
        const step = () => {
          if (!this.isRunning) return;
          const settled = this.tickPhysics();
          this.render();
          if (settled) {
            this.stop();
          } else {
            this.animFrame = requestAnimationFrame(step);
          }
        };
        step();
      }
    }

    stop() {
      this.isRunning = false;
      if (this.animFrame) cancelAnimationFrame(this.animFrame);
    }

    tickPhysics() {
      const nodes = this.simNodes;
      const links = this.simLinks;
      if (!nodes || nodes.length === 0) return true;

      const repulsion = this.isMini ? 320 : 900;
      const springLength = this.isMini ? 40 : 70;
      const springK = 0.05;
      const damping = 0.82;
      const centerPull = this.isMini ? 0.02 : 0.008;

      let totalVelocity = 0;
      this.stepCount = (this.stepCount || 0) + 1;

      // 1. Repulsion between node pairs
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          let dx = b.x - a.x;
          let dy = b.y - a.y;
          let distSq = dx * dx + dy * dy;
          if (distSq < 1) {
            dx = (Math.random() - 0.5) * 2;
            dy = (Math.random() - 0.5) * 2;
            distSq = 1;
          }
          const dist = Math.sqrt(distSq);
          if (dist < (this.isMini ? 120 : 250)) {
            const force = Math.min(6, repulsion / Math.max(distSq, 64));
            const fx = (dx / dist) * force;
            const fy = (dy / dist) * force;
            a.vx -= fx; a.vy -= fy;
            b.vx += fx; b.vy += fy;
          }
        }
      }

      // 2. Spring force along links (Hooke's Law: opposite directions!)
      for (const link of links) {
        const a = link.source;
        const b = link.target;
        if (!a || !b) continue;
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        const dist = Math.hypot(dx, dy) || 1;
        const displacement = dist - springLength;
        const force = Math.max(-5, Math.min(5, displacement * springK));
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        a.vx += fx; a.vy += fy;
        b.vx -= fx; b.vy -= fy;
      }

      // 3. Central Anchor & Integration
      const maxBound = this.isMini ? 90 : 260;
      for (const node of nodes) {
        if (node === this.draggedNode) continue;

        if (node.id === this.focusNodeId) {
          // Anchor the focused note near origin
          node.vx -= node.x * 0.18;
          node.vy -= node.y * 0.18;
        } else {
          node.vx -= node.x * centerPull;
          node.vy -= node.y * centerPull;
        }

        node.vx = Math.max(-6, Math.min(6, node.vx * damping));
        node.vy = Math.max(-6, Math.min(6, node.vy * damping));
        node.x += node.vx;
        node.y += node.vy;

        // Hard bound constraint so nodes never drift off canvas
        const d = Math.hypot(node.x, node.y);
        if (d > maxBound) {
          node.x = (node.x / d) * maxBound;
          node.y = (node.y / d) * maxBound;
          node.vx = 0;
          node.vy = 0;
        }

        totalVelocity += Math.abs(node.vx) + Math.abs(node.vy);
      }

      if (this.stepCount > 25 && (totalVelocity / nodes.length) < 0.04) return true;
      if (this.stepCount > 90) return true;
      return false;
    }

    render() {
      const ctx = this.ctx;
      if (!ctx) return;
      const w = this.width || 0;
      const h = this.height || 0;
      if (w < 10 || h < 10) return;

      const dpr = this.dpr || 2;
      ctx.save();
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const isDark = this.theme === 'dark';
      const p = isDark ? {
        link: 'rgba(168, 130, 255, 0.24)',
        linkActive: 'rgba(196, 181, 253, 0.9)',
        nodeDefault: '#8b7ec8',
        nodePyq: '#c4b5fd',
        nodeHub: '#a882ff',
        focused: '#ffffff',
        focusedRing: 'rgba(168, 130, 255, 0.55)',
        hovered: '#d8b4fe',
        badgeBg: 'rgba(20, 19, 27, 0.92)',
        badgeBorder: 'rgba(168, 130, 255, 0.35)',
        badgeFg: '#f4f3f8'
      } : {
        link: 'rgba(109, 40, 217, 0.18)',
        linkActive: 'rgba(109, 40, 217, 0.85)',
        nodeDefault: '#7c3aed',
        nodePyq: '#4338ca',
        nodeHub: '#5b21b6',
        focused: '#2e1065',
        focusedRing: 'rgba(109, 40, 217, 0.35)',
        hovered: '#6d28d9',
        badgeBg: 'rgba(255, 255, 255, 0.94)',
        badgeBorder: 'rgba(109, 40, 217, 0.28)',
        badgeFg: '#1b1926'
      };

      const tx = this.transform.x;
      const ty = this.transform.y;
      const tk = this.transform.k;
      const toScreenX = (wx) => wx * tk + tx;
      const toScreenY = (wy) => wy * tk + ty;

      // Crisp screen-space edges (constant hairline thickness regardless of zoom)
      for (const link of this.simLinks) {
        const isConnected = this.hoveredNode && (link.source === this.hoveredNode || link.target === this.hoveredNode);
        ctx.beginPath();
        ctx.moveTo(toScreenX(link.source.x), toScreenY(link.source.y));
        ctx.lineTo(toScreenX(link.target.x), toScreenY(link.target.y));
        ctx.strokeStyle = isConnected ? p.linkActive : p.link;
        ctx.lineWidth = isConnected ? 1.6 : 1;
        ctx.stroke();
      }

      // Crisp screen-space nodes
      const labelsToDraw = [];
      for (const node of this.simNodes) {
        const isFocused = node.id === this.focusNodeId;
        const isHovered = node === this.hoveredNode;
        const sx = toScreenX(node.x);
        const sy = toScreenY(node.y);
        const baseR = node.radius * Math.min(1.5, Math.max(0.85, Math.sqrt(tk)));
        const r = baseR * (isHovered ? 1.25 : 1);

        if (isFocused || isHovered) {
          ctx.beginPath();
          ctx.arc(sx, sy, r + 4, 0, Math.PI * 2);
          ctx.fillStyle = p.focusedRing;
          ctx.fill();
        }

        ctx.beginPath();
        ctx.arc(sx, sy, r, 0, Math.PI * 2);
        const fillColor = isFocused
          ? p.focused
          : isHovered
            ? p.hovered
            : node.nodeType === 'hub'
              ? p.nodeHub
              : node.nodeType === 'pyq'
                ? p.nodePyq
                : p.nodeDefault;
        ctx.fillStyle = fillColor;
        ctx.fill();

        if (isHovered || isFocused || (!this.isMini && tk > 0.95)) {
          labelsToDraw.push({ node, sx, sy, r, isFocused, isHovered });
        }
      }

      // Draw crisp unscaled label pills on top of all nodes
      ctx.font = '500 11px Inter, system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';

      for (const item of labelsToDraw) {
        const rawText = item.node.title || item.node.id;
        const text = rawText.length > 26 ? `${rawText.slice(0, 24)}…` : rawText;
        const metrics = ctx.measureText(text);
        const padX = 7;
        const boxW = Math.ceil(metrics.width + padX * 2);
        const boxH = 19;
        const bx = Math.round(item.sx - boxW / 2) + 0.5;
        const by = Math.round(item.sy + item.r + 6) + 0.5;
        const radius = 5;

        ctx.beginPath();
        if (typeof ctx.roundRect === 'function') {
          ctx.roundRect(bx, by, boxW, boxH, radius);
        } else {
          ctx.rect(bx, by, boxW, boxH);
        }
        ctx.fillStyle = p.badgeBg;
        ctx.fill();
        ctx.strokeStyle = p.badgeBorder;
        ctx.lineWidth = 1;
        ctx.stroke();

        ctx.fillStyle = p.badgeFg;
        ctx.fillText(text, bx + boxW / 2, by + boxH / 2 + 0.5);
      }

      ctx.restore();
    }
  }

  window.ObsidianVaultApp = ObsidianVaultApp;

  document.addEventListener('DOMContentLoaded', () => {
    if (document.getElementById('note-container') || document.querySelector('.obsidian-workspace')) {
      window.ObsidianApp = new ObsidianVaultApp();
    }
  });
})();
