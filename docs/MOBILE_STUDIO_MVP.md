# Mobile Studio MVP

## Scope of this branch

This branch adds an independent mobile dashboard beside the existing desktop UI. It does not modify `webui/server.py`, the desktop assets, Tela, the model folders, or the generation queue. Mobile uploads are passed through the existing upload endpoint; generation and other destructive actions remain disabled.

The first checkpoint intentionally keeps generation and destructive actions disabled:

- Show Tela state, current job, queue count, GPU/system primitive metrics.
- List scanned checkpoints and LoRAs without exposing local absolute paths.
- List recent input assets and history metadata without exposing filesystem paths.
- Preview completed history videos through a server-side history-ID lookup and byte-range proxy; the phone never supplies a filesystem path.
- Require a bearer token for API operations; a short-lived HttpOnly session cookie is used only for browser-native video playback.
- Upload images, videos, and audio through a size-limited, signature-checked gateway endpoint with upload progress.
- Submit a constrained text-to-video job: the phone sends a model ID and approved generation settings, while the gateway resolves the actual checkpoint path on the PC. The first mobile generation path intentionally supports T2V only, 1–15 seconds, a small resolution allowlist, and 1–25 sampling steps.
- Bind the gateway to one explicit IP address. For remote access, use the PC's WireGuard interface IP, not `0.0.0.0`.
- Keep the existing H3-tela HTTP server bound to `127.0.0.1`.

## Files

- `webui/mobile_server.py`: standard-library HTTP gateway; proxies fixed read-only endpoints, history-ID-bound video streams, and bounded media uploads.
- `webui/start_mobile_studio.ps1`: Windows PowerShell launcher with local API and bind-address checks.
- `webui/mobile/index.html`, `app.js`, `style.css`: independent mobile page.

## Start (Windows PowerShell)

1. Keep H3-tela Studio running normally. Its local API is expected at `http://127.0.0.1:8770` by default.
2. Copy the `webui` folder from this branch into the same relative location in the program directory, preserving the existing desktop files.
3. Open PowerShell and run:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\webui\start_mobile_studio.ps1"
   ```

   The launcher uses the bundled interpreter at `<program directory>\python\python.exe` (the same runtime path documented by the project's MCP setup). It checks that the local H3-tela API is already responding, lists the computer's IPv4 addresses, verifies the selected address belongs to this PC, and asks for explicit confirmation before binding. It then generates a random 256-bit bearer token and starts the gateway.

4. On the phone, connect WireGuard, open the URL printed by the launcher, and enter the one-time token shown in the PowerShell window.

Do not put the token in a URL, source file, screenshot, or chat. The token is held in browser `sessionStorage` for the current tab session. After successful authentication, the gateway also sets an HttpOnly, SameSite=Strict cookie for native video playback; disconnect clears that cookie. Closing the PowerShell process stops the gateway. The launcher does not change Windows Firewall rules.

## Network safety

- Do not bind this service to `0.0.0.0` or expose it through router port forwarding.
- Bind only to the PC's WireGuard interface address.
- Add a Windows Firewall inbound rule limited to the WireGuard interface/profile and the chosen TCP port. Do not create a public-network allow rule.
- The gateway uses HTTP inside the WireGuard tunnel. This first checkpoint is not yet a fully installable PWA; service-worker installation requires a trusted HTTPS origin.
- The existing local H3-tela API has no authentication. It remains loopback-only and must never be exposed directly.
- Authenticated POST routes are `/m/api/upload` and `/m/api/jobs`. Upload requires a bearer header (cookie-only requests are rejected), a declared content length, a 256 MB maximum, an allowlisted extension, and a matching file signature. It streams data to the loopback backend in chunks.
- Mobile job submission accepts only a strict T2V field allowlist. The gateway resolves a model's relative ID against the live model scan, rejects unreadable models and non-ready Tela state, computes H3's required 17k+5 frame count, and forwards only the validated payload. It does not accept browser-supplied paths, LoRAs, refs, arbitrary tabs, or advanced desktop form fields. Cancellation, deletion, settings changes, and arbitrary file streaming remain unavailable. Video preview is limited to completed video entries in the existing history list; the upstream `/file` endpoint applies its own allowed-directory check.

## Known follow-up work

1. Test on the user's packaged Windows Python runtime and verify the actual local WebUI port.
2. Add bounded/streamed upload with size limits, extension and content validation, duplicate-safe names, and integrity checks.
4. Add a typed generation API that accepts selected model and asset IDs, resolves them to approved paths server-side, validates the request, and submits to the existing queue.
5. Add task refresh and cancellation with explicit confirmation; keep cancellation separate from browser disconnect.
6. Add HTTPS for trusted PWA installation, and only then add a service worker that caches static assets but never private API or video responses.

## Validation status

The code has been committed to this feature branch but has not yet been run on the user's Windows installation. Treat it as an initial implementation for review/testing, not a production-ready remote-control service.
