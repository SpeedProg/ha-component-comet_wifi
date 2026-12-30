# Security Policy

## Reporting a Vulnerability

Please do not open a public issue for security problems. Use **Security > Report a vulnerability** in the GitHub repository, or write to <constantin.wenger@googlemail.com>.

Only the latest release receives security fixes.

## Keep Your Device Data Private

Before you attach logs, captures or screenshots to an issue, remove:

- the MQTT username (8 hex characters, second part of every topic) and password
- MAC addresses, including the value of register `BA`
- IP addresses, Wi-Fi name and Wi-Fi password
- provisioning payloads (TCP port 1233), which contain the Wi-Fi and MQTT credentials in readable form

If you published credentials by accident, provision the thermostat again with new ones. Deleting the post is not enough.
