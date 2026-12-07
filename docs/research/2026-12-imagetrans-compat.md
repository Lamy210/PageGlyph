# ImageTrans Compatibility Specification for PageGlyph

**Date:** 2026-12-08  
**Status:** Research report / interface specification. No product code.  
**Target:** A local, Apache-2.0 ImageTrans-compatible server ("PageGlyph") that the official ImageTrans browser extensions and scripts can use without modification.

---

## 0. Sources, versions, and confidence

| Source | Revision inspected | Date | License status | Use in this report |
|---|---|---:|---|---|
| `xulihang/ImageTrans_wsServer` (B4J) | `c774d8abbd821c3bf65056ccfd44287a2a1a7675` | 2026-11-19 | No `LICENSE` file; `swagger.json` has no license field. Treat as all-rights-reserved. | Primary wire/HTTP implementation. |
| `xulihang/ImageTrans_chrome_extension` | `01626bf244edf7b510e383da591d1ad9ef91e77f`; manifest version 5.92 | 2026-12-01 | **GPL-3.0** (README and `LICENSE`). The task brief said GPLv2; the actual repository is GPLv3. | Client behavior, defaults, rendering. Study only; no code copied. |
| `xulihang/ImageTrans_firefox_extension` | shallow clone at time of research | 2026-12 | Same code family / GPL-3.0. | Confirmed parity of endpoints and defaults. |
| `xulihang/image-translation-server` (Python) | `5aa8a02673bd22c65876cb6d9d49f26ca96e678b` | 2026-10-13 | No `LICENSE` file. Treat as all-rights-reserved. | Secondary implementation and divergence notes. |
| `xulihang/ImageTrans-docs_en` | `956ecd4509c7d61c26be2f834908c74e0ede287b` | 2026-11-21 | Docs repo; no code reuse. | Docs on server, APIs, ChatGPT. |
| `xulihang/ImageTrans_plugins` (`chatGPTMT`) | shallow clone at time of research | 2026-12 | No `LICENSE` file. Treat as all-rights-reserved. | Plugin config, prompt keys, request/response contract. Study only. |
| `xulihang/ImageTrans-Android` | shallow clone at time of research | 2026-12 | **GPL-3.0**. | Reference server/client; interface study only. |
| `xulihang/ImageTrans_Server` (old B4J) | shallow clone | historical | No license file observed. | Historical, not the extension API. |
| `xulihang/ImageTrans-skills` | shallow clone | 2026-12 | No license file observed. | CLI/settings examples. |
| Live public service `https://service.basiccat.org:51043` | probed 2026-12-07/08 | — | BasicCAT-operated. | Header, `/version`, `/list`, `/stats`, CORS verification. |
| BasicCAT blog posts | fetched 2026-12-08 | — | — | Certificate/DNS and API usage confirmation. |

**Confidence labels used below:** `[SRC]` verified directly in source, `[LIVE]` verified against the public service, `[DOC]` documented by the vendor, `[INF]` inferred from client behavior or protocol conventions.

---

## 1. Executive summary: the compatibility contract

PageGlyph must present **two interfaces** if it wants to be a drop-in replacement:

1. **HTTP facade** on `51042` (plain) and `51043` (TLS), used by the Chrome/Firefox extension and scripts.
2. **WebSocket server** at `/imagetrans`, used by the ImageTrans desktop client when PageGlyph acts as a bridge/relay. If PageGlyph performs translation itself, the WebSocket side is optional for extension-only use, but then the desktop client cannot attach as a worker.

The minimum extension-compatible surface is small: **`POST /translate`**, with `GET /list` used by the "Check existing instances" UI. The scan-translator web UI additionally uses **`POST /translateRegion`**; the desktop bridge uses **`POST /image`** and the WebSocket protocol.

Critical correction to common assumptions:

- The B4J server listens on **HTTP `51042`** and **HTTPS `51043`**.
- The current Chrome/Firefox extension default server URL is **`https://local.basiccat.org:51043`**, not `http://127.0.0.1:51042`. `local.basiccat.org` is a public DNS name that resolves to `127.0.0.1` `[LIVE]`.
- The standalone `translator.html` fallback uses `http://127.0.0.1:51042/translate` when opened from `file://`. When served from a host other than `www.basiccat.org`, it uses the relative endpoint string `translate` (not `/translate`) and does **not** append another path. `[SRC]`
- The extension never uses `/version`, `/stats`, `/settings`, `/index`, or `/ocr` in its normal translation path. It does use `/list` for the instance-check button. `[SRC]`

If PageGlyph only needs to serve the extension, implement `/translate` and `/list` first, then `/translateRegion`. If it needs the desktop as a worker, implement the WebSocket protocol exactly.

---

## 2. Listeners, TLS, DNS, and CORS

### 2.1 Ports and paths

| Listener | Default | Notes |
|---|---:|---|
| HTTP | `51042` | B4J `srvr.Port = 51042` `[SRC]`. Plain HTTP. |
| HTTPS | `51043` | `ConfigureSSLAndStart(51043)` `[SRC]`. Enabled if `server.jks` exists, otherwise the bundled `certificate.jks` is used. |
| WebSocket | `/imagetrans` | `srvr.AddWebSocket("/imagetrans", "ImageTrans")` `[SRC]`. Case-sensitive. |
| Static root | `/` | Serves the `www` folder (`StaticFilesFolder`). If `www/index.html` is absent, `IndexFilter` redirects to `/index`. `[SRC]` |

The Python server uses port `5000` by default and does not expose a WebSocket server; the Android app uses `51042` for its own `/translate` only. PageGlyph should target the B4J ports for compatibility.

### 2.2 TLS behavior and the default-URL trap

`[SRC]` The B4J server:

- Uses `server.jks` if present (password `changeit`).
- Otherwise copies `certificate.jks` from assets (password `xulihang`) and uses it.
- If the certificate is expired, tries to re-download `certificate.jks` from `https://cdn.jsdelivr.net/gh/xulihang/ImageTrans_wsServer@gh-pages/certificate.jks`.
- Does **not** force HTTP-to-HTTPS redirect: `HttpsFilter` exists but the `AddFilter("/*", ...)` call is commented out. `[SRC]`
- Copies an optional `rootCA.crt` into `www/rootCA.crt`, and `index.html` links to `../rootCA.crt` for iOS trust. `[SRC]`

`[DOC]` The certificate is issued by ZeroSSL for `local.basiccat.org` using `acme.sh` DNS-01. The private key and JKS are in the upstream repository/release assets. **Do not copy them into PageGlyph.** They are private key material and are not licensed for redistribution.

`[LIVE]` DNS:

```
local.basiccat.org    -> 127.0.0.1
service.basiccat.org  -> 144.34.164.64
```

**Compatibility consequence:** an unmodified extension with default settings will try `https://local.basiccat.org:51043` and expect a certificate valid for `local.basiccat.org`. PageGlyph cannot legitimately obtain that certificate for a third-party domain. Therefore:

- "API compatible" is achievable; "zero-config default-URL compatible with no certificate warning" is not, unless the user changes the server URL or accepts a self-signed certificate.
- PageGlyph should generate its own certificate (mkcert, a local CA, or a user-owned domain). Do not ship BasicCAT's JKS, `rootCA.crt`, or `ImageTrans.pem`.
- For local testing, `http://127.0.0.1:51042` works in many browsers/extensions, but requests from a public HTTPS page to the loopback address are subject to mixed-content and Private Network Access (PNA) rules. Implement the PNA header below.

### 2.3 CORS and Private Network Access headers

B4J uses two layers: a Jetty `CrossOriginFilter` and handler-set headers. `[SRC]` `[LIVE]`

**Preflight `OPTIONS /translate` observed live:**

```http
HTTP/1.1 200 OK
Access-Control-Allow-Origin: https://example.com
Access-Control-Allow-Credentials: true
Access-Control-Max-Age: 1800
Access-Control-Allow-Methods: GET,POST,HEAD,OPTIONS
Access-Control-Allow-Headers: X-Requested-With,Content-Type,Accept,Origin
Access-Control-Allow-Private-Network: true
Allow: GET, HEAD, POST, PUT, DELETE, TRACE, OPTIONS
Content-Length: 0
```

The origin is **reflected**, not `*`, because the Jetty filter is configured with `allowCredentials:true`. `[SRC]` `[LIVE]`

**Actual `POST /translate` response headers observed live:**

```http
Access-Control-Allow-Private-Network: true
Access-Control-Allow-Origin: *
Access-Control-Allow-Methods: POST, GET, OPTIONS, HEAD, DELETE, PUT
Access-Control-Max-Age: 3600
Access-Control-Allow-Headers: Access-Control-Allow-Headers, Origin, Accept, X-Requested-With, Content-Type, Access-Control-Request-Method, Access-Control-Request-Headers, Authorization, api_key
```

`/translateRegion` sets the same handler headers. `/stats` sets only:

```http
Access-Control-Allow-Origin: *
Access-Control-Allow-Private-Network: true
```

`/list`, `/version`, `/image`, `/translator`, `/scantranslator`, `/settings`, `/index` do **not** set CORS headers. `/list` is normally opened in a new tab, so CORS is not required. `[SRC]` `[LIVE]`

**CORS configuration in B4J** `[SRC]`:

- `/translate`: origins `*`, methods `GET,POST,HEAD,OPTIONS`, headers `X-Requested-With,Content-Type,Accept,Origin`, credentials true, preflight max age 1800, chain preflight true.
- `/translateRegion`: same.
- `/stats`: origins `*`, methods `GET,HEAD,OPTIONS`, same headers.

**PageGlyph recommendation:** add `Access-Control-Allow-Origin` and `Access-Control-Allow-Private-Network: true` to **all** responses, including OPTIONS preflight, and reflect the request origin when credentials are requested. This is a superset of B4J and avoids browser-specific failures. Keep the exact B4J quirk only if a test insists on byte-level equality.

### 2.4 Request size and timeouts

| Limit | Value | Source |
|---|---:|---|
| Max form content size | `10,000,000` bytes (10 MB) | B4J `setMaxFormContentSize(10*1000*1000)` `[SRC]` |
| Max multipart `/image` size | `10,000,000` bytes | `req.GetMultipartData(..., 10000000)` `[SRC]` |
| HTTP translation wait | `240,000` ms | `If waited>1000*240` `[SRC]` |
| Poll interval | 1,000 ms | `Sleep(1000)` `[SRC]` |
| WebSocket app heartbeat | about 30 s | Release notes; client sends `keep_alive` `[DOC]` `[SRC]` |
| ChatGPT plugin HTTP timeout | `1,200,000` ms (20 min) | Plugin `job.GetRequest.Timeout` `[SRC]` |
| Python server timeout | 240 s | Python `timeout = 240` `[SRC]` |
| Python max body | unlimited | Flask `MAX_CONTENT_LENGTH = None` `[SRC]` |
| Android request size | 64 MB | Android `MAX_REQUEST` `[SRC]` |

