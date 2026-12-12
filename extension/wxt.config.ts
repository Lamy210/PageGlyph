import { defineConfig } from 'wxt';

export default defineConfig({
  manifest: {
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
      default_popup: './entrypoints/popup.html',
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
      page: './entrypoints/options.html',
      open_in_tab: true,
    },
  },
  runner: {
    chromiumArgs: ['--user-data-dir=./.wxt/chrome-profile'],
  },
});
