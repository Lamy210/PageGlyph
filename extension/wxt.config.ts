import { defineConfig } from 'wxt';

export default defineConfig({
  manifest: (env) => {
    const base = {
      name: 'PageGlyph',
      description:
        'Local-first translation for page text, images, canvas, SVG and scanned PDFs. Nothing leaves your machine without consent.',
      permissions: ['storage', 'activeTab', 'scripting', 'contextMenus'],
      host_permissions: [
        'http://127.0.0.1:51042/*',
        'http://localhost:51042/*',
      ],
      optional_host_permissions: ['http://*/*', 'https://*/*'],
      content_security_policy: {
        extension_pages:
          "script-src 'self' 'wasm-unsafe-eval'; object-src 'self'",
      },
      action: {
        default_title: 'Translate with PageGlyph',
        default_popup: 'popup.html',
        default_icon: {
          16: '/icons/icon16.png',
          32: '/icons/icon32.png',
          48: '/icons/icon48.png',
          128: '/icons/icon128.png',
        },
      },
      icons: {
        16: '/icons/icon16.png',
        32: '/icons/icon32.png',
        48: '/icons/icon48.png',
        128: '/icons/icon128.png',
      },
      options_ui: {
        page: 'options.html',
        open_in_tab: true,
      },
      // Legacy JS content script — preserved during incremental TS migration
      content_scripts: [
        {
          matches: ['<all_urls>'],
          js: ['lib/shared.js', 'content.js'],
          run_at: 'document_idle' as const,
          all_frames: true,
          match_about_blank: true,
        },
      ],
    };

    if (env.browser === 'firefox') {
      return {
        ...base,
        background: { scripts: ['lib/shared.js', 'background.js'] },
        browser_specific_settings: {
          gecko: {
            id: 'pageglyph@lamy210.github.io',
            strict_min_version: '128.0',
          },
        },
      };
    }

    // Chrome MV3
    return {
      ...base,
      minimum_chrome_version: '120',
      permissions: [...base.permissions, 'offscreen'],
      background: { service_worker: 'background.js' },
    };
  },
  runner: {
    chromiumArgs: ['--user-data-dir=./.wxt/chrome-profile'],
  },
});
