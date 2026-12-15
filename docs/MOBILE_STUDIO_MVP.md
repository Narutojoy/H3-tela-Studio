# Mobile Studio MVP

## Scope of this branch

This branch adds an independent mobile dashboard beside the existing desktop UI. It does not modify `webui/server.py`, the desktop assets, Tela, or the model folders. Mobile uploads are passed through the existing upload endpoint. Constrained text-to-video, first/last-frame image-to-video, and a first reference-video workflow submit validated jobs to the existing queue. Destructive actions remain disabled.

- Show Tela state, current job, queue count, GPU/system primitive metrics.
- List scanned checkpoints and LoRAs without exposing local absolute paths.
- List recent input assets and history metadata without exposing filesystem paths.
- Preview completed history videos through a server-side history-ID lookup and byte-range proxy; the phone never supplies a filesystem path.
- Require a bearer token for API operations; a short-lived HttpOnly session cookie is used only for browser-native video playback.
- Upload images, videos, and audio through a size-limited, signature-checked gateway endpoint with upload progress.
- Submit constrained T2V and I2V jobs, plus reference-video jobs using a selected main video and a 1–15 second clip range. Reference-video jobs support up to 12 ordered person/reference images, one main video plus up to three additional videos, and up to three ordered audio references when the installed Tela engine advertises multi-audio support (one audio reference remains available on older engines). The `request.refs` order mirrors the desktop UI: Picture 1..n, Video 1..4, then Audio 1..3. Reference images also support the desktop's capability-gated global `max` size and per-image `:prompt` mode (text-encoder only, not a visual reference). Each selected picture can also carry optional appearance and environment notes, plus a scene-reference flag (the first picture remains the primary character image); these are passed as the desktop `looks` array and are used only when automatic prompt expansion is enabled. Main and additional reference videos expose per-video read size and optional window selection; the gateway validates selected asset IDs, window syntax, and window bounds before appending the desktop-compatible `:0.5mp`, `:0.23mp`, and `:w...` suffixes. Each main/additional reference video also has independent input-size controls (original, 0.5 MP, or 0.23 MP) and optional window targeting (for example `0-2` or `0,2`). The gateway validates the asset IDs and window indices, then emits the desktop-compatible `:0.5mp` / `:w0-2` suffixes. When the main guide video is trimmed, the worker preserves its size/window suffixes on the temporary clip. The gateway switches forced-original-audio mode to generated audio in the same multi-video/multi-audio cases as the desktop UI. Reference-video jobs also enable the desktop's automatic six-section prompt expansion by default when the prompt is a short instruction and both a person image and video are present; already structured six-section prompts pass through unchanged. A checkbox can disable automatic expansion. Reference-video jobs also support local inpainting using automatic face masks or an uploaded image/video mask, with denoise, mask grow/feather/invert, and optional FaceFix. ControlNet is exposed in T2V, I2V, and reference-video modes when the installed engine advertises support: select an allowlisted ControlNet model, set strength from 0 to 2, and choose an image/video control asset, or, in reference-video mode, extract edge lines from the selected reference clip. The gateway resolves all media IDs and model IDs server-side, rejects unsupported engine capabilities, and enforces the desktop's mutual exclusions between inpainting and ControlNet and between ControlNet and overlong windowed jobs. Mobile video generation also supports latent second-pass upscaling when the engine advertises `latent-upscaler`: select an allowlisted latent upscaler model, scale, and split continuation (small-resolution steps + enlarged-resolution steps), refine, or upscale-only mode. Model IDs are resolved against the live model scan; scale, step counts, and denoise are range-checked server-side. Pixel upscaling is also supported with installed RelayVSR ×2/×4 or SeedVR2 models and their required VAEs. It can run independently after generation, or be chained after latent second-pass upscaling: the gateway marks the pixel pass with the desktop-compatible `after` flag so the desktop worker releases the first job and automatically queues the pixel pass. RelayVSR exposes detail strength and video keyframe interval; SeedVR2 exposes color correction and tile size. The gateway only lists model variants that the desktop model scan reports as fully installed.  Installed Dial files can also be selected (up to eight), each with an independent strength from -2 to 2 and a hold/lock flag. The gateway resolves Dial IDs against the live model scan and checks the engine capability before submission. Reference-video mode can select existing desktop-created RefMods, with up to eight entries and per-entry strength/copy counts (matching the desktop repeat range of 1–4). The mobile page can also create a new RefMod from 1–8 selected image-library assets, with a name, concept type, and optional description; the gateway resolves image IDs server-side and proxies only the validated paths to the loopback desktop endpoint. The mobile API reads RefMod names from the desktop's `/api/refmods` response and never exposes the RefMod directory. Reference-video mode also exposes the desktop's optional post-generation face refinement and face blur levels (auto or 1–5) when the new Tela engine is available; these are mutually exclusive with inpainting. It can also lock only a selected time interval of the original clip's audio when the installed Tela engine supports audio-window locking. The gateway validates the interval against the selected clip and rejects combinations that the desktop workflow does not support, including local inpainting or latent second-pass upscaling. The phone sends asset IDs rather than filesystem paths; the gateway resolves checkpoint and media paths on the PC and rejects duplicate, ambiguous, missing, or unsupported assets. Up to eight allowlisted LoRAs can be selected with a shared strength. Advanced controls include an allowlisted sampler, CFG, negative prompt, and the desktop-compatible long-window presets. On newer Tela engines, the mobile form also exposes independent video/audio SigmaShift values and forwards them using the desktop-compatible `options: ["shift=video/audio"]` format; blank fields use the desktop defaults 12 / 3. The mobile history list supports toggling favorites and removing a history record without deleting its generated output file; the gateway accepts only an existing history ID and never exposes the desktop file-delete option. The history panel can filter all records, favorites, or failed/incomplete jobs, and progressively reveal older entries in batches of eight. The gateway returns the existing history list as metadata only; it does not expose historical request paths or raw job JSON. Jobs use an allowlisted resolution and 1–25 sampling steps. T2V/I2V require an `fl2va` checkpoint; reference-video mode requires a `ref2va` checkpoint.
- Bind the gateway to one explicit IP address. For remote access, use the PC's WireGuard interface IP, not `0.0.0.0`.
- Keep the existing H3-tela HTTP server bound to `127.0.0.1`.