PageGlyph should accept at least 10 MB, preferably 64 MB, and keep HTTP read/write timeouts above 240 s.

---

## 3. HTTP API specification

### 3.1 Conventions

- The B4J handlers read parameters with `req.GetParameter(...)`. They do **not** explicitly require POST. The extension uses `POST` with `application/x-www-form-urlencoded; charset=UTF-8`. Query-string parameters also work in B4J `[SRC]` `[INF]`.
- Response bodies are UTF-8 JSON or plain text. B4J sets `Content-Type: application/json` without a charset. Use UTF-8.
- Most application-level failures return **HTTP 200** with a plain-text or JSON error body. Do not return 4xx for "busy", "no connection", "timeout", or "password incorrect" if you want the extension's error paths to behave like the original.
- The extension's `doFetch` treats a non-2xx response as a network failure and throws; that changes its fallback behavior. `[SRC]`
- No ETag/Last-Modified/cache headers are set by B4J. The extension uses `cache:'no-store'`. PageGlyph should set `Cache-Control: no-store` for safety; it is not required for compatibility.

### 3.2 Endpoint matrix

| Method | Path | Auth | Request | Success response | Notes |
|---|---|---|---|---|---|
| POST | `/translate` | optional password | form-urlencoded | JSON, HTML, or JSONP | Primary extension endpoint. |
| POST | `/translateRegion` | optional password | form-urlencoded | JSON | Scan translator. No `type`/`callback` in B4J. |
| POST | `/image` | none | multipart/form-data | text `success` | Internal desktop upload. |
| GET | `/list` | none | — | JSON array | Connected instances. |
| GET | `/version` | none | — | text `2.2.0` | No Content-Type observed. |
| GET | `/stats` | none | — | JSON | IP counts; not in Swagger. |
| GET | `/translator` | none | — | HTML | Whole-image UI. |
| GET | `/scantranslator` | none | — | HTML | Region/camera UI. |
| GET | `/settings` | none | — | HTML | Standalone settings UI. |
| GET | `/index` | none | — | HTML | Landing page. |
| GET | `/` | none | — | static or redirect | Serves `www`, redirects to `/index` if no `www/index.html`. |
| OPTIONS | `/translate`, `/translateRegion`, `/stats` | none | preflight | CORS headers | Jetty filter. |
| WS | `/imagetrans` | `ws_secret` for `default*` names | WebSocket | JSON messages | Desktop relay. |
| — | `/ocr` | — | — | — | **Does not exist.** OCR is internal. |
| — | `/api/*` | — | — | — | Python-only async API, not the extension API. |

### 3.3 `POST /translate`

#### Request parameters

| Parameter | Type | Required | Semantics |
|---|---|---|---|
| `src` | string | yes (Swagger) | Source image as a data URI (`data:image/...;base64,...`) or a file path on the server. B4J does not validate emptiness. |
| `displayName` | string | no | Target instance. Empty → `"default"`. |
| `password` | string | no | Password for the named instance. Empty string if omitted. |
| `sourceLang` | string | no | Source language code, e.g. `ja`, `en`, `zh`. Empty → desktop project setting. `auto` is accepted by the extension but usually omitted. |
| `targetLang` | string | no | Target language code. Empty → desktop project setting. |
| `projectSettings` | string | no | Opaque string, usually JSON, applied to the desktop project. |
| `apis` | string | no | JSON string of API configs. The standalone settings/translator page sends `{"chatGPT":{"host":"...","key":"...","model":"..."}}`; the extension's whole-image path does **not** send this field (its own OpenAI mode is browser-local). |
| `template` | string | no | One of `general`, `manga`, `cg`, `comics`, `chinese-manhua`, `webtoon` (Swagger enum). Desktop selects its template. |
| `workflow` | string | no | Opaque workflow name/string. Passed to desktop; Python ignores it. |
| `saveToFile` | string | no | Exact `"true"` and `src` starting with `data` → decode base64 to a temp file and send the path. |
| `withoutImage` | string | no | `"true"` asks the desktop not to return a translated image. Advisory; B4J still returns `img` if a path exists. |
| `headless` | string | no | Extension always sends `"true"`. B4J ignores it. Python uses it for `-Dglass.platform=headless`, which is unreliable with bundled JavaFX 23. |
| `type` | string | no | `"html"` returns an `<img>` tag; anything else returns JSON. |
| `callback` | string | no | If non-empty, wraps the final JSON as `callback(json)`. |

#### Dispatch and ordering `[SRC]`

1. Set CORS headers.
2. If there are no WebSocket connections: `200`, body `no imagetrans is connected` (plain text).
3. `displayName = parameter or "default"`.
4. Optional `tokens` file: if `password` is one of the lines, treat as paid user (`freeTimes=100`, clear password).
5. If `displayName` does not start with `default` and `password` is non-empty, verify against the instance password. On mismatch: `200`, `Content-Type: application/json`, body:
   ```json
   {"success":false,"message":"incorrect password"}
   ```
6. Optional `public` file: if the target instance has no password and the client IP count exceeds the limit, return a warning image/box with `success:true` (see §3.10).
7. Parse remaining parameters.
8. If `saveToFile == "true"` and `src` starts with `data`, strip the `data:...;base64,` prefix, decode to `www/tmp/<DateTime.Now>`, and replace `src` with the path. If the client is on the local network, send the absolute path; otherwise send only the filename. `[SRC]`
9. Create a unique request key, register a pending result, and dispatch to an instance.
10. If dispatch returns empty: `200`, body `all instances are busy` (plain text).
11. Wait up to 240 s, with re-dispatch checks.
12. On success, read the output file, base64-encode it into `img`, parse `imgMap`, and return.

#### Success response shapes

**JSON, image + boxes:**

```json
{
  "success": true,
  "img": "/9j/4AAQSkZJRgABAQAAAQABAAD...",
  "imgMap": {
    "boxes": [
      {
        "text": "こんにちは",
        "target": "Hello",
        "geometry": { "X": 100, "Y": 200, "width": 300, "height": 50 },
        "targetGeometry": { "X": 100, "Y": 200, "width": 300, "height": 50 }
      }
    ]
  }
}
```

`img` is **raw base64**, no `data:` prefix. B4J reads whatever file the desktop produced; the extension prepends `data:image/jpeg;base64,` unconditionally. `[SRC]` Therefore return JPEG bytes for maximum compatibility. If you return WebP or PNG, many browsers will sniff and render, but the MIME prefix is wrong and some clients may fail.

**JSON, boxes only (`withoutImage=true`):**

```json
{
  "success": true,
  "imgMap": {
    "boxes": [
      {
        "text": "こんにちは",
        "target": "Hello",
        "geometry": { "X": 100, "Y": 200, "width": 300, "height": 50 }
      }
    ]
  }
}
```

If the desktop returns no image path, `img` is absent. If `imgMapString` is empty, `imgMap` is absent. On success with neither, the body can be just `{"success":true}`; the extension then alerts "bad result" because it needs `imgMap`. `[SRC]`

**HTML (`type=html`):**

```http
Content-Type: text/html
```

```html
<img src="data:image/jpeg;base64,/9j/4AAQ..."  alt="result" />
```

Exact B4J format has **two spaces** before `alt` and a space before `/>`. If no image was produced, the base64 is empty and the tag is broken. `type=html` takes precedence over `callback`; the callback is ignored. `[SRC]`

**JSONP (`callback` set, no `type=html`):**

```http
Content-Type: text/html
```

```javascript
myCallback({"success":true,"img":"...","imgMap":{"boxes":[]}})
```

B4J deliberately (or accidentally) sends `text/html`, not `application/javascript`. Modern browsers may refuse to execute a classic script with `text/html`; the Python server uses `application/javascript`. To be byte-exact, use `text/html`; to be functionally correct for modern JSONP consumers, use `application/javascript`. Document the difference. B4J does not validate the callback name; validate `^[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*)*$` in PageGlyph to avoid XSS.

JSONP wrapping applies only to the final result. Early errors (no connection, busy, password, malformed request) are returned before the wrapping code and are **not** wrapped. `[SRC]`

#### Error responses

All are HTTP 200 unless noted.

| Condition | Body | Content-Type |
|---|---|---|
| No connected instance | `no imagetrans is connected` | plain text (Jetty may label it text/html) |
| All instances busy / unknown target | `all instances are busy` | plain text |
| Wrong password (pre-check, non-default name) | `{"success":false,"message":"incorrect password"}` | `application/json` |
| Translation failed | `{"success":false,"message":"<message>"}` | `application/json` |
| Translation timed out | `{"success":false,"message":"timeout"}` | `application/json` |
| Instance stopped | `{"success":false,"message":"instance stopped"}` | `application/json` |
| No result | `{"success":false,"message":"translation did not complete"}` | `application/json` |
| Malformed data / unhandled exception | Jetty 500 HTML error page | `text/html` |

The B4J handler does not validate `src`; an empty or invalid `src` is passed to the desktop and may produce a 500 or a failed result. PageGlyph should validate and return a JSON error, but this is a deliberate robustness deviation.

### 3.4 `POST /translateRegion`

#### Request parameters

| Parameter | Type | Required | Semantics |
|---|---|---|---|
| `base64` | string | yes (Swagger) | Data URI or raw base64 of the region. B4J strips `data:...;base64,` and decodes to a temp file. |
| `displayName` | string | no | Target instance; empty → `default`. |
| `password` | string | no | Instance password. |
| `sourceLang` | string | no | Source language. |
| `targetLang` | string | no | Target language. |

B4J's `TranslateRegionHandler` does **not** read `type`, `callback`, `saveToFile`, `withoutImage`, `projectSettings`, `apis`, or `template`. The Python implementation accepts `callback`; the B4J one does not. `[SRC]`

#### Success response

```json
{
  "success": true,
  "regionMap": {
    "source": "こんにちは",
    "target": [
      { "engine": "mymemory", "text": "Hello" },
      { "engine": "google", "text": "Hi" }
    ]
  }
}
```

If the desktop returns `translated=true` but no `regionMapString`, B4J still returns `{"success":true}` with no `regionMap`; the scan UI then reads `regionMap["source"]` and throws. PageGlyph should always include a `regionMap` on success. `[SRC]`

#### Error responses

Same plain-text/JSON errors as `/translate`. Missing `base64` is not validated: B4J decodes an empty string, writes an empty temp file, and can produce a **500** with `java.lang.IllegalStateException: WRITER` (observed live). PageGlyph should return a clean JSON error instead. `[SRC]` `[LIVE]`

