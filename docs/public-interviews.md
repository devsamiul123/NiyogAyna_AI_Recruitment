# Public interviews with Cloudflare Tunnel and LiveKit

Any supported Docker computer can run NiyogAyna and must stay awake and online. Ollama, model storage and cloudflared run in containers; no host Ollama or Cloudflare executable is required. Cloudflare Tunnel provides the application's public HTTPS address. Browsers connect directly to LiveKit Cloud for audio/video, including its managed connectivity/relay infrastructure. Do not tunnel a local LiveKit media port through the HTTP tunnel. This setup does not require router port forwarding or a public IP on the host PC.

## 1. Create a LiveKit Cloud project

1. Sign in at https://cloud.livekit.io and create a project.
2. Copy its project WebSocket URL (`wss://YOUR-PROJECT.livekit.cloud`) and generate/copy the API key and API secret from project settings.
3. Keep those credentials in the server's `.env` only. They must never appear in Vue code, email links or public configuration. The backend signs short-lived, room-specific tokens for the authenticated interviewer/candidate.
4. Check your project's plan/usage limits before inviting candidates. The Build plan has capped allowances; do not assume unlimited free calling. See [LiveKit quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/).

## 2. Create a stable Cloudflare Tunnel

Use a domain you control that is managed in Cloudflare. Domain registration is separate from the tunnel service.

1. Open Cloudflare's dashboard and locate **Networks / Connectors / Cloudflare Tunnels** (dashboard labels can change).
2. Create a **Cloudflared** tunnel, for example `niyogayna`, and select Docker as the connector installation method.
3. Copy only the connector token from the displayed installation command into `CLOUDFLARE_TUNNEL_TOKEN` below. Do not paste the whole command into `.env`.
4. Add a published application route/public hostname, for example `interviews.example.com`.
5. Set service type **HTTP** and service URL **`frontend:80`**. This hostname resolves inside the Docker network used by the supplied connector. Do not use `localhost:8080` for a container connector.
6. Route the whole hostname without restricting it to a single path. Login, assets, API, uploads and interview pages all need the same HTTPS origin. Avoid cache rules that cache `/api/*`.

