# Mobile Studio MVP

## Scope of this branch

This branch adds an independent, read-only mobile dashboard beside the existing desktop UI. It does not modify `webui/server.py`, the desktop assets, Tela, the model folders, or the generation queue.

The first checkpoint is intentionally read-only:

- Show Tela state, current job, queue count, GPU/system primitive metrics.
- List scanned checkpoints and LoRAs without exposing local absolute paths.
- List recent input assets and history metadata without exposing filesystem paths.
- Require a bearer token for every mobile API response.
- Bind the gateway to one explicit IP address. For remote access, use the PC's WireGuard interface IP, not `0.0.0.0`.
- Keep the existing H3-tela HTTP server bound to `127.0.0.1`.

## Files

- `webui/mobile_server.py`: standard-library HTTP gateway; only proxies a fixed set of GET endpoints.
- `webui/mobile/index.html`, `app.js`, `style.css`: independent mobile page.

## Start (Windows PowerShell)

1. Keep H3-tela Studio running normally. Its local API is expected at `http://127.0.0.1:8770` by default.
2. Generate a random token with at least 32 characters and keep it private:

   ```powershell
   $bytes = New-Object byte[] 32
   $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
   $rng.GetBytes($bytes)
   $rng.Dispose()
   $token = [Convert]::ToBase64String($bytes)
   $env:MOBILE_STUDIO_TOKEN = $token
   ```

3. Find the PC's WireGuard IPv4 address, then start the gateway using the Python interpreter bundled with H3-tela Studio:

   ```powershell
   & "C:\path\to\H3-tela Studio\python\python.exe" ".\webui\mobile_server.py" --host "YOUR_WIREGUARD_IP" --port 8788
   ```

4. On the phone, with WireGuard connected, open `http://YOUR_WIREGUARD_IP:8788/mobile/` and enter the token printed/stored in the PowerShell variable:

   ```powershell
   $token
   ```

Do not put the token in a URL, source file, screenshot, or chat. The token is held in browser `sessionStorage` for the current tab session.

## Network safety

- Do not bind this service to `0.0.0.0` or expose it through router port forwarding.
- Bind only to the PC's WireGuard interface address.
- Add a Windows Firewall inbound rule limited to the WireGuard interface/profile and the chosen TCP port. Do not create a public-network allow rule.
- The gateway uses HTTP inside the WireGuard tunnel. This first checkpoint is not yet a fully installable PWA; service-worker installation requires a trusted HTTPS origin.
- The existing local H3-tela API has no authentication. It remains loopback-only and must never be exposed directly.
- The gateway has no POST routes. Generation, cancellation, deletion, settings changes, file upload, and arbitrary file streaming are deliberately unavailable in this checkpoint.

## Known follow-up work

1. Test on the user's packaged Windows Python runtime and verify the actual local WebUI port.
2. Add authenticated media streaming using server-side asset IDs, never caller-supplied paths.
3. Add bounded/streamed upload with size limits, extension and content validation, duplicate-safe names, and integrity checks.
4. Add a typed generation API that accepts selected model and asset IDs, resolves them to approved paths server-side, validates the request, and submits to the existing queue.
5. Add task refresh and cancellation with explicit confirmation; keep cancellation separate from browser disconnect.
6. Add HTTPS for trusted PWA installation, and only then add a service worker that caches static assets but never private API or video responses.

## Validation status

The code has been committed to this feature branch but has not yet been run on the user's Windows installation. Treat it as an initial implementation for review/testing, not a production-ready remote-control service.
