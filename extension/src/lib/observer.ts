/**
 * MutationObserver wrapper with own-mutation suppression.
 * Ported from legacy content.js startObserver() with TypeScript types.
 *
 * Own-mutation suppression works two ways:
 * 1. A `running` flag suppresses callbacks while translation is in progress.
 * 2. Mutations originating inside elements marked with data-pg-ignore /
 *    .pg-bilingual / .pg-canvas-overlay are ignored (our injected nodes).
 * 3. The optional `suppress()` scope marks all mutations that occur while
 *    the callback runs (e.g. applying translations) so they never trigger
 *    another translation pass.
 */

/** Selector matching elements the extension injected itself. */
export const SELF_INJECTED_SELECTOR =
  '[data-pg-ignore], .pg-bilingual, .pg-canvas-overlay';

/** Callback invoked (debounced) when relevant new content appears. */
export type MutationHandler = () => void | Promise<void>;

export interface ObserverOptions {
  /** Debounce delay before invoking the handler (default 900 ms). */
  debounceMs?: number;
  /** Element to observe (default document.body). */
  root?: Element | Document;
}

export class SelfSuppressingObserver {
  private observer: MutationObserver | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private running = false;
  private suppressing = false;
  private readonly debounceMs: number;
  private readonly handler: MutationHandler;

  constructor(handler: MutationHandler, options: ObserverOptions = {}) {
    this.handler = handler;
    this.debounceMs = options.debounceMs ?? 900;
    this.root = options.root ?? document.body;
  }

  private readonly root: Element | Document;

  /** True while the handler is executing or inside suppress(). */
  get isBusy(): boolean {
    return this.running || this.suppressing;
  }

  /**
   * Run `fn` with own-mutation suppression active. Any DOM changes made
   * inside the function are ignored by the observer.
   */
  async suppress<T>(fn: () => T | Promise<T>): Promise<T> {
    this.suppressing = true;
    try {
      return await fn();
    } finally {
      this.suppressing = false;
    }
  }

  /** Start observing. No-op if already started. */
  start(): void {
    if (this.observer) return;
    this.observer = new MutationObserver((mutations) => {
      if (this.isBusy) return;
      if (!this.hasRelevantMutation(mutations)) return;
      this.schedule();
    });
    this.observer.observe(this.root, {
      childList: true,
      subtree: true,
      characterData: false,
    });
  }

  /** Stop observing and cancel any pending debounce. */
  stop(): void {
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    if (this.observer) {
      this.observer.disconnect();
      this.observer = null;
    }
  }

  /** True when at least one mutation is relevant (not our own injection). */
  private hasRelevantMutation(mutations: MutationRecord[]): boolean {
    for (const mutation of mutations) {
      const target = mutation.target;
      if (
        target instanceof Element &&
        target.closest &&
        target.closest(SELF_INJECTED_SELECTOR)
      ) {
        continue;
      }
      for (const node of Array.from(mutation.addedNodes)) {
        if (
          node.nodeType === Node.ELEMENT_NODE &&
          node instanceof Element &&
          node.closest &&
          node.closest('[data-pg-ignore]')
        ) {
          continue;
        }
        return true;
      }
      // Removed nodes are relevant only if they are not our injected overlays.
      for (const node of Array.from(mutation.removedNodes)) {
        if (
          node instanceof Element &&
          node.classList &&
          node.classList.contains('pg-canvas-overlay')
        ) {
          continue;
        }
        return true;
      }
    }
    return false;
  }

  private schedule(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.run();
    }, this.debounceMs);
  }

  private async run(): Promise<void> {
    if (this.running || this.suppressing) return;
    this.running = true;
    try {
      await this.suppress(() => this.handler());
    } finally {
      this.running = false;
    }
  }
}
