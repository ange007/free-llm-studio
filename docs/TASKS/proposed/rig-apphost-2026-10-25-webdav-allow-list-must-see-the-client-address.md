---
id: rig-apphost-2026-10-25-webdav-allow-list-must-see-the-client-address
project: free-llm-studio
source: operator
severity: minor
priority: P3
estimate_h: 1
depends_on: []
evidence:
  - "v2 s10 (2026-10-25): the projects' WebDAV route is `sk-traefik-route.py secure files 8080 webdav <LAN>`: TLS entry point only, an ipAllowList middleware with this host's LAN as the only source range."
  - "Traefik runs in docker with published :443; whether it sees the client's own address (iptables DNAT) or the docker gateway (userland proxy) was not measured: a live enable was outside the v2 brief. If it sees the gateway, every LAN client gets 403."
acceptance: "After the first `access enable` with WebDAV: a request from a LAN machine to https://files.local/ answers 401 (asks for the password), traefik's access log shows the LAN address; if it shows the docker gateway, the allow-list takes the address traefik does see from data (the route writer reads it), with a test."
generated_by: operator
proposed_on: 2026-10-25
---

# The WebDAV route's allow-list must see the client's address

Measure on the first live enable: `curl -k -o /dev/null -w '%{http_code}' https://files.local/` from the owner's PC must be 401, not 403.