### 3.5 `POST /image` (internal desktop upload)

This endpoint is called by the ImageTrans desktop client, not by the browser extension. It is an alternative to `set_translated`'s `output` path when the desktop cannot write a file readable by the server.

Request: `multipart/form-data`, max 10 MB.

| Part | Type | Semantics |
|---|---|---|
| `file` | binary | Translated image file. |
| `name` | string | Display name; empty → `default`. Used to find the current request key. |
| `success` | string | `"True"`/`"False"` (Swagger), parsed into a Boolean. |
| `message` | string | Error message if failed. |
| `imgMap` | string | JSON string of the imgMap. |
| `regionMap` | string | JSON string of the regionMap. |

Response: `200`, body `success` (plain text). Errors: `500` with the exception text. If the method is not POST or the content type is not multipart, the handler returns an empty 200. No CORS headers. `[SRC]` `[LIVE]`

The handler stores `{translated:true, path, imgMapString, regionMapString, success, message}` under the current request key for `name`, or under `"default"` if no key exists. `[SRC]`

### 3.6 `GET /list`

Response: `200`, `Content-Type: application/json`, JSON array. No guaranteed order.

```json
[
  {
    "name": "1796671554113",
    "displayName": "default2",
    "running": false
  },
  {
    "name": "1796671571937",
    "displayName": "default3",
    "running": false
  }
]
```

- `name` is the connection timestamp string assigned at WebSocket connect (`DateTime.Now`), not the display name.
- `displayName` is empty until `set_name_and_password` arrives.
- `running` is the client-reported flag from `set_running`, not necessarily the server's busy flag.
- No auth, no CORS.

`[SRC]` `[LIVE]`

### 3.7 `GET /version`

Body: `2.2.0` (5 bytes). No `Content-Type` observed live; Jetty sends only `Content-Length` and `Server`. `[SRC]` `[LIVE]`

The latest GitHub release at research time was `2.1.0`, but the source and live service both return `2.2.0`. PageGlyph should return `2.2.0` by default, configurable.

### 3.8 `GET /stats`

Not in `swagger.json`. Response: `200`, `Content-Type: application/json`, CORS `*` + `Access-Control-Allow-Private-Network: true`.

```json
{
  "date": "12/07/2026",
  "total": 184,
  "ips": {
    "195.158.249.202": 10,
    "183.57.243.178": 1
  }
}
```

- `date` is `DateTime.Date(DateTime.Now)`, observed as `MM/dd/yyyy`.
- `total` is the sum of successful translation counts.
- `ips` maps client IP to count; only successful translations increment.
- B4J's JSON generator escapes `/` as `\/`; ordinary JSON with `/` is fine.
- This leaks IP data; keep it loopback-only or disabled by default in PageGlyph.

`[SRC]` `[LIVE]`

### 3.9 Pages and static files

| Path | Handler | Body |
|---|---|---|
| `/translator` | `TranslatorHandler` | `translator.html` from assets. |
| `/scantranslator` | `ScanTranslatorHandler` | `scantranslator.html` from assets. |
| `/settings` | `SettingsHandler` | `settings.html` from assets. |
| `/index` | `IndexHandler` | `index.html` from assets. |
| `/` | Jetty static + `IndexFilter` | Serves `www`; if no `www/index.html`, redirect to `/index`. |

All page handlers set `Content-Type: text/html`; Jetty adds `charset=utf-8`. `[SRC]` `[LIVE]`

The standalone settings page stores these `localStorage` keys `[SRC]`:

| Key | Default / values |
|---|---|
| `URL` | server base URL; placeholder `https://127.0.0.1:51043`. Empty → relative/local fallback. |
| `displayName` | empty (server treats as `default`). |
| `password` | empty. |
| `region` | JSON `{left:35,right:65,top:25,bottom:45}` (percent). |
| `engine` | `imagetrans`, `paddle`, `tesseract`; default `imagetrans`. |
| `sourceLang` | `ja` default in the settings UI; list includes `ar,en,zh,ja,ko,fr,it,es,ru,pt,id,vi,th,auto`. |
| `targetLang` | `en` default; same list. |
| `tessOCRLang` | `jpn_vert` default. |
| `paddleOCRLang` | `chs` default; `chs,en,ja,ko,cht`. |
| `useTargetImage` | boolean; if true, `withoutImage=false`; default false. |
| `renderTranslation` | boolean; default true. |
| `tts` | voice name. |
| `template` | `general` default; `general,manga,cg,comics,chinese-manhua,webtoon`. |
| `chatGPTURL` | empty. |
| `chatGPTAPIKEY` | empty. |
| `chatGPTModel` | empty. |

The standalone page builds `apis` as:

```json
{
  "chatGPT": {
    "host": "https://api.deepseek.com/v1",
    "key": "sk-...",
    "model": "deepseek-v4-flash"
  }
}
```

and appends it as `&apis=<urlencoded JSON>`. `[SRC]`

PageGlyph need not reproduce the UI, but serving at least `/`, `/index`, `/translator`, `/scantranslator`, `/settings` avoids 404s for users and scripts that probe them.

### 3.10 Optional public-service behavior

These are only active when the corresponding files exist in the app directory. They are **not** needed for local PageGlyph and should be disabled by default.

- `public` file: enables rate limiting for instances without a password. `freeTimes = 10`; a `tokens` password raises it to 100. The check is `GetRequestCount(clientIP) > freeTimes`, so the first 11 (or 101) successful requests pass.
- Over limit for `/translate`: returns `success:true`, a base64 PNG `warning.png`, and one box:
  ```json
  {
    "success": true,
    "img": "iVBORw0KGgo...",
    "imgMap": {
      "boxes": [
        {
          "text": "Daily limit exceeded (10 images/IP). Purchase ImageTrans to host your own server.",
          "target": "",
          "geometry": { "X": 21, "Y": 54, "width": 218, "height": 133 }
        }
      ]
    }
  }
  ```
- Over limit for `/translateRegion`: returns `success:true` with:
  ```json
  {
    "success": true,
    "regionMap": {
      "source": "Daily limit exceeded (10 images/IP). Purchase ImageTrans to host your own server.",
      "target": []
    }
  }
  ```
- `tokens` file: lines are accepted passwords; matching password grants 100 free requests and bypasses the instance password (`password = ""`).
- `shutdownoff` file: makes `close_server` a no-op.
- `ws_secret` file: see §5.5.

`[SRC]` Do not copy `warning.png`; it is a copyrighted asset. If PageGlyph needs a limit message, generate its own.

### 3.11 Status-code and timeout table

| Situation | B4J | Python | PageGlyph recommendation |
|---|---|---|---|
| No connection | 200 text | 200 JSON? (Python always dispatches; `/list` synthetic) | 200 text, same body |
| Busy / unknown target | 200 text | 200 JSON | 200 text, same body |
| Wrong password | 200 JSON | 200 JSON | 200 JSON |
| Timeout | 200 JSON `message:"timeout"` | 200 JSON | 200 JSON |
| Missing `src` | 200 (passes through) | 400 JSON | 200 JSON error (robustness deviation) or 400 |
| Missing/invalid base64 region | 500 HTML | 400 JSON | 200/400 JSON error |
| Body too large | 413/500 depending on Jetty | unlimited | 413 JSON |
| Unknown path | 404 HTML | 404 | 404 JSON |
| OPTIONS | 200 CORS | 200 CORS | 200/204 CORS |

Timeouts:

- B4J waits 240 s **per dispatch attempt**. Re-dispatch resets `waited`, so total wall time can exceed 240 s. `[SRC]`
- Region re-dispatch uses a 30 s "stuck" threshold; whole-image uses 60 s. `[SRC]`
- The extension's fetch has no explicit timeout; browser defaults apply. Keep the server below the browser's limit or return `timeout` at 240 s.
- The ChatGPT plugin uses 20 minutes for LLM calls. `[SRC]`

### 3.12 Python and Android divergences

**Python `image-translation-server`** `[SRC]`:

- Default port `5000`, not `51042`.
- `/translate` and `/translateRegion` are compatible in shape, plus:
  - 400 for missing `src`/`base64` and invalid base64.
  - `img` is base64 **WebP** (quality 85), not JPEG. The extension still prepends `data:image/jpeg;base64,`; this is a latent bug.
  - `type=html` returns `<img src="data:image/webp;base64,...">`.
  - `type=html` + `callback` returns `callback({"html":"<img ...>"})`, unlike B4J.
  - `callback` is supported for `/translateRegion`.
  - `targetGeometry` is always present, copied from `geometry` if the ITP file lacks it.
  - `/list` returns a synthetic single instance:
    ```json
    [{"running":false,"displayName":"default","name":"imagetrans_server"}]
    ```
  - Async endpoints: `/api/templates`, `/api/translate`, `/api/translate/<id>/status`, `/api/translate/<id>/result`, `/api/tasks`, `/api/upload-imagetrans`, `/api/docs`. These are **not** the extension API.
  - Template mapping: `general→comics`, `manga→manga-ja2zh`, `cg→comics`, `webtoon→comics`, `chinese-manhua→comics`, `document→comics`; otherwise use the requested template if it exists.
  - 240 s synchronous wait; unlimited body size.
  - `headless` adds `-Dglass.platform=headless`; bundled JavaFX 23 does not support that flag, per the ImageTrans-skills guide.
- `/translateRegion` uses the first box of the first image and returns `engine:"imagetrans"`.

**ImageTrans Android** `[SRC]`:

- Local HTTP server on `51042`, endpoint `POST /translate` and `GET /`.
- Accepts the same form: `src`, `sourceLang`, `targetLang`, `withoutImage`; ignores `displayName`, `password`, `headless`, `saveToFile`.
- Returns boxes with `source` (not `text`), `target`, `geometry` (uppercase `X`/`Y`), and `img` JPEG base64.
- CORS: `Access-Control-Allow-Origin: *`, methods `GET, POST, OPTIONS`, headers `Content-Type`; no PNA header.
- 64 MB request limit, 150 s socket timeout, 120 s render timeout.
- Only `/translate` and `/` are implemented; no `/list`, `/version`, `/image`, `/translateRegion`.
- This confirms the extension's core need is just `/translate` with `imgMap`.

**Old `ImageTrans_Server`** `[SRC]`:

- Different API: multipart `image`, `config`, `detectonly`, `useprevious`, `returntype` (`json`, `html`, `img`, `base64`); 5 images/day; uses `/temp/<hash>/...`.
- Not compatible with the current extension; do not target it.

---

## 4. Data model: `imgMap` and `regionMap`

### 4.1 `imgMap.boxes[]`

Canonical B4J/Swagger shape:

```json
{
  "text": "こんにちは",
  "target": "Hello",
  "geometry": { "X": 100, "Y": 200, "width": 300, "height": 50 },
  "targetGeometry": { "X": 100, "Y": 200, "width": 300, "height": 50 }
}
```

