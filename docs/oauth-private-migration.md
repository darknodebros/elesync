# Upgrading OAuth to 1.24.82

EleSync 1.24.82 binds every OAuth token to one exact MCP address (its
*audience*) and checks redirect addresses more strictly. If you connect a remote
AI client (ChatGPT, Claude, Cursor or any MCP client) to your vault over OAuth,
OAuth stays switched off after the upgrade until you finish step 2 below, and
each client must sign in again (step 4).

Bearer-token and mTLS connections, local `ele onboard` setups, and your stored
memories are not affected.

## What changed

- **`ELESYNC_MCP_RESOURCE` is required.** Without it, discovery returns
  `503`, `/oauth/authorize` and `/oauth/token` return `400` "OAuth is not
  configured on this server", and the MCP server refuses every OAuth token. The
  MCP server logs a warning at startup when OAuth clients exist but the
  variable is missing.
- **Tokens carry an audience.** Access and refresh tokens issued before
  1.24.82 have none, so they are refused. They are not upgraded silently.
- **Stricter redirect addresses.** A redirect must be `https://`, or
  `http://` on a loopback host (`127.0.0.1`, `[::1]` or `localhost`). User
  info and fragments are refused. The token request must use exactly the
  registered address, except that a native app's loopback port may change
  (RFC 8252). Custom app schemes such as `cursor://` are no longer accepted.
- **Project-scoped consent.** Signing in asks you to choose one project and
  provider permissions. The token can reach only what you approved.

## Upgrade steps

1. **Back up the vault.** Copy the vault folder somewhere safe.
2. **Set `ELESYNC_MCP_RESOURCE`** to the public HTTPS address of your MCP
   endpoint, ending in `/mcp`, in the environment of *both* the dashboard
   (`ele web`) and the MCP server (`ele serve --transport http`):

   ```
   # macOS / Linux
   export ELESYNC_MCP_RESOURCE="https://my-machine.example.ts.net:8443/mcp"
   ```

   ```powershell
   # Windows (PowerShell)
   $env:ELESYNC_MCP_RESOURCE = "https://my-machine.example.ts.net:8443/mcp"
   ```

   The value must be exactly what clients type: `https`, a host name, an
   optional port and the path `/mcp`, with no trailing slash, query or spaces.
   The same HTTPS origin must send `/mcp` to the MCP server and the OAuth,
   discovery, login and static paths to the dashboard. The dashboard can proxy
   `/mcp` to an MCP server on loopback; set `ELESYNC_MCP_UPSTREAM_PORT` if that
   server does not listen on port 8000.
3. **Restart both services** with the same configuration. Stop every older
   EleSync process using the vault first: older versions do not take part in
   the new OAuth store lock or audience checks.
4. **Reconnect each client.** Remove and re-add the connector, sign in as the
   vault administrator, and approve a project and its permissions.
5. **Re-register clients with unsafe callbacks.** A client whose registered
   redirect address fails the new checks (a custom scheme, or plain `http` on a
   non-loopback host) must register an `https://` or loopback callback again.

## Keep it private

Keep both services on loopback behind a TLS proxy that only your own devices
can reach (for example a Tailscale tailnet). Do not expose them with Tailscale
Funnel or a public tunnel, restrict the dashboard's allowed host to the one
name you use, and never turn off certificate checks to get past a mismatch.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `503` from `/.well-known/oauth-protected-resource` | `ELESYNC_MCP_RESOURCE` unset, or not an `https://HOST/mcp` URL | Set it (step 2) and restart |
| "OAuth is not configured on this server" | Same, in the dashboard's environment | Set it for `ele web` too |
| "OAuth resource does not match this server" | The client asked for a different address | Make the client use exactly the configured URL |
| A client keeps getting `401` after the upgrade | Its token was issued before 1.24.82 | Reconnect the client (step 4) |
| Sign-in fails with a redirect error | The registered callback fails the new checks | Re-register it (step 5) |

If you change the public address later, update `ELESYNC_MCP_RESOURCE` on both
services and reconnect every client: tokens are valid only for the exact
address they were issued for.
