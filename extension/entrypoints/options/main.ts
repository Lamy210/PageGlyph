/**
 * Options page entrypoint.
 * Task 22: Full TypeScript migration from legacy options.js.
 */
import { initOptions } from '../../src/lib/options';

void initOptions().catch((error) => {
  console.debug('PageGlyph options init failed', error);
});
