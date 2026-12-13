---
category: Hardware & Printers
owner: Field Support
last_updated: 2026-08-30
access_level: employee
---
# Office & Warehouse Printer Troubleshooting

## Adding a Network Printer
- Windows: Settings → Bluetooth & Devices → Printers & Scanners → Add device → search by floor code (e.g. `HQ-3F-COLOR`).
- macOS: System Settings → Printers & Scanners → Add Printer → IP tab using the printer sticker hostname.

## Zebra Label Printer Offline (Stores/Warehouses)
- Red blinking LED indicates either label roll jam, open cover, or lost Ethernet link.
- Power-cycle for 15 seconds while holding the **Feed** button until it prints a self-test label.
- If still offline after reboot, create a **high/critical** ticket with the printer ID (e.g. `ZP-04`) and aisle location.