## Files

- `webui/mobile_server.py`: standard-library HTTP gateway; proxies allowlisted status reads, history-ID-bound video streams, bounded media uploads, and constrained T2V, I2V, and reference-video jobs.
- `webui/start_mobile_studio.ps1`: Windows PowerShell launcher with local API and bind-address checks.
- `webui/mobile/index.html`, `app.js`, `style.css`: independent mobile page. `manifest.webmanifest`, `sw.js`, and `icon.svg` add the PWA shell; the service worker caches only the mobile shell assets, never API responses or generated video streams. Registration and the install prompt are enabled only on a trusted secure origin (HTTPS or localhost); the current WireGuard launcher still serves HTTP, so installation remains unavailable until TLS is configured.

## Start (Windows PowerShell)

1. Keep H3-tela Studio running normally. The launcher reads `webui_port` from `webui/data/settings.json` (default `8770`) and checks that configured local API port.
2. Copy only these newly added files/folders from this branch into the same relative location in the program directory: `webui/mobile_server.py`, `webui/start_mobile_studio.ps1`, and the entire `webui/mobile/` folder. Do **not** replace `webui/server.py`, `webui/static/`, `webui/data/`, or any existing model/media folders. This keeps the installed desktop UI and its backend untouched.
3. Open PowerShell and run:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\webui\start_mobile_studio.ps1"
   ```

   The launcher uses the bundled interpreter at `<program directory>\python\python.exe` (the same runtime path documented by the project's MCP setup). It reads the configured WebUI port, checks that the local H3-tela API is already responding, lists the computer's IPv4 addresses, verifies the selected address belongs to this PC, and asks for explicit confirmation before binding. It then generates a random 256-bit bearer token and starts the gateway.

4. On the phone, connect WireGuard, open the URL printed by the launcher, and enter the one-time token shown in the PowerShell window.

5. For HTTPS/PWA use, create a PEM certificate and private key outside the repository. The certificate's Subject Alternative Name (SAN) must contain the computer's WireGuard IPv4 address. For example, with OpenSSL (replace the address with the actual WireGuard IP):

   ```powershell
   openssl req -x509 -newkey rsa:3072 -sha256 -days 365 -nodes `
     -keyout mobile.key -out mobile.crt -subj "/CN/10.0.0.2" `
     -addext "subjectAltName=IP:10.0.0.2" `
     -addext "basicConstraints=critical,CA:TRUE" `
     -addext "keyUsage=critical,digitalSignature,keyCertSign,cRLSign" `
     -addext "extendedKeyUsage=serverAuth"
   ```

   Keep `mobile.key` private and outside the repository. Run the launcher again and provide both PEM paths when prompted. Install/trust the matching certificate on the phone using Android's certificate settings; proceed only when the browser shows a valid secure connection without a certificate warning. If the phone does not trust the certificate, do not bypass the warning; remain on HTTP only inside WireGuard until a trusted certificate is available.

