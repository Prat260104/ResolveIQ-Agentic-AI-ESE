---
category: VPN & Network
owner: Network Ops
last_updated: 2026-10-12
access_level: employee
---
# VPN & Remote Access Guide

## Connecting from Home
1. Open the **GlobalProtect** client from your system tray or Applications folder.
2. Enter portal address: `vpn.novaretail.internal`.
3. Sign in with your corporate email and SSO password.
4. Approve the **Okta Verify MFA push** on your registered mobile device.
5. Wait until the shield icon turns green and shows **Connected**.

## Troubleshooting Disconnects
- If GlobalProtect disconnects every 10 minutes on macOS, switch the network protocol to **SSL only** under Settings → General.
- Disable local IPv6 temporarily if connecting over older home routers.
- Never use personal VPN extensions alongside the corporate VPN.
