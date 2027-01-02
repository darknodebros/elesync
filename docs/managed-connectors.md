# ChatGPT and Claude remote login

## Desktop installer

The application includes the Python runtime, OAuth gateway and MCP server. You do not need a separate Python installation or a second local process to manage manually.

1. Open EleSync, unlock the encrypted owner vault and sign in locally. Enable access for the intended project and provider.
2. In development builds with **Start with Tailscale Funnel**, sign in to a Funnel-enabled Tailscale installation, open **AI collaborators**, choose ChatGPT or Claude and confirm public access. EleSync detects the hostname and requests a temporary HTTPS route to the restricted gateway. Existing routes block automatic setup. Keep EleSync open and continue at step 4.

   For manual routing, open **AI collaborators**, choose ChatGPT or Claude, and enter your HTTPS hostname. Select **Start connector**. Both providers use the same local gateway. Keep EleSync running.
3. Route HTTPS port 443 to 127.0.0.1 port 18081 using your HTTPS proxy or tunnel. Preserve the hostname. Keep the dashboard and MCP port 18000 private. Starting the workers alone does not publish an internet endpoint.
4. Copy the displayed URL into each provider's custom OAuth connector settings. Check the return origin, selected project and provider before approving.
5. Use **Stop connector** to close both workers. Reopen the connector after closing the desktop process. Revoke project access separately to invalidate existing grants.

### Desktop shutdown checks

EleSync monitors both workers and the foreground Funnel process. If one exits,
EleSync stops the rest. A separate process watches for desktop exit and closes
the foreground tunnel. **Stop connector** also checks Tailscale for remaining
routes. If EleSync cannot confirm removal, inspect Tailscale before reusing
port 18081. EleSync never resets other routes.

For a Linux check without exposing a public endpoint, run
`PYTHONPATH=. python scripts/qualify_desktop_funnel.py` from the source tree
with the application dependencies installed and ports 18000 and 18081 free.
The check uses a temporary encrypted vault and a simulated Tailscale executable.
It exercises normal shutdown, worker failures, tunnel exit and abrupt desktop exit.
An actual public route and provider approvals require separate verification.

## Optional CLI supervisor

Run as the owner with a DNS name you control.

    ele --vault ~/EleSyncVault connect start --allowed-host vault.example.org

The foreground supervisor opens one encrypted vault. For a fresh vault complete owner setup, save the recovery key offline, confirm it and unlock. Keep the terminal open. Passwords are passed to workers through private pipes. The supervisor retains the password in memory to restart workers.

1. Forward HTTPS port 443 to the restricted gateway on 127.0.0.1 port 18081. Preserve the hostname. Keep dashboard port 18080 and MCP port 18000 private.
2. Open http://127.0.0.1:18080 and sign in with the owner account. Grant each provider access to the intended project. Start with read access.
3. In Connect, select ChatGPT or Claude and choose **Show OAuth setup**. Copy the HTTPS address ending in /mcp into the provider's custom connector settings and choose OAuth.
4. Sign in to EleSync on the gateway. Check the return origin, project, provider and permissions before approving. Repeat for the other provider.
5. Verify the project list from each client. Revoking a provider invalidates its access and refresh tokens. After restoring permissions, reconnect and approve a fresh grant.

With a matching Tailscale DNS name and operator permissions, the optional --funnel flag requests a public HTTPS route. Existing Serve configuration blocks this option. Do not start EleSync as root. An externally managed tunnel runs independently.

Ctrl+C stops managed services. Failed startup, a managed tunnel exit or more than three worker exits stop the group. Reboot requires a fresh unlock. The gateway logs UTC response statuses for MCP. Recall audit records include counts and up to 50 short hexadecimal memory IDs. Provider attribution identifies the approved grant, not a human author.
