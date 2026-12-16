# GiftBro: free deployment on Cloudflare

The website runs on a Cloudflare Worker (free plan). The API runs on your own computer and is reached through a free Cloudflare quick tunnel.
Cost: none. Limits: the API is online only while this computer is on and the script is running, and the tunnel address changes each time the script starts.

## One-time setup

1. Install the tunnel tool: `winget install --id Cloudflare.cloudflared`
2. Copy `deploy/api.production.env.example` to `deploy/api.production.env` and fill in the secrets (see the checklist in `docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md`, section 2).
3. In the Cloudflare dashboard: Workers & Pages, Create, import the GitHub repository, root directory `frontend`.
   * Build command: `npx opennextjs-cloudflare build`
   * Deploy command: `npx wrangler deploy`
4. In the Worker's Settings, Variables and Secrets, add:
   * `GIFTBRO_API_KEY` (secret): same value as `GIFTBRO_API_KEYS` in the API env file
   * `GIFTBRO_SESSION_SECRET` (secret): same value as in the API env file
   * `GIFTBRO_API_URL` (variable): the tunnel address printed by the script

## Each time you start

1. Run `.\deploy\start-giftbro-api.ps1`.
2. Copy the `https://...trycloudflare.com` address it prints.
3. Update `GIFTBRO_API_URL` in the Worker's variables and save.

## Known limits

* Client addresses are not configured, so per-address limits are off; only the service-wide ceilings apply (checklist section 4). Keep sign-up closed or invite-only.
* Restarting the API loses open chats and resets limit counters.
* Back up `giftbro_accounts.db` and keep the backup key off this computer.
