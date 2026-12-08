import test from "node:test";
import assert from "node:assert/strict";
import "../../server/src/pageglyph/web/lab/lab-core.js";

const L = globalThis.PageGlyphLab;

test("chooseBackend prefers WebGPU then WASM then server", () => {
  assert.equal(L.chooseBackend({ webgpu: true, wasm: true }, 1_000_000), "webgpu");
  assert.equal(L.chooseBackend({ webgpu: true, wasm: true }, 10_000_000), "wasm");
  assert.equal(L.chooseBackend({ webgpu: false, wasm: true }, 1_000_000), "wasm");
  assert.equal(L.chooseBackend({ webgpu: false, wasm: false }, 1_000_000), "server");
});

test("polygonRect handles quad points", () => {
  assert.deepEqual(L.polygonRect([[10, 20], [110, 20], [110, 70], [10, 70]]), {
    x: 10,
    y: 20,
    width: 100,
    height: 50,
  });
});

test("itemRect accepts server geometry", () => {
  assert.deepEqual(L.itemRect({ geometry: { X: 5, Y: 6, width: 20, height: 10 } }), {
    x: 5,
    y: 6,
    width: 20,
    height: 10,
  });
});

test("CER ignores whitespace and handles empty references", () => {
  assert.equal(L.cer("Hello world", "Hello world"), 0);
  assert.equal(L.cer("Hello", ""), null);
  assert.equal(L.cer("Hallo", "Hello"), 0.2);
});

test("joinItems concatenates non-empty lines", () => {
  assert.equal(L.joinItems([{ text: "a" }, { text: "" }, { text: "b" }]), "ab");
});
