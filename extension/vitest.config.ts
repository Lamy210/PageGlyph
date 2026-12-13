import { defineConfig } from 'vitest/config';

// Vitest owns TypeScript unit tests only.
// - tests/e2e/** are Playwright specs → run via `npm run test:e2e`
// - tests/*.test.js are legacy node:test suites → run via `npm run test:unit`
export default defineConfig({
  test: {
    include: ['src/**/*.test.ts', 'tests/unit/**/*.test.ts'],
    exclude: [
      'node_modules/**',
      '.output/**',
      '.wxt/**',
      'tests/e2e/**',
      'tests/*.test.js',
      'tests/*.mjs',
    ],
    passWithNoTests: true,
  },
});
