import test from "node:test";
import assert from "node:assert/strict";
import "../lib/shared.js";
const shared = globalThis.PageGlyphShared;

test("chunk splits without losing items", () => {
  assert.deepEqual(shared.chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]]);
  assert.deepEqual(shared.chunk([], 10), []);
});

test("hashString is stable and differs", () => {
  assert.equal(shared.hashString("abc"), shared.hashString("abc"));
  assert.notEqual(shared.hashString("abc"), shared.hashString("abd"));
});

test("hasTranslatableChars keeps Japanese and rejects punctuation", () => {
  assert.equal(shared.hasTranslatableChars("こんにちは世界"), true);
  assert.equal(shared.hasTranslatableChars("12345"), true);
  assert.equal(shared.hasTranslatableChars("!!!"), false);
  assert.equal(shared.hasTranslatableChars("…"), false);
});

test("apiUrl normalises trailing slashes", () => {
  assert.equal(
    shared.apiUrl({ serverUrl: "http://127.0.0.1:51042/" }, "/api/v1/health"),
    "http://127.0.0.1:51042/api/v1/health"
  );
});

test("default settings are local-only", () => {
  assert.equal(shared.DEFAULT_SETTINGS.serverUrl, "http://127.0.0.1:51042");
  assert.equal(shared.DEFAULT_SETTINGS.token, "");
  assert.equal(shared.DEFAULT_SETTINGS.translateText, true);
});

test("isAllowedImageUrl accepts only http(s)", () => {
  assert.equal(shared.isAllowedImageUrl("https://example.com/a.png"), true);
  assert.equal(shared.isAllowedImageUrl("http://127.0.0.1:8080/a.png"), true);
  assert.equal(shared.isAllowedImageUrl("file:///etc/passwd"), false);
  assert.equal(shared.isAllowedImageUrl("chrome-extension://abc/a.png"), false);
  assert.equal(shared.isAllowedImageUrl("not a url"), false);
});