| Field | Type | Required by | Semantics |
|---|---|---|---|
| `text` | string | Desktop, Swagger, extension fallback | Source text detected in the image. |
| `source` | string | Android output, extension first choice | Alias for source text. The extension reads `box.source || box.text || box.target`. If both are present and differ, `source` wins. |
| `target` | string | Extension, translator | Translated text. May be empty; extension skips boxes with empty target when rendering. |
| `geometry` | object | Extension, translator, Android | Source text rectangle in original image pixel coordinates. |
| `targetGeometry` | object | Translator overlay, Python | Rectangle where translated text is drawn after typesetting. If absent, `translator.html` falls back to `geometry`; the extension ignores it and always uses `geometry`; Python copies `geometry`. |

Geometry object:

```json
{ "X": 100, "Y": 200, "width": 300, "height": 50 }
```

- Coordinates are pixels in the **natural source image**, origin top-left.
- `X`/`Y` are capitalized in the canonical schema. Some consumers accept lowercase `x`/`y`; the extension also accepts `Width`/`Height`. Keep uppercase to be safe.
- Values may be integers or floats in practice. The Swagger schema says integer, the Android renderer and extension handle doubles. Use numbers, not strings.
- `width`/`height` must be positive for rendering; zero-size boxes are skipped.
- `targetGeometry` must be an object if the key is present. `translator.html` checks `"targetGeometry" in box`; a JSON `null` would set `geometry = null` and crash. Omit the key or provide an object; do not send `null`.
- Additional fields (`style`, `class`, `vertical`, `direction`, `sourceLang`, etc.) are tolerated but not required by the extension. Do not rely on them for compatibility.

**What each client actually uses:**

| Client | Source field | Target field | Geometry | `targetGeometry` |
|---|---|---|---|---|
| Chrome/Firefox extension | `source` or `text` (for TTS/dialog/direction) | `target` | `geometry` only; also accepts lowercase x/y, Width/Height | Ignored |
| `translator.html` overlay | `text` (`data-src`) | `target` | `geometry` if no targetGeometry | Uses if key exists |
| Python server output | `text` | `target` | `geometry` | Emitted, fallback to geometry |
| Android server output | `source` | `target` | `geometry` | Not emitted |
| Android client parse | `source`, fallback `text` | `target` | `geometry` | Ignored |

**Recommendation for PageGlyph:** emit `text` and `source` with identical values, `target`, `geometry` with uppercase keys, and `targetGeometry` equal to `geometry` (or a computed rendered box) rather than omitting it. This satisfies every consumer and avoids the `targetGeometry: null` trap.

### 4.2 `regionMap`

Canonical shape:

```json
{
  "source": "こんにちは",
  "target": [
    { "engine": "mymemory", "text": "Hello" },
    { "engine": "google", "text": "Hi" }
  ]
}
```

| Field | Type | Semantics |
|---|---|---|
| `source` | string | OCR text of the uploaded region. |
| `target` | array | Translation results. Order is preserved and displayed. |
| `target[].engine` | string | Engine identifier, e.g. `mymemory`, `google`, `imagetrans`. Arbitrary strings are displayed. |
| `target[].text` | string | Translation. May be empty. |

- `target` may be an empty array.
- Additional keys in each target object are ignored by the scan UI.
- The region is the entire uploaded snippet; there is no per-box geometry in `regionMap`.
- The scan UI displays:
  ```
  <source>

  <engine>:
  <text>

  <engine>:
  <text>
  ```
  `[SRC]`
- Python returns at most one entry with `engine:"imagetrans"`.

### 4.3 ITP relationship (context, not an HTTP contract)

ImageTrans project files (`.itp`) contain `settings` and `images`; each image has `boxes`. The HTTP API flattens boxes into `imgMap.boxes`. The Python server reads `project/1.itp`, and for each box copies `text`, `target`, `geometry`, and optionally `targetGeometry`. `[SRC]`

`targetGeometry` is the typeset target rectangle; `geometry` is the source rectangle. If you only detect/translate without typesetting, use the same rectangle for both or omit `targetGeometry`.

### 4.4 Recommended PageGlyph output

```json
{
  "success": true,
  "img": "<raw JPEG base64, no data: prefix>",
  "imgMap": {
    "boxes": [
      {
        "text": "こんにちは",
        "source": "こんにちは",
        "target": "Hello",
        "geometry": { "X": 100, "Y": 200, "width": 300, "height": 50 },
        "targetGeometry": { "X": 100, "Y": 200, "width": 300, "height": 50 }
      }
    ]
  }
}
```

Return `img` only when the client did not request `withoutImage=true` and you actually rendered an image. Return `imgMap` on every success. Return `regionMap` on every successful `/translateRegion`.

---

## 5. WebSocket protocol (ImageTrans desktop ↔ server)

### 5.1 URL, handshake, framing

- URL: `ws://<host>:51042/imagetrans` or `wss://<host>:51043/imagetrans`.
- Standard RFC 6455 handshake; no subprotocol required. `[SRC]` `[INF]`
- Origin may be absent or arbitrary; do not reject based on Origin for desktop compatibility.
- Text frames only; JSON UTF-8. No binary frames are used by this protocol.
- Each frame is one JSON object.
- Accept large frames: `imgMap` can be hundreds of KB or more for dense pages; `src` can be a multi-MB data URI if `saveToFile` is false. Set max text frame/message at least 10 MB, ideally 64 MB.
- Respond to standard WebSocket ping frames with pong. B4J/Jetty handles this automatically; PageGlyph must too.
- The B4J client uses a WebSocket handler class; server `RunFunction` calls are delivered to the client as a function name plus a `List` of arguments. `[DOC]` PageGlyph only needs to emit the wire format.

### 5.2 B4J wire format

**Server → client** (`RunFunction`):

```json
{"etype":"runFunction","prop":"<functionName>","value":["<arg1>","<arg2>"]}
```

- `etype`, not `type`.
- `value` is a JSON array of arguments; `null` if no args.
- The B4J client maps this to a sub named `<prefix>_<functionName>` with a `List` parameter. The exact prefix is client-side; PageGlyph does not need to know it.

**Client → server** (`SendEventToServer`):

```json
{"type":"event","event":"<event_name>","params":{"key":"value"}}
```

- `type`, not `etype`.
- `event` must contain an underscore for B4J server dispatch; all ImageTrans events do.
- `params` is a JSON object converted to a B4J `Map`.
- The client may also send `{"type":"data","data":...}` in response to `runFunctionWithResult`; ImageTrans's server does not use `WithResult`, so PageGlyph can ignore `type:"data"` or log it.

### 5.3 Connection lifecycle

```
Desktop                                      PageGlyph
   |---- WS upgrade /imagetrans ------------->|
   |<--- 101 Switching Protocols -------------|
   |---- event set_name_and_password -------->|  register displayName/password
   |---- event set_running {running:true} --->|
   |---- event keep_alive ------------------->|
   |<--- runFunction heartbeatReceived -------|
   |                                          |
   |<--- runFunction Translate [args] --------|  HTTP request arrived
   |---- event set_running {running:true} --->|
   |---- event set_translated {params} ------>|  result
   |---- event set_running {running:false} --->|
   |                                          |
   |---- event close_server ----------------->|  optional shutdown
```

Initial state on connect: `name = DateTime.Now` (timestamp string), `displayName = ""`, `password = ""`, `running = false`. `[SRC]`

### 5.4 Message catalog

| Direction | `etype`/`type` | Name | Payload | Semantics |
|---|---|---|---|---|
| C→S | `event` | `set_name_and_password` | `{"name":"default","password":"pw","secret":"..."}` | Set identity. Closes any old connection with the same displayName. If `name` starts with `default` and a `ws_secret` file exists, `secret` must match or the server closes the connection. |
| C→S | `event` | `set_running` | `{"running":true}` | Update client-reported running flag. `false` also marks the instance idle server-side. |
| C→S | `event` | `keep_alive` | `{}` | Server replies with `heartbeatReceived`. |
| C→S | `event` | `set_translated` | `{"success":true,"output":"/path/out.jpg","imgMap":{...},"regionMap":{...}}` | Deliver result. `success` should be a JSON boolean. `output` is a server-readable path. `imgMap`/`regionMap` are JSON objects, not strings. |
| C→S | `event` | `close_server` | `{}` | Shut down the server unless a `shutdownoff` file exists. No auth. |
| S→C | `runFunction` | `Translate` | `["<src>","<sourceLang>","<targetLang>","<withoutImage>","<workflow>","<projectSettings>","<apis>","<template>"]` | Eight string arguments, in this exact order. Missing values are `""`. |
| S→C | `runFunction` | `TranslateRegion` | `["<filename>","<sourceLang>","<targetLang>"]` | Three string arguments. |
| S→C | `runFunction` | `heartbeatReceived` | `null` | Reply to `keep_alive`. |
| C→S | `data` | — | `{"data":...}` | Only for `runFunctionWithResult`; ignore. |

**Exact `Translate` example:**

```json
{
  "etype": "runFunction",
  "prop": "Translate",
  "value": [
    "/absolute/path/to/www/tmp/1796671554113",
    "ja",
    "en",
    "true",
    "",
    "",
    "{\"chatGPT\":{\"host\":\"https://api.deepseek.com/v1\",\"key\":\"sk-...\",\"model\":\"deepseek-v4-flash\"}}",
    "manga"
  ]
}
```

All eight values are strings. `withoutImage` is `"true"` or `"false"` or `""`. `apis` is a JSON string, not an object, because it is an argument. `template` is a name.

**Exact `TranslateRegion` example:**

```json
{
  "etype": "runFunction",
  "prop": "TranslateRegion",
  "value": [
    "/absolute/path/to/www/tmp/1796671554114",
    "ja",
    "en"
  ]
}
```

**Exact `set_translated` example:**

```json
{
  "type": "event",
  "event": "set_translated",
  "params": {
    "success": true,
    "output": "/absolute/path/to/out/0.jpg",
    "imgMap": {
      "boxes": [
        {
          "text": "こんにちは",
          "target": "Hello",
          "geometry": { "X": 100, "Y": 200, "width": 300, "height": 50 },
          "targetGeometry": { "X": 100, "Y": 200, "width": 300, "height": 50 }
        }
      ]
    }
  }
}
```

**Exact `set_name_and_password` example:**

```json
{
  "type": "event",
  "event": "set_name_and_password",
  "params": {
    "name": "default",
    "password": "my-password",
    "secret": "server-wide-ws-secret"
  }
}
```

**Exact `keep_alive` / heartbeat:**

```json
{"type":"event","event":"keep_alive","params":{}}
```

