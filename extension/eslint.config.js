// ESLint 9 flat config.
// Scope: the typed migration layer (src/, entrypoints/) only.
// Legacy JS (public/, lib/, root-level *.js) is preserved verbatim during the
// incremental migration and is intentionally not linted here.
import tseslint from 'typescript-eslint';

export default [
  {
    ignores: [
      'node_modules/**',
      '.output/**',
      '.wxt/**',
      'public/**',
      'lib/**',
      'legacy-entrypoints/**',
      'tests/**',
      'scripts/**',
      'stores/**',
      '*.js',
      '*.mjs',
    ],
  },
  {
    files: ['src/**/*.ts', 'entrypoints/**/*.ts'],
    languageOptions: {
      parser: tseslint.parser,
      ecmaVersion: 2022,
      sourceType: 'module',
      globals: {
        // Web platform
        window: 'readonly',
        document: 'readonly',
        globalThis: 'readonly',
        console: 'readonly',
        fetch: 'readonly',
        URL: 'readonly',
        Blob: 'readonly',
        File: 'readonly',
        FileReader: 'readonly',
        FormData: 'readonly',
        Headers: 'readonly',
        Request: 'readonly',
        Response: 'readonly',
        AbortController: 'readonly',
        setTimeout: 'readonly',
        clearTimeout: 'readonly',
        setInterval: 'readonly',
        clearInterval: 'readonly',
        requestAnimationFrame: 'readonly',
        cancelAnimationFrame: 'readonly',
        MutationObserver: 'readonly',
        ResizeObserver: 'readonly',
        IntersectionObserver: 'readonly',
        WeakMap: 'readonly',
        Map: 'readonly',
        Set: 'readonly',
        Promise: 'readonly',
        TextEncoder: 'readonly',
        TextDecoder: 'readonly',
        crypto: 'readonly',
        location: 'readonly',
        navigator: 'readonly',
        localStorage: 'readonly',
        HTMLElement: 'readonly',
        HTMLImageElement: 'readonly',
        HTMLCanvasElement: 'readonly',
        Element: 'readonly',
        Node: 'readonly',
        Event: 'readonly',
        CustomEvent: 'readonly',
        Image: 'readonly',
        DOMParser: 'readonly',
        // Extension APIs
        chrome: 'readonly',
        browser: 'readonly',
      },
    },
    rules: {
      // Type-aware checks are owned by `tsc --noEmit` (strict mode).
      // `no-undef` is disabled for TS files — the compiler catches undefined
      // symbols via the lib/type roots in tsconfig.json.
      '@typescript-eslint/no-unused-vars': 'off',
      'no-undef': 'off',
      'no-constant-condition': ['error', { checkLoops: false }],
      'no-debugger': 'error',
      'no-dupe-keys': 'error',
      'no-unreachable': 'error',
      eqeqeq: ['error', 'smart'],
      'prefer-const': 'error',
      'no-var': 'error',
    },
  },
];
