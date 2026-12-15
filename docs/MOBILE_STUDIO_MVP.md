# Mobile Studio MVP

## Scope of this branch

This branch adds an independent mobile dashboard beside the existing desktop UI. It does not modify `webui/server.py`, the desktop assets, Tela, or the model folders. Mobile uploads are passed through the existing upload endpoint. The first constrained generation paths add text-to-video and first/last-frame image-to-video jobs to the existing queue; reference-video workflows and destructive actions remain disabled.

- Show Tela state, current job, queue count, GPU/system primitive metrics.
- List scanned checkpoints and LoRAs without exposing local absolute paths.
- List recent input assets and history metadata without exposing filesystem paths.
- Preview completed history videos through a server-side history-ID lookup and byte-range proxy; the phone never supplies a filesystem path.
- Require a bearer token for API operations; a short-lived HttpOnly session cookie is used only for browser-native video playback.
- Upload images, videos, and audio through a size-limited, signature-checked gateway endpoint with upload progress.
- Submit constrained text-to-video and first/last-frame image-to-video jobs. The phone sends model IDs, optional LoRA IDs, and image asset IDs; the gateway resolves the actual checkpoint, LoRA, and image paths on the PC. Both paths are limited to 1–15 seconds, a small resolution allowlist, and 1–25 sampling steps.
- Bind the gateway to one explicit IP address. For remote access, use the PC's WireGuard interface IP, not `0.0.0.0`.
- Keep the existing H3-tela HTTP server bound to `127.0.0.1`.

## Files

- `webui/mobile_server.py`: standard-library HTTP gateway; proxies allowlisted status reads, history-ID-bound video streams, bounded media uploads, and constrained text-to-video jobs.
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
- Mobile job submission accepts only strict T2V or first/last-frame I2V fields. The gateway resolves model IDs and optional LoRA IDs against the live model scan and image asset IDs against the current input index, rejects ambiguous/missing assets, unreadable models, and non-ready Tela state, computes H3's required 17k+5 frame count, and forwards only the validated payload. It does not accept browser-supplied paths, arbitrary refs, arbitrary tabs, or advanced desktop form fields.
- Mobile cancellation accepts only a 32-character job ID that is currently running or queued. The UI asks for confirmation; cancelling a running job stops the Tela process, so the next generation may need to reload the model. Disconnecting the browser does not cancel work. Deletion, settings changes, and arbitrary file streaming remain unavailable. Video preview is limited to completed video entries in the existing history list; the upstream `/file` endpoint applies its own allowed-directory check.

## Known follow-up work

1. Test on the user's packaged Windows Python runtime and verify the actual local WebUI port.
2. Extend generation beyond T2V and first/last-frame I2V: reference-video workflows, multiple LoRAs, and advanced H3 options.
3. Extend generation with reference-video workflows, multiple LoRAs, and advanced H3 options.
4. Add HTTPS for trusted PWA installation, and only then add a service worker that caches static assets but never private API or video responses.

## Validation status

The code has been committed to this feature branch but has not yet been run on the user's Windows installation. Treat it as an initial implementation for review/testing, not a production-ready remote-control service.
