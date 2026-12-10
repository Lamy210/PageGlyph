# HTTP endurance (real translation) — 2026-12-11

Server on port 51054: hybrid OCR + Ollama `gemma4:e4b`, cache disabled.
Client looped multipart `POST /api/v1/translate/image` over 8 rotating
fixture images for 35 minutes of wall time (concurrent PoC work ran in
parallel on the same machine, inflating latencies):

```
DONE count=106 errors=0 p50=16535ms p95=43480ms p99=52810ms elapsed=2130s
```

- 106 real OCR+translation requests, **0 errors**.
- Latency windows after parallel work stopped recovered to p50 ~1s;
  the aggregate p95 is dominated by the contended period, so it is not a
  clean-room latency claim.
- Server RSS samples showed no monotonic growth (46–124MB range across
  samples; the pid sampler is noisy under macOS `ps`, so treat as
  "no leak observed" rather than a precise figure).

This complements the earlier pipeline-only 35-minute run (348 translations,
0 errors, peak RSS flat at 595MB in-process).

# Firefox extension E2E blocker (verified attempts, 2026-12-11)

Selenium + GeckoDriver (Firefox 159, `--allow-system-access`):

1. Extension installs successfully (`install_addon` returns the id).
2. Direct navigation to `moz-extension://<id>/options.html`:
   `UnsupportedOperationError` from Marionette.
3. `about:addons` navigation: blocked without `--allow-system-access`;
   with it, the page loads but the installed card exposes no reachable
   Preferences button through shadow-DOM traversal (only an update
   button is present in the card shadow root; deep search finds no
   prefer/option buttons even after expanding the card).
4. Playwright's Firefox does not support extensions (upstream limitation).
5. `--remote-debugging-port` websocket handshake is rejected by this
   Firefox build (HTTP 200 on upgrade).

Conclusion: Firefox *extension* E2E automation is not viable with these
drivers in this environment. The Firefox web-UI smoke test (Playwright,
real translation + restore) remains the Firefox coverage; extension E2E
stays an explicit No-Go until a driver path allows privileged-page
navigation or extension-context scripting.
