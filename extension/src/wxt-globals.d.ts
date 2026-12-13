/**
 * WXT auto-imported globals.
 *
 * These are normally generated in .wxt/types/imports.d.ts but we declare
 * them here so tsc --noEmit works without requiring a prior wxt prepare.
 */
declare function defineBackground(fn: () => void): void;
declare function defineBackground(config: { main(): void }): void;

declare function defineContentScript(config: {
  matches: string[];
  runAt?: 'document_start' | 'document_end' | 'document_idle';
  allFrames?: boolean;
  matchAboutBlank?: boolean;
  main(): void;
}): void;