```json
{"etype":"runFunction","prop":"heartbeatReceived","value":null}
```

`[SRC]` `[INF]` for the exact `value:null` serialization; if a client requires an empty array, `value:[]` is a safe alternative, but B4J sends `Null`.

### 5.5 Identity and authentication

- **WebSocket auth:** only `ws_secret` for names starting with `default`. If `File.DirApp/ws_secret` exists and is non-empty, a `default*` connection must send the matching `secret` in `set_name_and_password`; otherwise the server closes the socket. `[SRC]`
- **Per-instance password:** set via `set_name_and_password`'s `password`. Used for HTTP requests targeting that displayName.
- **HTTP password pre-check:** only for non-`default*` displayNames with a non-empty provided password. For `default*` names, the pre-check is skipped; the dispatcher still compares the password and returns empty on mismatch, which surfaces as `all instances are busy`. `[SRC]`
- **Duplicate displayName:** a new `set_name_and_password` with an existing displayName closes the old connection and removes it from the pool. `[SRC]`
- **Unmatched displayName:** if the name is not found and is not empty/`default`, no fallback occurs; the request returns `all instances are busy` even if other instances are idle. `[SRC]`
- **Fallback:** if the requested instance exists but is busy and the provided password is empty, the dispatcher tries any idle instance. In `public` mode, only `default*` instances are eligible. If the requested name is empty or `default` and the password is empty, the same fallback applies. `[SRC]`
- **No auth on `/list`, `/stats`, `/image`, `/version`, pages.** `/image` trusts `name` and the current request key; `close_server` trusts any connected client. This is safe only on a trusted local network. PageGlyph should bind loopback by default and add optional auth for non-loopback.

### 5.6 Dispatch algorithm (reference semantics)

The current B4J source uses a per-instance busy flag (`ConcurrentHashMap.putIfAbsent`), a failure cooldown (60 s), and re-dispatch. PageGlyph can implement a simpler queue, but the observable behavior below is what the extension expects.

**On `POST /translate` or `/translateRegion`:**

1. If no connections: immediate `no imagetrans is connected`.
2. Resolve `displayName` (default `"default"`).
3. If `displayName` does not start with `default` and `password` is non-empty and wrong: JSON `incorrect password`.
4. Select an instance:
   - Exact name found:
     - Check password; mismatch → fail.
     - If not in cooldown and not busy → dispatch to it.
     - If busy and `password == ""` → try any idle instance (public: `default*` only).
     - If busy and password non-empty → fail (`all instances are busy`).
   - Exact name not found:
     - If name is `""` or `"default"` and `password == ""` → try any idle instance (public: `default*` only).
     - Otherwise fail (`all instances are busy`).
5. If no instance selected: `all instances are busy` (even if the real reason is a bad name/password).
6. Create a unique request key, store the pending request, mark the instance busy, set the current request key for the displayName, and send the WebSocket `runFunction`.
7. Wait up to 240 s, checking every 1 s:
   - If result available → return it.
   - If result has `success:false` → return failure.
   - If no `running` response for 3 s and the instance is busy → record failure/cooldown, try re-dispatch.
   - If `running` but still busy after 60 s (translate) or 30 s (region) → record failure/cooldown, try re-dispatch.
   - If not running and not busy for 10 consecutive seconds → re-dispatch; if none, `instance stopped`.
   - If waited > 240 s → `timeout`.
8. On completion: mark idle, remove the request key, clear re-dispatch state, remove the pending result.

`[SRC]` The 3 s/60 s/30 s/10 s/240 s numbers are exact in the current source. Re-dispatch resets the wait counter, so total time can exceed 240 s.

### 5.7 Result routing and the two upload paths

The desktop can return an image in two ways:

1. **`set_translated` with `output`**: a server-readable file path. The server reads the file, base64-encodes it, deletes it, and returns `img`.
2. **`POST /image` multipart**: the desktop uploads the file bytes (plus `imgMap`/`regionMap` JSON strings). The server stores the temp path and later reads/deletes it.

B4J supports both. `/image` stores `success` and `message`; `set_translated` does not store `message` (it only stores `success`, `translated`, `output`, `imgMapString`, `regionMapString`). `[SRC]`

Result routing uses `GetCurrentRequestKey(displayName)`:

- Set when a request is dispatched.
- `set_translated` looks up the key for its `displayName`; if not found, stores under `"default"`.
- `/image` uses the `name` part to look up the key; empty → `"default"`.
- On completion, the request key is removed.

For PageGlyph, route results by **connection object + pending request ID** internally, but still maintain a displayName → current request mapping so `/image` and `set_translated` work without changes.

### 5.8 Timeouts, heartbeat, and re-dispatch

- Client sends `keep_alive` periodically (about 30 s); server replies `heartbeatReceived`. Implement this; do not close a client that sends keep_alive.
- B4J does not track a last-seen timestamp; Jetty's WebSocket idle timeout may apply. PageGlyph should implement a sane idle timeout (e.g. 90 s without keep_alive or pong) but keep it longer than 30 s.
- Re-dispatch thresholds: 3 s unresponsive, 60 s stuck (whole image), 30 s stuck (region), 10 s idle. Cooldown 60 s after a failure. `[SRC]`
- The old blog post describes the same mechanisms: idle preference, busy flag, failure cooldown, timeout re-dispatch, process isolation, restart timer. `[DOC]`

### 5.9 Security notes

- `output` is an arbitrary path from the client; B4J reads it and deletes it. PageGlyph must restrict it to a configured temp/output directory, or use `/image` only. Otherwise a malicious WS client can read arbitrary server files.
- `close_server` has no auth. Restrict to loopback or require `ws_secret`/an admin token; keep the `shutdownoff` behavior as an option.
- `ws_secret` protects only `default*` names. A client can claim a non-default displayName and receive requests. On a shared network, require a secret for all names or use a firewall.
- `/image` has no auth and can fill the temp directory. Limit size and clean up.
- `/stats` leaks client IPs. Keep it loopback-only or disable.
- Do not copy the upstream `certificate.jks`, `rootCA.crt`, or `ImageTrans.pem`. They contain private keys.

---

## 6. Browser extension behavior and settings

### 6.1 Defaults (Chrome 5.92 / Firefox)

| Setting | Default | Notes |
|---|---|---|
| `serverURL` | `https://local.basiccat.org:51043` | `getImage.js`, `options.js`, `popup.js`. Not `127.0.0.1:51042`. |
| `displayName` | `""` | Sent as `default` if empty. |
| `password` | `""` | Sent as empty string. |
| `sourceLang` | `"auto"` | Omitted from the request if `auto`. |
| `targetLang` | `"auto"` | Omitted if `auto`. |
| `translationMode` | `"imagetrans"` | Alternative `"local"` (PaddleOCR + MyMemory). |
| `renderTextInFrontend` | `false` | If true, sends `withoutImage=true` and renders boxes client-side. |
| `useOpenAI` | `false` | If true, forces `renderTextInFrontend=true` and uses the extension's own OpenAI client, not the ImageTrans server. |
| `openaiURL` | `https://api.deepseek.com/v1` | Extension-local OpenAI mode. |
| `openaiModel` | `deepseek-v4-flash` | Extension-local. |
| `openaiPrompt` | see `options.js` | Extension-local; not the desktop plugin prompt. |
| `openaiExtraParams` | `{"thinking":{"type":"disabled"}}` | Extension-local. |
| `useCanvas` | `true` | Affects whether a data URL is sent. |
| `sendRequestsViaBackground` | `false` | If true, fetch runs in the service worker; PNA/CORS still apply. |
| `useTranslationCache` | `false` | IndexedDB cache. |
| `saveTranslationResult` | `false` | IndexedDB persistence. |
| `template` | not sent by the whole-image path | The standalone `translator.html` sends it if `localStorage.template` is set. |

`[SRC]`

### 6.2 Exact request construction (whole-image path)

From `getImage.js`:

1. Pick the image. If it is a blob or `useCanvas` or `renderTextInFrontend`, obtain a data URL.
2. Compress to max width 1500, WebP quality 0.8 if supported, else JPEG quality 0.8. `[SRC]`
3. Build:
   ```js
   data = { src: dataURL, saveToFile: "true" };
   if (sourceLang !== "auto") data.sourceLang = sourceLang;
   if (targetLang !== "auto") data.targetLang = targetLang;
   data.displayName = displayName || "default";
   data.password = password;
   data.headless = "true";
   if (renderTextInFrontend) data.withoutImage = "true";
   ```
4. POST to `serverURL + "/translate"` with `Content-Type: application/x-www-form-urlencoded; charset=UTF-8`, body built with `URLSearchParams`, `cache:'no-store'`.
5. If `sendRequestsViaBackground`, the service worker performs the fetch; otherwise the content script fetches and falls back to the background on CSP/CORS errors.

The extension's whole-image path does **not** send `apis`, `template`, `projectSettings`, or `workflow`. Its optional OpenAI-compatible mode is implemented locally in the extension (`useOpenAI`, `openaiURL`, `openaiKey`, `openaiModel`, `openaiPrompt`, `openaiExtraParams`) and does not use the ImageTrans server's `apis` parameter. `[SRC]`

The standalone `translator.html` is different: it sends `template` if `localStorage.template` is set, sends `apis` if the ChatGPT URL/key/model fields are all filled, and sets `withoutImage=false` if `useTargetImage` is true; otherwise `withoutImage=true`. `[SRC]`

### 6.3 Response consumption

- If `renderTextInFrontend` is true and `respData.imgMap.boxes` exists: render the translation client-side onto the original image. It ignores `img`.
- Else: `dataURL = "data:image/jpeg;base64," + respData.img`; then `replaceImgSrc`; store boxes for click-to-inspect.
- It requires `imgMap.boxes`; if missing, it alerts "bad result".
- It never reads `targetGeometry`; it uses `geometry` for placement.
- It reads `box.source || box.text || box.target` for source text and TTS; `box.target` for translation.
- It tolerates lowercase `x`/`y` and `Width`/`Height`, but canonical uppercase is safest.
- If the response is not JSON (e.g. `all instances are busy`), `respData["imgMap"]` is undefined and it alerts "bad result"; if JSON.parse throws, it alerts the raw text. `[SRC]`

### 6.4 Caching behavior

The extension has an IndexedDB cache in the background service worker `[SRC]`:

- DB: `ImageTransResults`; store: `translations`; version 2.
- Key: SHA-256 of the base64 payload of the original data URL.
- Record:
  ```json
  {
    "originalImage": "data:image/...",
    "translatedImage": "data:image/...",
    "imgMap": { "boxes": [] },
    "timestamp": 1796671554113,
    "sourceLang": "ja",
    "targetLang": "en",
    "pageUrl": "https://...",
    "pageTitle": "...",
    "pageUrlNorm": "...",
    "pageTitleNorm": "..."
  }
  ```
