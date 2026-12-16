# Security Policy

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's **Report a vulnerability** button
(Security tab, private vulnerability reporting) so we get a private fork and a
draft advisory.

## Design stance

- Untrusted text and files are treated as hostile. Paths are confined to a working
  directory and checked against a suffix allow-list.
- ffmpeg is called with list arguments (no shell), `-protocol_whitelist file`, and a
  timeout. Untrusted URLs are never handed to ffmpeg.
- Run rendering in a container, ideally with gVisor, with no network and CPU, memory and
  time limits.
- Releases ship a CycloneDX SBOM, build provenance attestations and Sigstore signatures.
- Cloud voices (tokenreel.cloud_tts) are off by default. When chosen, only spoken scene
  text leaves the machine, over https to a fixed provider endpoint. API keys come from the
  environment, travel only in headers and are never logged; redirects are refused so a key
  is never replayed to another host; requests have timeouts and response size caps.
- Telemetry is off by default. See TELEMETRY.md.