Do not put the token in a URL, source file, screenshot, or chat. The token is held in browser `sessionStorage` for the current tab session. After successful authentication, the gateway also sets an HttpOnly, SameSite=Strict cookie for native video playback; disconnect clears that cookie. Closing the PowerShell process stops the gateway. The launcher does not change Windows Firewall rules.

## Network safety

- Do not bind this service to `0.0.0.0` or expose it through router port forwarding.
- Bind only to the PC's WireGuard interface address.
- Add a Windows Firewall inbound rule limited to the WireGuard interface/profile and the chosen TCP port. Do not create a public-network allow rule.
- The gateway can run as HTTP (default) or optional HTTPS when both `--tls-cert` and `--tls-key` PEM files are supplied. The Windows launcher prompts for these optional paths; TLS uses TLS 1.2 or newer and adds the Secure attribute to the browser video-session cookie. The certificate SAN must match the WireGuard IP and the phone must trust it.
- The existing local H3-tela API has no authentication. It remains loopback-only and must never be exposed directly.
- Authenticated POST routes are `/m/api/upload`, `/m/api/jobs`, and `/m/api/jobs/cancel`. Upload requires a bearer header (cookie-only requests are rejected), a declared content length, a 256 MB maximum, an allowlisted extension, and a matching file signature. It streams data to the loopback backend in chunks.
- Mobile job submission accepts only strict T2V, first/last-frame I2V, or reference-video fields. The gateway resolves model IDs and optional LoRA IDs against the live model scan, and image/video asset IDs against the current input index. It rejects ambiguous/missing assets, unreadable models, invalid clip ranges, incompatible checkpoint families, unsupported multi-video/audio combinations, and non-ready Tela state. Reference-video jobs use the desktop backend's `tab=ref`, `request.refs`, `trim`, and `cut` structure; H3's required 17k+5 frame count is calculated server-side. It does not accept browser-supplied paths, arbitrary refs, arbitrary tabs, or advanced desktop form fields.
- Mobile cancellation accepts only a 32-character job ID that is currently running or queued. The UI asks for confirmation; cancelling a running job stops the Tela process, so the next generation may need to reload the model. Disconnecting the browser does not cancel work. Deletion, settings changes, and arbitrary file streaming remain unavailable. Video preview is limited to completed video entries in the existing history list; the upstream `/file` endpoint applies its own allowed-directory check.

## Known follow-up work

1. Test on the user's packaged Windows Python runtime and verify the actual local WebUI port.
2. Continue closing the remaining desktop parity gaps, especially per-reference-video metadata controls and additional workflow-specific options not yet represented in the mobile form.
3. Test the optional TLS launcher path with a trusted certificate on the actual Android phone, then verify PWA installation and offline shell behavior. The PWA manifest and static-only service worker are in place; they remain inactive on HTTP.

## Validation status

The code has been committed to this feature branch but has not yet been run on the user's Windows installation. Treat it as an initial implementation for review/testing, not a production-ready remote-control service.