- Before sending, if `useTranslationCache` is true, it checks the cache and applies the cached image/boxes without contacting the server.
- `saveTranslationResult` controls whether new results are stored.
- The server does not need to implement caching. It should not rely on HTTP caching; the extension uses `no-store`.

### 6.5 Error handling and fallback

- If fetch fails and `serverURL === "https://local.basiccat.org:51043"`, the extension prompts to use the public server `https://service.basiccat.org:51043`; if accepted, it retries there. If declined and languages are `auto`, it falls back to MyMemory (with OCR local or server OCR depending on mode). `[SRC]`
- If the public service is used, the extension requires explicit source/target languages (not `auto`) and alerts/opens settings otherwise. `[SRC]`
- If the response is HTML (e.g. a proxy error page), JSON.parse fails and the raw text is alerted.
- If the server returns 4xx/5xx, the fetch is treated as a network failure and the fallback path is taken.

### 6.6 Firefox, Android, and online translator

- **Firefox:** same endpoints, defaults, and request body. Confirmed by grep of `ImageTrans_firefox_extension` (default `https://local.basiccat.org:51043`, `/translate`, `/list`). `[SRC]`
- **ImageTrans Android:** can act as a server for the extension on `http://127.0.0.1:51042` (same phone) or LAN IP. It implements only `/translate` and `/`. The extension's `withoutImage=true` path returns `source` + `target` + `geometry` boxes; with `withoutImage=false` it returns a JPEG `img`. `[SRC]`
- **Online translator:** `https://www.basiccat.org/online-image-translator/` and the standalone pages use `https://service.basiccat.org:51043/translate` and `/translateRegion`; the public service requires explicit source/target for `/translate`. `[SRC]` `[LIVE]`

### 6.7 What PageGlyph must not break

- Do not require a JSON body; the extension sends form-urlencoded.
- Do not require `Content-Type: application/json`.
- Do not return a 4xx for busy/timeout; the extension's fallback/alert behavior changes.
- Do not omit `imgMap` on success.
- Do not return only WebP if you can return JPEG; the extension hardcodes the JPEG MIME prefix.
- Do not require `targetGeometry`; the extension ignores it, but `translator.html` uses it.
- Do not reject `headless`, `saveToFile`, `withoutImage`, `apis`, `template`, or empty `sourceLang`/`targetLang`.
- Do not require authentication for loopback by default; the extension sends no API key, only optional displayName/password.
- Do not block the request on a missing `displayName`; empty means `default`.

---

## 7. ImageTrans desktop ChatGPT plugin / OpenAI-compatible contract

This section covers the desktop's built-in `chatGPTMT` plugin. It matters if PageGlyph wants to be the `host` for that plugin (i.e., expose an OpenAI-compatible `/chat/completions` endpoint) or if it needs to pass `apis` through correctly.

### 7.1 Configuration keys and defaults

The plugin's `getParams` returns these exact keys `[SRC]`:

| Key | Default | Semantics |
|---|---|---|
| `key` | none (required) | API key; sent as `Authorization: Bearer <key>`. |
| `prompt` | built-in | Single-sentence translation prompt. |
| `batch_prompt` | built-in | Multi-sentence translation prompt. |
| `prompt_with_term` | built-in | Single-sentence with glossary. |
| `vision_batch_prompt` | built-in | Batch with image. |
| `batch_prompt_with_term` | built-in | Batch with glossary. |
| `vision_batch_prompt_with_term` | built-in | Batch with image + glossary. |
| `spell_checking_prompt` | built-in | OCR spellcheck. |
| `transliteration_prompt` | built-in | Ruby/pinyin transliteration. |
| `host` | `https://api.openai.com/v1` | Base URL. The plugin appends `/chat/completions`. |
| `model` | `gpt-4o` | Model name. |
| `force_no_think (yes or no)` | `no` | If `yes`, appends `/no_think` to the prompt and sets `enable_thinking:false`. |
| `extra_fields` | empty | JSON object merged into the request body. |

The plugin reads them from `preferencesMap.mt.chatGPT` for machine translation (and `preferencesMap.ocr.chatGPT` for OCR). `[SRC]`

**Host pitfall:** the Swagger example shows `host: "https://api.openai.com/v1/chat/completions"` (with the endpoint), but the plugin appends `/chat/completions`. Passing a full endpoint produces a doubled path. The correct value is the base URL (`https://api.openai.com/v1`, `https://api.deepseek.com/v1`, etc.). PageGlyph should normalize both forms: if the host ends with `/chat/completions`, use as-is; otherwise append.

### 7.2 Official prompt keys and placeholders

| Prompt key | Used for | Placeholders |
|---|---|---|
| `prompt` | Single translation | `{langcode}`, `{source}`, `{term}` (if terms) |
| `batch_prompt` | Batch translation | `{langcode}`, `{source}`, `{term}` |
| `vision_batch_prompt` | Batch translation with image | `{langcode}`, `{source}` |
| `prompt_with_term` | Single translation with glossary | `{langcode}`, `{source}`, `{term}` |
| `batch_prompt_with_term` | Batch with glossary | `{langcode}`, `{source}`, `{term}` |
| `vision_batch_prompt_with_term` | Vision batch with glossary | `{langcode}`, `{source}`, `{term}` |
| `spell_checking_prompt` | OCR correction | `{source}` |
| `transliteration_prompt` | Ruby/pinyin | `{source}` |

- `{langcode}` is replaced with a human-readable language name when the target code is recognized (`zh`, `zh-CN`, `zh-TW`, `en`, `ja`, `ko`, `ar`, `de`, `fr`, `it`, `es`, `pt`, `ru`, etc.); otherwise the default prompts use "the language whose ISO639-1 code is `<code>`". `[SRC]`
- `{source}` is the text or the numbered batch lines.
- `{term}` is a JSON object of glossary entries, only substituted when terms exist.
- Default behavior (paraphrased; do not copy the exact prompt text from the GPL/no-license source): translate the numbered lines, output one numbered line per item, preserve literal `\n` markers, do not add explanations, do not merge/split/reorder. The single-sentence prompt asks for only the translation. The spellcheck prompt asks for corrected text only. The transliteration prompt asks for HTML ruby with hiragana for Japanese and pinyin for Chinese. `[SRC]` `[DOC]`

The public blog gives the historical simple default: `Translate the following into {langcode}: {source}`. The current plugin uses longer prompts, but the placeholder contract is the same. `[DOC]`

### 7.3 Request construction

**Single / batch (text):**

```json
{
  "model": "gpt-4o",
  "messages": [
    {
      "role": "user",
      "content": "Translate the numbered lines ...\n\n1. こんにちは\n2. さようなら\n"
    }
  ]
}
```

- `Content-Type: application/json`
- `Authorization: Bearer <key>`
- Timeout 1,200,000 ms.
- `extra_fields` is merged into the top-level object after `model`/`messages`; it can override them.
- `force_no_think=yes` appends `/no_think` to the prompt and adds `enable_thinking:false`; `host` containing `siliconflow` also adds `enable_thinking:false`. `[SRC]`

**Vision batch:**

```json
{
  "model": "gpt-4o",
  "messages": [
    {
      "role": "user",
      "content": [
        {
          "type": "text",
          "text": "Translate the numbered text areas ...\n\n1. こんにちは\n"
        },
        {
          "type": "image_url",
          "image_url": {
            "url": "data:image/jpeg;base64,/9j/4AAQ..."
          }
        }
      ]
    }
  ]
}
```

The image is JPEG, quality 100, base64 data URI. `[SRC]`

Batch source format: one numbered line per item, `1. text`, `2. text`, with internal newlines encoded as the literal two characters `\n`. This keeps one item on one line and lets the parser match by number. `[SRC]`

### 7.4 Response expectations and parsing

The plugin expects an OpenAI-compatible response:

```json
{
  "choices": [
    {
      "message": {
        "content": "1. Hello\n2. Goodbye"
      }
    }
  ]
}
```

- It reads `choices[0].message.content`; it does not require `id`, `object`, `created`, `model`, `usage`, or `finish_reason`.
- It strips `<think>...</think>` tags (regex, non-greedy) before use.
- Single translation: uses the content as-is, trimmed.
- Batch: tries, in order:
  1. A JSON object keyed by `"1"`..`"N"`; values may be strings or objects with `target`/`text`. A single wrapper field (e.g. `{"translations":{"1":"..."}}`) is unwrapped.
  2. One numbered line per item (`1. translation`), allowing continuation lines; a repeated number is treated as text. It requires every id 1..N exactly, otherwise falls through.
  3. Plain lines matched by position.
- Missing items are filled with empty strings. A partial keyed answer is accepted (missing ids become empty). `[SRC]`
- `\n` in the answer is converted to a real line break. `[SRC]`
- If the HTTP request fails, the plugin returns empty translations; it does not surface the error text. `[SRC]`
- Streaming is not used. Do not set `stream:true`; the plugin expects a normal JSON response.

### 7.5 If PageGlyph hosts the plugin's OpenAI endpoint

To be a drop-in `host` for the plugin, PageGlyph should expose:

```
POST /v1/chat/completions
Content-Type: application/json
Authorization: Bearer <optional token>
```

and accept the request shapes above. Minimum behavior:

- Parse `model`, `messages`, `extra_fields`; ignore unknown fields.
- If `messages[0].content` is a string, treat it as a text/batch prompt. If it is an array, find the `type:"text"` part and the `type:"image_url"` part.
- Return `200 application/json` with `choices[0].message.content`. Do not stream.
- Return `content` as a string. For batch prompts, the safest format is a JSON object keyed by `"1"`..`"N"` or numbered lines; the plugin accepts both. Do not wrap in Markdown code fences.
- Preserve newlines; the plugin converts literal `\n` to real breaks and also splits on real newlines.
- Accept an empty `Authorization` header or any token if PageGlyph is local; optionally enforce a configured token.
- Handle `extra_fields` gracefully; ignore `thinking`, `reasoning_effort`, `temperature`, `max_tokens`, etc., or forward them to your backend.
- Handle `force_no_think` artifacts (`/no_think` suffix, `enable_thinking:false`) by ignoring them.
- Timeout: the plugin allows 20 minutes; PageGlyph can be faster.

`[SRC]` `[INF]`

### 7.6 HTTP `apis` mapping and pitfalls

The standalone settings/`translator.html` `apis` value is a flat object:

```json
{
  "chatGPT": {
    "host": "https://api.deepseek.com/v1",
    "key": "sk-...",
    "model": "deepseek-v4-flash"
  }
}
```