Follow [Cloudflare's tunnel setup](https://developers.cloudflare.com/tunnel/) for current dashboard instructions. A named tunnel retains the hostname across restarts. Quick Tunnels have temporary URLs and do not support SSE, which the JD-generation interface uses; they are unsuitable for the full application. See [Quick Tunnel limitations](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).

## 3. Set the application environment

Edit the existing root `.env`, preserving its database password and other credentials:

```env
INTERVIEW_MEDIA_PROVIDER=livekit
LIVEKIT_URL=wss://YOUR-PROJECT.livekit.cloud
LIVEKIT_API_KEY=YOUR_LIVEKIT_API_KEY
LIVEKIT_API_SECRET=YOUR_LIVEKIT_API_SECRET
CLOUDFLARE_TUNNEL_TOKEN=YOUR_CLOUDFLARE_CONNECTOR_TOKEN
APPLICATION_BASE_URL=https://interviews.example.com
SESSION_COOKIE_SECURE=true
QUICK_TUNNEL_ENABLED=false
```

`CLOUDFLARE_TUNNEL_TOKEN` is different from `CLOUDFLARE_API_TOKEN`, which belongs to text AI configuration. No provider key goes into a `VITE_*` variable. Leave `WEBRTC_ICE_SERVERS` alone: it applies to the alternative P2P transport, not LiveKit Cloud. Speech provider settings stay independent.

Use one public-link mode: the named connector above with `QUICK_TUNNEL_ENABLED=false`, or the managed Quick Tunnel below with `QUICK_TUNNEL_ENABLED=true`. Managed mail waits for a live Quick Tunnel when that mode is enabled, even if a named hostname is configured.

## 4. Build and start the app and connector

From the project root:

```powershell
docker compose -f compose.yaml -f compose.tunnel.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.tunnel.yaml ps
docker compose -f compose.yaml -f compose.tunnel.yaml logs --tail=50 tunnel
```

The connector must show as connected in Cloudflare. The host needs outbound connectivity to Cloudflare and LiveKit; the backend and database host ports remain loopback-bound. Do not expose ports 8000 or 5433 on the router. Avoid sharing raw connector logs/configuration because they can contain operational details.

## 5. Sign in using the public HTTPS hostname

1. Open `https://interviews.example.com` on the host and the candidate's device. Use the public hostname on both devices, rather than mixing LAN HTTP and public HTTPS.
2. Sign in again. Secure cookies are intended for HTTPS; switching origins does not transfer an existing login session.
3. HTTPS enables normal browser microphone/camera permission prompts. Remove reliance on Chrome insecure-origin flags for this URL.
4. Publish new job posts and send new invitations after setting `APPLICATION_BASE_URL`. Newly generated links use this address; old emails/posts are not rewritten. Check any manually overridden invitation URL before sending.
5. New invitation emails contain a room-specific bearer link. Its single-use token opens candidate access without an account login; ordinary room URLs still require an assigned account. Repeated interview rounds use separate room IDs.

## 6. Test using genuinely different networks

1. Use fictional accounts/data. Schedule an interview and have both assigned participants join.
2. Connect the host via Wi-Fi and the candidate via mobile data or another router.
3. Verify audio/video in both directions, mute, camera toggle, audio-only join, Leave/Reconnect and recovery after a brief network interruption. One tab per participant is recommended; a duplicate LiveKit identity can replace its previous connection.
4. Start the interview and obtain both transcription consents. Verify that only the interviewer sees captions and that the two audio tracks retain speaker labels. LiveKit carries media; AssemblyAI recognition runs through the existing application worker and requires ASSEMBLYAI_API_KEY plus both participants' cloud-transcription consent.
5. End the interview. Verify both clients leave the media room, saved transcripts remain available and new token requests are rejected. Deleting an interview/candidate also attempts server-side room deletion.

## 7. Routine operation and troubleshooting

- Use the same two `-f` arguments when operating the combined deployment. Ordinary `docker compose down` without the overlay may leave the connector running as an orphan.
- Stop all services without deleting data: `docker compose -f compose.yaml -f compose.tunnel.yaml down`. Never add `-v` unless you intend to erase stored data.
- After editing `.env`: `docker compose -f compose.yaml -f compose.tunnel.yaml up -d --no-deps --force-recreate backend worker tunnel`.
- Website unreachable: check the connector status, DNS route and exact `http://frontend:80` origin. The PC and Docker must be running.
- Website works but LiveKit fails: check the WSS URL/key/secret belong to the same project, project quotas, device firewall and LiveKit connectivity. [LiveKit firewall requirements](https://docs.livekit.io/deploy/admin/firewall/) describe permitted outbound media/relay connections. A separate personal TURN server is not required for this LiveKit Cloud setup.
- Token endpoint 409: join the interview first and ensure it is not completed. A 503 indicates missing/invalid server configuration. A 401/404 indicates login or assignment/ownership access problems.
- Media connects but no captions: check Start, both consents, the worker and the separately configured speech provider. Candidate captions remain intentionally unavailable.
- Return to LAN P2P: set `INTERVIEW_MEDIA_PROVIDER=p2p`, `APPLICATION_BASE_URL=http://HOST_IP:8080` and `SESSION_COOKIE_SECURE=false`, stop the connector, then recreate backend/worker.

## Security and verification limits

### Start and capture a Quick Tunnel from the application

This option runs cloudflared inside the backend and captures the generated address. No connector token, domain or manual URL copying is needed.

1. In the root .env set QUICK_TUNNEL_ENABLED=true. Keep your existing LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET settings, with INTERVIEW_MEDIA_PROVIDER=livekit for calls across networks.
2. Rebuild the application once so the backend includes cloudflared and migration 0034 is applied:

   `docker compose up -d --build`

3. Sign in as admin at http://localhost:8080. Open **Public access**, then **Start public link**. Wait for **running** and the generated HTTPS address. This exposes the application through Cloudflare; only admins can start/stop the managed process. It does not start automatically on page load or application restart.
4. Open the displayed HTTPS address. Sign in as the interviewer and use **Interviews**: select candidates, **Next**, choose date/time, enable **Send invitation email**, then **Schedule** to preview. **Edit email** changes the body template; keep {{candidate_name}} and {{meeting_url}}. Click **Send invitation** to create/reuse rooms and queue the mail.
5. Each candidate receives https://HOST/interviews/SESSION_ID#invite=TOKEN. Opening it exchanges the fragment token through a same-origin POST, removes it from the address bar, and sets a room-only HttpOnly cookie. No candidate account is created or logged into. The candidate can join and consent to transcription; account pages, other interviews, transcript reads and biometric enrollment remain unavailable.
6. Keep this PC, the backend, worker and tunnel running. Stopping/restarting the managed tunnel changes the address; new queued mail uses the current address. Mail waits while managed public access is unavailable. Previously delivered emails cannot be rewritten. For an upcoming sent invitation, **Delivery history > Resend access link** sends a replacement, revoking the old token and guest cookie; the existing three-delivery limit applies.

Compose uses http://frontend:80 as the local tunnel origin and a shared public_links volume for a short-lived URL registry. Native backend runs need cloudflared installed on PATH; QUICK_TUNNEL_ORIGIN defaults to http://localhost:8080. The controller captures only the process it starts, not an existing terminal process. One API process/replica must own the controller. Controlled shutdown stops the child; after a hard native-process kill, check and stop any orphan cloudflared process yourself. Docker removes container processes when the container stops.

The global application_origin() helper in backend/app/core/links.py reads the validated live registry before APPLICATION_BASE_URL, so other backend modules can reuse it. Invitation delivery always creates the exact room path with the latest origin. Only token hashes are stored; delivery-history URLs omit the token. Guest grants expire 24 hours after the scheduled time, while exchanged cookies last up to eight hours. Completion, deletion, schedule/account/contact changes, expiry and replacement invalidate access. Anyone holding the original unspent link can act as that candidate, so treat it as private. Account/password login and its cookie are separate; set SESSION_COOKIE_SECURE=true when operating staff accounts over public HTTPS.

The registry expires within 35 seconds without the API process heartbeat; it reports local process registration, not independently verified Internet reachability. Do the two-network media test above. No actual public tunnel or live SMTP delivery was verified by local automated tests.

### Temporary demo without your own domain

For an interview-only test, you can use a Quick Tunnel instead of step 2's named tunnel. Start the regular application first, then leave this separate command running:

```powershell
docker run --rm --network niyogayna_app cloudflare/cloudflared:2026.10.3 tunnel --no-autoupdate --url http://frontend:80
```

Copy the printed `https://...trycloudflare.com` address into `APPLICATION_BASE_URL`, set `QUICK_TUNNEL_ENABLED=false`, the LiveKit variables and `SESSION_COOKIE_SECURE=true` as above, and recreate backend/worker with regular `docker compose` commands. Use that HTTPS address on both devices. This mode needs no connector token or tunnel overlay. The network name above assumes the default Compose project name `niyogayna`; use the matching network if you changed it. Prefer the managed option to avoid manual URL copying.

The address changes when the tunnel is restarted, invalidating previously emailed links. Quick Tunnels are for testing, lack SSE support and cannot support the full JD streaming experience. Prefer a stable named tunnel for invitations and the complete application.

## Move the deployment or self-host media

On another Docker computer, copy the repository and private configuration and start the same Compose files. Restore database/private-file volumes if you need existing records; a checkout alone contains no application data. The managed tunnel can be started from that installation and the same LiveKit Cloud project can be configured without installing anything on the PC. Stop the old deployment before transferring its data and sending links from the new one. An existing Windows-installed tunnel service is not controlled by Compose; stop it through Windows Services when retiring that connector.

Self-hosting LiveKit is a separate deployment option, not required here. Public self-hosting needs a reachable public server, trusted TLS and exposed media/TURN ports; an HTTP Quick Tunnel cannot provide that alone. See [LiveKit deployment](https://docs.livekit.io/transport/self-hosting/deployment/) and [ports](https://docs.livekit.io/transport/self-hosting/ports-firewall/). LiveKit Cloud remains the portable cross-network path configured by this project.

### Access and remaining checks

LiveKit Cloud receives interview audio/video; Cloudflare proxies the application traffic. Explain this transfer to participants. The application still uses its opaque cookie sessions; only LiveKit media access uses a signed JWT, with a two-minute initial join window and permission to publish camera/microphone and subscribe in one assigned room. No admin/recording/data-publish grants or personal names/emails are included.

Token expiry does not forcibly disconnect an established LiveKit connection. End/delete attempts a server-side room deletion; failure is safely logged and application clients disconnect on completed/deleted/unauthorized session polling. If the LiveKit control API is unavailable, immediate server-side revocation is not guaranteed; close the room from LiveKit's dashboard and inspect cleanup logs. Do not rely on browser behavior alone as immediate revocation of an already issued token.

Credentials and an active tunnel/project are needed to verify actual external reachability. Local automated checks cannot establish two-network media quality or provider availability. Do not describe the deployment as live until step 6 succeeds on your devices.
