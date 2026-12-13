---
category: Security & MFA
owner: IT Security
last_updated: 2026-10-20
access_level: employee
---
# Multi-Factor Authentication (MFA) Guide

## Supported Factors
- **Okta Verify** push notification (recommended).
- Hardware **FIDO2 / YubiKey** security key for privileged accounts.
- Time-based OTP (authenticator app) as backup.

## Golden Security Rule
**Can IT support ever ask for my MFA code?**
**NO.** NovaRetail IT support and security teams will **never** ask for your password, OTP, or MFA push approval over phone, chat, or email. If someone asks, deny the prompt and report it immediately to `security@novaretail.com`.

## New Phone Setup
1. Keep your old device handy to approve the enrollment login.
2. Open `https://myaccount.novaretail.internal` → Security Methods → Add Okta Verify.
3. If your old phone is lost, request a temporary reset ticket from IT Service Desk.