The desktop plugin reads `preferencesMap.mt.chatGPT`. The server-side B4J code simply passes the `apis` string to the desktop; the desktop is responsible for merging it into preferences. The Python server merges `apis` directly into the settings JSON, which is a different interpretation. `[SRC]`

The ImageTrans-skills guide shows a project `settings.json`:

```json
{
  "sourceLang": "ja",
  "targetLang": "en",
  "api": "{\"chatGPT\":{\"batch_prompt\":\"prompt\"}}"
}
```

and `preferences.conf`:

```json
{
  "api": {
    "chatGPT": {
      "key": "api key",
      "batch_prompt": "prompt text"
    }
  }
}
```

`[DOC]` This suggests the desktop may accept both a flat `api.chatGPT` and a nested `mt.chatGPT` form depending on version/entry point. PageGlyph should accept:

- `{"chatGPT":{...}}`
- `{"mt":{"chatGPT":{...}}}`
- `{"api":{"chatGPT":{...}}}`
- `{"api":{"mt":{"chatGPT":{...}}}}`

and normalize to the plugin's `mt.chatGPT` view. Be liberal; do not reject unknown keys.

Also note: the plugin expects `key`, not `api_key`/`apikey`; `host` is a base URL; `model` is a string; `extra_fields` is a **string containing JSON**, not an object, when read from preferences. In the HTTP `apis` JSON, `extra_fields` may be a string or object; accept both.

---

## 8. Compatibility checklist

### P0 — extension works unmodified

- [ ] `POST /translate` accepts `application/x-www-form-urlencoded; charset=UTF-8`.
- [ ] Accepts `src` as a data URI and as a server file path.
- [ ] Accepts `displayName`, `password`, `sourceLang`, `targetLang`, `saveToFile`, `withoutImage`, `headless`, `apis`, `template`, `projectSettings`, `workflow` without error.
- [ ] Returns `200 application/json` with `success:true`, `imgMap.boxes`, and `img` when an image is produced.
- [ ] `img` is raw base64 JPEG, no `data:` prefix.
- [ ] `imgMap.boxes[]` has `geometry.X/Y/width/height`, `target`, and `text`/`source`.
- [ ] `withoutImage=true` returns boxes without requiring `img`.
- [ ] Missing image still returns `imgMap`; missing boxes are not silently omitted on success.
- [ ] Busy/unknown target returns `200` text `all instances are busy`.
- [ ] No instance returns `200` text `no imagetrans is connected`.
- [ ] Wrong password returns `200` JSON `{"success":false,"message":"incorrect password"}`.
- [ ] Timeout returns `200` JSON `{"success":false,"message":"timeout"}` within the client's patience.
- [ ] CORS: `Access-Control-Allow-Origin` and `Access-Control-Allow-Private-Network: true` on `/translate`, including OPTIONS.
- [ ] `OPTIONS /translate` returns 200/204 with the required headers, no body.
- [ ] Body limit at least 10 MB.
- [ ] `GET /list` returns a JSON array with `name`, `displayName`, `running`.
- [ ] `GET /version` returns `2.2.0` (or a configured equivalent).
- [ ] No TLS requirement for loopback; if TLS, the client can accept the certificate or the user can change the URL.

### P0 — desktop bridge works

- [ ] WebSocket path `/imagetrans`, standard handshake, text frames.
- [ ] Accepts client events `set_name_and_password`, `set_running`, `keep_alive`, `set_translated`, `close_server`.
- [ ] `set_name_and_password` updates displayName/password; duplicate displayName closes the old connection.
- [ ] `keep_alive` gets `{"etype":"runFunction","prop":"heartbeatReceived","value":null}`.
- [ ] Sends `Translate` with exactly 8 string args in the documented order.
- [ ] Sends `TranslateRegion` with exactly 3 string args.
- [ ] `set_translated` parses `success`, `output`, `imgMap` object, `regionMap` object; routes result to the right pending request.
- [ ] `POST /image` multipart parses `file`, `name`, `success`, `message`, `imgMap` string, `regionMap` string; returns `success`.
- [ ] `set_running=false` marks idle; `set_running=true` updates running.
- [ ] `close_server` shuts down or is disabled by config; no remote unauthenticated shutdown by default.
- [ ] `ws_secret` enforced for `default*` names when configured.
- [ ] Re-dispatch/timeout behavior does not duplicate results or leak pending requests.

### P1 — scan translator and web UI

- [ ] `POST /translateRegion` accepts `base64`, `displayName`, `password`, `sourceLang`, `targetLang`.
- [ ] Returns `success:true` with `regionMap.source` and `regionMap.target[]` `{engine,text}`.
- [ ] Always includes `regionMap` on success.
- [ ] Invalid/missing base64 returns a clean JSON error, not a 500 HTML page.
- [ ] Serves `/`, `/index`, `/translator`, `/scantranslator`, `/settings` (at least 200 HTML or a useful page).
- [ ] `GET /stats` works if enabled; otherwise 404/403 is acceptable for local use.

### P1 — data fidelity

- [ ] `geometry` is in natural image pixels, origin top-left.
- [ ] `targetGeometry` is an object when present, never `null`; equal to `geometry` if no typesetting.
- [ ] `text` and `source` are identical when both are emitted.
- [ ] `target` preserves newlines; no HTML escaping unless the consumer expects it.
- [ ] `regionMap.target` preserves engine order and duplicate engines.
- [ ] Boxes with empty `target` are allowed but skipped by the extension renderer.
- [ ] Coordinates are numbers, not strings; floats are acceptable.

### P1 — ChatGPT/OpenAI host (optional)

- [ ] `POST {host}/chat/completions` accepts `model`, `messages`, `extra_fields`.
- [ ] Handles string content and vision content arrays.
- [ ] Returns `choices[0].message.content` as a string; no streaming.
- [ ] Batch output is numbered lines or a JSON object keyed `1..N`; no Markdown fences.
- [ ] Preserves literal `\n` markers and real newlines as the plugin expects.
- [ ] Accepts `Authorization: Bearer ...`; does not require a specific key for local use.
- [ ] `host` normalization handles both base URL and full `/chat/completions` URL.
- [ ] `extra_fields` and `force_no_think` artifacts do not break the request.

### P2 — operational polish

- [ ] `Cache-Control: no-store`.
- [ ] Request IDs and structured logs without logging image data or API keys.
- [ ] Temp file cleanup; no path traversal in `output`/`filename`.
- [ ] Graceful shutdown; no orphaned temp files.
- [ ] Configurable ports, bind address, TLS, max body, timeout.
- [ ] Optional password/secret for non-loopback binds.
- [ ] Rate limiting / body limits for `/image`.
- [ ] Health endpoint (can be `/version`) and readiness check for the WebSocket pool.

### Test matrix (minimum)

1. **Extension E2E, whole image, image mode:** right-click image → translated image replaces it; boxes clickable; no console errors.
2. **Extension E2E, front-end text mode:** enable `renderTextInFrontend`; server returns boxes only; text is drawn with correct geometry; vertical/RTL CSS works.
3. **Extension E2E, public fallback:** stop PageGlyph; extension offers public server; declining with `auto` falls back to MyMemory.
4. **Scan translator:** `/scantranslator` → select region → `/translateRegion` → source + multiple engine translations displayed.
5. **Instance check:** `/settings` → Check existing instances → `/list` shows displayName/running.
6. **Desktop bridge:** start desktop, connect, `set_name_and_password`; `/list` shows it; translate a page; confirm `set_translated` result and `/image` result both work.
7. **Duplicate displayName:** connect two clients with same name; first is closed.
8. **Wrong password:** non-default name with wrong password → JSON `incorrect password`; default-prefixed name with wrong password → `all instances are busy` (B4J quirk).
9. **Busy:** one instance busy, second idle, password empty → fallback; password non-empty → busy.
10. **Timeout:** fake a non-responding worker; confirm `timeout` after 240 s and re-dispatch behavior.
11. **Large image:** 10 MB data URI / 1500 px WebP; confirm no 413 and reasonable latency.
12. **CORS/PNA:** from a public HTTPS page, fetch `http://127.0.0.1:51042/translate`; confirm preflight includes `Access-Control-Allow-Private-Network: true`.
13. **JSONP/HTML:** `type=html` returns the exact `<img>` shape; `callback` wraps final JSON; test with a modern browser and document the MIME quirk.
14. **ChatGPT plugin host:** point desktop `host` at PageGlyph; translate single, batch, and vision; confirm numbered alignment and `\n` handling.

---

## 9. Licensing and clean-room notes

### 9.1 License status of the sources

| Project | License | Implication |
|---|---|---|
| `ImageTrans_wsServer` | **No license file**; Swagger has no license field. | Public source is not automatically open source. Treat as all-rights-reserved. Reimplement interfaces from facts; do not copy code, comments, HTML/CSS/JS, `warning.png`, `certificate.jks`. |
| `image-translation-server` | **No license file**. | Same. Do not copy `server.py`, templates, or assets. |
| `ImageTrans_chrome_extension` | **GPL-3.0** (README and LICENSE). | Do not copy code, HTML, CSS, prompts, or assets into Apache-2.0 PageGlyph. Network interop is not a derivative work, but importing/linking GPL code would be. |
| `ImageTrans_firefox_extension` | GPL-3.0 family. | Same. |
| `ImageTrans-Android` | **GPL-3.0**. | Same. Do not copy `ImageTransApiServer.java`, `Box.java`, or renderer code. |
| `ImageTrans_plugins` | **No license file**. | Treat as all-rights-reserved. Do not copy plugin code or prompt text. |
| `ImageTrans_Server` (old) | No license observed. | Historical; do not copy. |
| `ImageTrans-skills` | No license observed. | Do not copy the guide text wholesale; use facts. |
| ImageTrans desktop | Proprietary. | Interoperate via documented protocol; do not decompile/copy. |

The task brief said the Chrome extension is GPLv2; the actual repository is **GPL-3.0**. Record the correct license.

### 9.2 Interface facts vs. copyrighted expression

Protocols, endpoint names, parameter names, JSON field names, port numbers, status codes, and message ordering are **functional interface facts**. They are generally not protected by copyright (and interoperability is specifically favored in many jurisdictions). You can implement them independently.

Do **not** copy:

- B4J `.bas` source, comments, or structure.
- Python `server.py`, Flask routes, templates, `templates/*/1.itp`, `custom_workflow.json`, `description*.json`.
- Extension `getImage.js`, `background.js`, `options.js`, `cache.js`, HTML, CSS, images, locales.
- Android Java/Kotlin, renderer, `render.js`, `render.html`.
- Plugin `chatGPTMTPlugin.bas` or its prompt text.
- `warning.png`, `certificate.jks`, `rootCA.crt`, `ImageTrans.pem` (private key), icons, logos.
- Swagger prose. Write your own OpenAPI document from the facts.

