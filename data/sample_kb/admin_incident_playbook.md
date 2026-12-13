---
category: Security & MFA
owner: CISO Office
last_updated: 2026-11-05
access_level: admin
---
# Incident Response Playbook (Admin Only - Restricted)

> **CONFIDENTIAL — ACL: `admin` only.** Employees must not retrieve or view this document.

## Severity-1 Containment Steps
1. Isolate compromised endpoint in CrowdStrike Falcon within 15 minutes of alert triage.
2. Revoke active Okta SSO sessions and rotate affected service account API keys.
3. Preserve volatile memory snapshot and export SIEM logs to the immutable forensics bucket.
4. Notify CISO, Legal, and VP Engineering on the out-of-band bridge line.
5. File post-incident root-cause analysis within 48 hours of containment.
