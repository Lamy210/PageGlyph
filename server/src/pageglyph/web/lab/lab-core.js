/* Pure helpers for the browser OCR lab (also loaded by Node tests). */
(function (global) {
  "use strict";

  function chooseBackend(caps, pixels) {
    const size = Number(pixels) || 0;
    if (caps && caps.webgpu && size > 0 && size <= 8_000_000) return "webgpu";
    if (caps && caps.wasm) return "wasm";
    return "server";
  }

  function polygonRect(poly) {
    if (!Array.isArray(poly) || !poly.length) return { x: 0, y: 0, width: 0, height: 0 };
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const point of poly) {
      if (!Array.isArray(point) || point.length < 2) continue;
      const x = Number(point[0]);
      const y = Number(point[1]);
      if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
      minX = Math.min(minX, x);
      minY = Math.min(minY, y);
      maxX = Math.max(maxX, x);
      maxY = Math.max(maxY, y);
    }
    if (!Number.isFinite(minX)) return { x: 0, y: 0, width: 0, height: 0 };
    return { x: minX, y: minY, width: Math.max(1, maxX - minX), height: Math.max(1, maxY - minY) };
  }

  function itemRect(item) {
    if (item && Array.isArray(item.poly) && item.poly.length) return polygonRect(item.poly);
    const geometry = (item && item.geometry) || {};
    return {
      x: Number(geometry.X || geometry.x || 0),
      y: Number(geometry.Y || geometry.y || 0),
      width: Math.max(1, Number(geometry.width || 1)),
      height: Math.max(1, Number(geometry.height || 1)),
    };
  }

  function normalizeText(text) {
    return String(text || "").replace(/\s+/g, "").trim();
  }

  function levenshtein(left, right) {
    const a = normalizeText(left);
    const b = normalizeText(right);
    if (!a.length) return b.length;
    if (!b.length) return a.length;
    let previous = Array.from({ length: b.length + 1 }, (_, index) => index);
    for (let i = 1; i <= a.length; i += 1) {
      const current = [i];
      for (let j = 1; j <= b.length; j += 1) {
        const cost = a[i - 1] === b[j - 1] ? 0 : 1;
        current[j] = Math.min(current[j - 1] + 1, previous[j] + 1, previous[j - 1] + cost);
      }
      previous = current;
    }
    return previous[b.length];
  }

  function cer(hypothesis, reference) {
    const ref = normalizeText(reference);
    if (!ref.length) return null;
    return levenshtein(hypothesis, ref) / ref.length;
  }

  function joinItems(items) {
    return (items || [])
      .map((item) => (item && (item.text || "")) || "")
      .filter(Boolean)
      .join("");
  }

  function percent(value) {
    return value == null ? "—" : `${(value * 100).toFixed(1)}%`;
  }

  const API = { chooseBackend, polygonRect, itemRect, normalizeText, levenshtein, cer, joinItems, percent };
  global.PageGlyphLab = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})(typeof globalThis !== "undefined" ? globalThis : this);