The plugin prompt text is creative expression and may be copyrightable. Do not copy the default prompts verbatim. Write original prompts with the same placeholders and output contract.

### 9.3 Certificates and private keys

- `ImageTrans_wsServer/Files/certificate.jks` contains a private key (password `xulihang` in source). **Never redistribute.**
- `ImageTrans_chrome_extension/ImageTrans.pem` begins with `-----BEGIN PRIVATE KEY-----`. **Never redistribute.**
- `rootCA.crt` is a CA certificate; even public certs can be used for impersonation if the key is available. Generate your own.
- For `local.basiccat.org`, only the domain owner can obtain a trusted certificate. PageGlyph should use its own hostname or a local CA (mkcert) and document the trust step.

### 9.4 GPL boundary and Apache-2.0

- Apache-2.0 is compatible with GPL-3.0 for combined works (not GPL-2.0). But PageGlyph should not combine with GPL code at all if it wants to remain Apache-2.0.
- Keep GPL code out of the repository. Do not vendor the extension, Android app, or plugin.
- Interoperating over HTTP/WebSocket at arm's length is the standard way to avoid derivative-work status. Do not link, import, or translate GPL code into PageGlyph.
- If you study GPL code, keep a clean-room record: who studied what, what facts were extracted, and confirmation that no code was copied. A simple `docs/research/provenance.md` is enough; this report can serve as the factual basis.
- Do not use the ImageTrans or BasicCAT names/logos in a way that suggests endorsement. "ImageTrans-compatible" is nominative; "PageGlyph, the official ImageTrans server" is not.

### 9.5 Suggested NOTICE / provenance

PageGlyph's `NOTICE` can say:

> This project implements a compatible interface based on publicly documented behavior and black-box observation of ImageTrans_wsServer, the ImageTrans browser extensions, and related documentation. No GPL-licensed code, assets, prompts, or private keys from those projects are included. "ImageTrans" is a trademark of its respective owner; this project is not affiliated with or endorsed by BasicCAT.

Do not include upstream code in the NOTICE; just provenance and trademark disclaimer.

---

## 10. Open questions and verification gaps

These are worth resolving with a packet capture or a desktop test before freezing the spec:

1. **`output` vs `/image`:** Which path does the current desktop use in local vs remote mode? The source supports both; capture a real session to see the default.
2. **`set_translated` message field:** The desktop may send `message`, but B4J ignores it. If PageGlyph wants to surface errors, it must read it even though B4J does not.
3. **`targetGeometry` generation:** Confirm when the desktop emits it, whether it can be `null`, and whether it is omitted for untypeset boxes.
4. **`workflow` format:** Is it a workflow name, a JSON string, or a file path? B4J passes it opaquely; Python ignores it. Document what the desktop accepts.
5. **`apis` nesting:** Confirm whether the desktop expects flat `{"chatGPT":...}` or `{"mt":{"chatGPT":...}}` for a given version. Accept both.
6. **`type=html` + `callback` MIME:** B4J sends `text/html`; modern browsers may refuse. Decide whether PageGlyph should be byte-exact or functionally correct.
7. **JSONP callback validation:** B4J does not validate; PageGlyph should. Confirm no official script depends on dots/brackets in the callback name.
8. **B4J `heartbeatReceived` null serialization:** Confirm `"value":null` vs `"value":[]` from a real capture.
9. **WebSocket frame size:** Confirm the largest real `imgMap` and `src` frames; set limits accordingly.
10. **Desktop reconnect/backoff:** Does it reconnect automatically after a server restart? What interval? PageGlyph should not reject rapid reconnects.
11. **`public`/`tokens` behavior:** These are BasicCAT service features; decide whether PageGlyph needs them at all.
12. **Certificate/trust UX:** The default `local.basiccat.org` URL cannot be served with a trusted cert by a third party. Plan the onboarding flow (change URL, install local CA, or use HTTP loopback).
13. **Prompt copyright:** The plugin prompts are creative text; write original prompts. Have counsel review if you intend to ship a prompt pack.
14. **Trademark:** Confirm the acceptable "ImageTrans-compatible" phrasing and avoid logos.

---

## Appendix A: curl and WebSocket test recipes

### A.1 Whole image, boxes only

```bash
curl -sS http://127.0.0.1:51042/translate \
  -H 'Content-Type: application/x-www-form-urlencoded; charset=UTF-8' \
  --data-urlencode 'src=data:image/jpeg;base64,/9j/4AAQ...' \
  --data-urlencode 'displayName=default' \
  --data-urlencode 'password=' \
  --data-urlencode 'sourceLang=ja' \
  --data-urlencode 'targetLang=en' \
  --data-urlencode 'saveToFile=true' \
  --data-urlencode 'withoutImage=true' \
  --data-urlencode 'headless=true'
```

Expected:

```json
{"success":true,"imgMap":{"boxes":[{"text":"...","target":"...","geometry":{"X":1,"Y":2,"width":3,"height":4}}]}}
```

### A.2 Whole image, translated image

Same as A.1 with `withoutImage=false`. Expected `img` raw base64 and `imgMap`.

### A.3 Region

```bash
curl -sS http://127.0.0.1:51042/translateRegion \
  -H 'Content-Type: application/x-www-form-urlencoded; charset=UTF-8' \
  --data-urlencode 'base64=data:image/webp;base64,UklGR...' \
  --data-urlencode 'displayName=default' \
  --data-urlencode 'password=' \
  --data-urlencode 'sourceLang=ja' \
  --data-urlencode 'targetLang=en'
```

Expected:

```json
{"success":true,"regionMap":{"source":"...","target":[{"engine":"mymemory","text":"..."}]}}
```

### A.4 List / version / stats

```bash
curl -sS http://127.0.0.1:51042/list
curl -sS http://127.0.0.1:51042/version
curl -sS http://127.0.0.1:51042/stats
```

### A.5 CORS preflight

```bash
curl -sS -X OPTIONS http://127.0.0.1:51042/translate \
  -H 'Origin: https://example.com' \
  -H 'Access-Control-Request-Method: POST' \
  -H 'Access-Control-Request-Private-Network: true' \
  -D -
```

Expect `Access-Control-Allow-Origin`, `Access-Control-Allow-Private-Network: true`, and the allowed methods/headers.

### A.6 WebSocket smoke test

Use `websocat` or a small client:

```bash
websocat ws://127.0.0.1:51042/imagetrans
```

Send:

```json
{"type":"event","event":"set_name_and_password","params":{"name":"default","password":""}}
{"type":"event","event":"keep_alive","params":{}}
```

Expect:

```json
{"etype":"runFunction","prop":"heartbeatReceived","value":null}
```

Then trigger an HTTP `/translate` and observe the `Translate` frame.

---

## Appendix B: Live service observations (2026-12-07/08)

`GET https://service.basiccat.org:51043/version`:

```
HTTP/1.1 200 OK
Content-Length: 5
Server: Jetty(11.0.9)

2.2.0
```

`GET https://service.basiccat.org:51043/list`:

```json
[
  {"name":"1796671554113","displayName":"default2","running":false},
  {"name":"1796671571937","displayName":"default3","running":false},
  {"name":"1796671549301","displayName":"default","running":false}
]
```

`GET https://service.basiccat.org:51043/stats`:

```json
{
  "date": "12/07/2026",
  "total": 184,
  "ips": {
    "195.158.249.202": 10,
    "183.57.243.178": 1
  }
}
```

`GET https://service.basiccat.org:51043/translator`:

```
HTTP/1.1 200 OK
Content-Type: text/html;charset=utf-8
Content-Length: 16462
```

`GET https://service.basiccat.org:51043/image`:

```
HTTP/1.1 200 OK
Content-Length: 0
```

`POST https://service.basiccat.org:51043/translate` with an unknown displayName and a client IP over the public rate limit returned a `success:true` warning image and box, confirming the `public` rate-limit branch. Do not reproduce that behavior locally.

`POST /translateRegion` with empty `base64` returned a Jetty 500 HTML page (`IllegalStateException: WRITER`), confirming the missing validation bug. PageGlyph should return a clean error.

---

## Appendix C: Source-file map

| Fact | Source |
|---|---|
| Ports 51042/51043, WS path `/imagetrans`, handlers, static root | `ImageTrans_wsServer/ImageTrans_wsServer.b4j` |
| `/translate` dispatch, saveToFile, rate limit, response shapes, timeout | `ImageTrans_wsServer/TranslateHandler.bas` |
| `/translateRegion` behavior, 500 on empty base64 | `ImageTrans_wsServer/TranslateRegionHandler.bas` |
| `/image` multipart fields, response | `ImageTrans_wsServer/ImageHandler.bas` |
| `/list` shape | `ImageTrans_wsServer/ListHandler.bas` |
| `/version` body | `ImageTrans_wsServer/VersionHandler.bas` |
| `/stats` shape | `ImageTrans_wsServer/StatsHandler.bas` |
| CORS configuration | `ImageTrans_wsServer/ImageTrans_wsServer.b4j`, `CorsFilter.bas`, handler headers |
| WebSocket events and args | `ImageTrans_wsServer/ImageTrans.bas`, `ImageTransShared.bas` |
| Busy/cooldown/re-dispatch | `ImageTrans_wsServer/ImageTransShared.bas`, `TranslateHandler.bas` |
| `ws_secret`, `public`, `tokens`, `shutdownoff` | `ImageTrans_wsServer/ImageTransShared.bas`, `TranslateHandler.bas` |
| `imgMap`/`regionMap` schema | `ImageTrans_wsServer/swagger.json`, handlers |
| targetGeometry overlay | `ImageTrans_wsServer/Files/translator.html` |
| Extension defaults, request body, response use, cache | `ext/ImageTrans/getImage.js`, `options.js`, `background.js`, `popup.js`, `manifest.json` |
| Extension license | `ext/LICENSE`, `ext/README.md` (GPL-3.0) |
| Firefox parity | `ImageTrans_firefox_extension/ImageTrans/getImage.js`, `options.js` |
| Python divergences | `image-translation-server/server.py`, `templates/*` |
| Android server shape | `ImageTrans-Android/app/src/main/java/com/basiccat/imagetrans/ImageTransApiServer.java`, `Box.java` |
| ChatGPT plugin config/prompts/request/response | `ImageTrans_plugins/chatGPTMT/chatGPTMTPlugin.bas`, `readme.md` |
| `api` settings examples | `ImageTrans-skills/imagetrans-cli/SKILL.md` |
| Certificate/DNS | `https://blog.xulihang.me/ImageTrans_wsServer/`, `dig` |
| API usage examples | `https://www.basiccat.org/self-hosted-manga-translation-api-server` |
| `local.basiccat.org` / `service.basiccat.org` behavior | live probes |

---

*End of report.*
