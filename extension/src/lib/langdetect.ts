/**
 * Language detection and skip rules for translation.
 * Ported from legacy content.js looksLikeTarget() with expanded coverage.
 *
 * Provides:
 * - Heuristic script-based language detection (no external deps)
 * - Skip rules: don't translate if source ≈ target language
 * - Configurable preserve-languages list
 */

/** Supported script families for heuristic detection. */
export type ScriptFamily = 'latin' | 'cjk' | 'kana' | 'hangul' | 'arabic' | 'devanagari' | 'cyrillic' | 'thai' | 'other';

/** Unicode range tests for script identification. */
const SCRIPT_TESTS: Array<{ family: ScriptFamily; test: RegExp }> = [
  { family: 'kana', test: /[\u3040-\u309F\u30A0-\u30FF]/ },
  { family: 'cjk', test: /[\u4E00-\u9FFF\u3400-\u4DBF]/ },
  { family: 'hangul', test: /[\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F]/ },
  { family: 'arabic', test: /[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF]/ },
  { family: 'devanagari', test: /[\u0900-\u097F]/ },
  { family: 'cyrillic', test: /[\u0400-\u04FF\u0500-\u052F]/ },
  { family: 'thai', test: /[\u0E00-\u0E7F]/ },
  { family: 'latin', test: /[A-Za-z\u00C0-\u024F]/ },
];

/**
 * Identify the dominant script family in a string.
 * Returns 'other' if no recognized script is found.
 */
export function detectScript(text: string): ScriptFamily {
  if (!text) return 'other';
  const counts = new Map<ScriptFamily, number>();
  for (const char of text) {
    for (const { family, test } of SCRIPT_TESTS) {
      if (test.test(char)) {
        counts.set(family, (counts.get(family) || 0) + 1);
        break;
      }
    }
  }
  let best: ScriptFamily = 'other';
  let max = 0;
  for (const [family, count] of counts) {
    if (count > max) {
      max = count;
      best = family;
    }
  }
  return best;
}

/** Map ISO language codes to their expected script families. */
const LANG_SCRIPT_MAP: Record<string, ScriptFamily> = {
  ja: 'kana',
  zh: 'cjk',
  'zh-cn': 'cjk',
  'zh-tw': 'cjk',
  ko: 'hangul',
  ar: 'arabic',
  fa: 'arabic',
  ur: 'arabic',
  hi: 'devanagari',
  mr: 'devanagari',
  ne: 'devanagari',
  ru: 'cyrillic',
  uk: 'cyrillic',
  bg: 'cyrillic',
  th: 'thai',
  en: 'latin',
  fr: 'latin',
  de: 'latin',
  es: 'latin',
  pt: 'latin',
  it: 'latin',
  nl: 'latin',
  pl: 'latin',
  tr: 'latin',
  vi: 'latin',
};

/**
 * Check whether text appears to be in the given target language.
 * Used to skip no-op translations where source ≈ target.
 *
 * @param text - The text to check
 * @param targetLang - ISO language code (e.g. 'ja', 'en', 'zh')
 * @returns true if the text's dominant script matches the target language's script
 */
export function looksLikeTarget(text: string, targetLang: string): boolean {
  if (!text || !targetLang) return false;
  const lang = targetLang.toLowerCase().trim();
  const expectedScript = LANG_SCRIPT_MAP[lang];
  if (!expectedScript) return false;
  const actualScript = detectScript(text);
  // Special case: Japanese uses both kana and cjk
  if (lang === 'ja') {
    return actualScript === 'kana' || actualScript === 'cjk';
  }
  return actualScript === expectedScript;
}

/**
 * Determine whether a text entry should be skipped based on language rules.
 *
 * @param text - The text content
 * @param targetLang - The configured target language
 * @param preserveLanguages - Optional list of languages/scripts to never translate
 * @returns true if translation should be skipped
 */
export function shouldSkipTranslation(
  text: string,
  targetLang: string,
  preserveLanguages?: string[],
): boolean {
  if (!text || text.trim().length < 2) return true;
  // Skip if text already looks like the target language
  if (looksLikeTarget(text, targetLang)) return true;
  // Skip if text is in a preserved language
  if (preserveLanguages && preserveLanguages.length > 0) {
    const script = detectScript(text);
    for (const lang of preserveLanguages) {
      const preservedScript = LANG_SCRIPT_MAP[lang.toLowerCase()];
      if (preservedScript && script === preservedScript) return true;
    }
  }
  return false;
}
