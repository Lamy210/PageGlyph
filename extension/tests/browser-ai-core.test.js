import test from "node:test";
import assert from "node:assert/strict";
import "../lib/browser-ai-core.js";

const AI = globalThis.PageGlyphBrowserAI;

test("chunkTexts respects item and character limits", () => {
  assert.deepEqual(AI.chunkTexts(["a", "b", "c"], 2, 100), [["a", "b"], ["c"]]);
  assert.deepEqual(AI.chunkTexts(["aaaa", "bbbb", "cc"], 10, 6), [["aaaa"], ["bbbb", "cc"]]);
});

test("buildMessages asks for a same-length JSON array", () => {
  const messages = AI.buildMessages(["one", "two"], "ja", "en");
  assert.equal(messages.length, 2);
  assert.equal(messages[0].role, "system");
  assert.match(messages[0].content, /Japanese/);
  assert.match(messages[0].content, /English/);
  assert.deepEqual(JSON.parse(messages[1].content).texts, ["one", "two"]);
});

test("parseTranslations accepts JSON, fenced JSON and numbered lines", () => {
  assert.deepEqual(AI.parseTranslations('["a","b"]', 2), ["a", "b"]);
  assert.deepEqual(AI.parseTranslations('```json\n["a","b"]\n```', 2), ["a", "b"]);
  assert.deepEqual(AI.parseTranslations("1. a\n2. b", 2), ["a", "b"]);
  assert.deepEqual(AI.parseTranslations('["a" "b"]', 2), ["a", "b"]);
  assert.deepEqual(AI.parseTranslations('["a" "extra"]', 1), ["a"]);
  assert.deepEqual(AI.parseTranslations("only", 1), ["only"]);
  assert.throws(() => AI.parseTranslations('["a"]', 2));
});

test("translateWithWebLLM batches and preserves order", async () => {
  const engine = {
    chat: {
      completions: {
        create: async ({ messages }) => {
          const texts = JSON.parse(messages[1].content).texts;
          return { choices: [{ message: { content: JSON.stringify(texts.map((t) => `T:${t}`)) } }] };
        },
      },
    },
  };
  const out = await AI.translateWithWebLLM(engine, ["a", "b", "c"], "ja", "en", { maxItems: 2 });
  assert.deepEqual(out, ["T:a", "T:b", "T:c"]);
});

test("translateWithWasm handles the pipeline result shape", async () => {
  const pipe = async (text) => [{ translation_text: `W:${text}` }];
  assert.deepEqual(await AI.translateWithWasm(pipe, ["a", "b"]), ["W:a", "W:b"]);
});

test("loaders report missing bundles clearly", async () => {
  delete globalThis.PageGlyphWebLLM;
  delete globalThis.PageGlyphTransformers;
  await assert.rejects(() => AI.loadWebLLM("m"), /not bundled/);
  await assert.rejects(() => AI.loadWasm("m"), /not installed/);
});
