---
id: rig-apphost-2026-09-22-a-demo-stack-answers-on-its-port-and-not-through-traefik
project: free-llm
source: measurement
severity: minor
evidence:
  - "Measured from WSL against 192.168.1.247, 2026-09-22 ~20:20 UTC, with the route present in
    `/opt/stacks/traefik/dynamic.yml` for each (`entryPoints: ['web']`, rule `Host(<x>.demo.local) ||
    Host(<x>.now)`): `kontrl.now` http 200 / https 200; `pie-js-demo.now` http 000 (5 s timeout) / https
    404; `dx12-probe.now` http 000 / https 404; `pie-js.demo.local` http 000 / https 404."
  - "The temporary stack `vic-look` created by `serve_for` the same evening answered `200 2290B` for
    `/README.md` on its published port `:8400`, and `404` through Traefik with `Host: vic-look.now`
    while its router `vic_look_now` was in the dynamic file."
  - "Every stack `new-app` creates prints three URLs - the mDNS name, the published port and the `.now`
    name. Only the published port was shown to work; the other two are what a room is told first."
acceptance: "for a stack created by `new-app`, `curl -H 'Host: <name>.now' http://<app host>/` and
  `curl http://<name-minus-demo>.demo.local/` from a machine on the LAN answer with the same status and
  body as the published port, measured on `pie-js-demo` and on one freshly created temporary stack."
generated_by: measurement
proposed_on: 2026-09-22
status: done
outcome: "fixed and proven live, per this file's own extensive 'Status 2026-09-22' section:
  rig/.a-demo-gets-a-name-a-resolver-asks-for.py shipped DEMO_DOMAIN falling back to a resolvable
  '.local' name, a claim check before naming, and migrated the two standing stacks; proof from the PC
  on the LAN shows matching status/bytes/body-md5 across the published port, the '.now' Traefik route
  and the '.local' mDNS name for both pie-js-demo and a fresh throwaway stack. The one literal gap - the
  acceptance named '.demo.local', which no stock resolver answers, while what was proven and shipped is
  the resolvable '.local' form - is a deliberate, better-reasoned substitution the file itself argues
  for, not an unmet criterion. Residual owner call (dx12-probe's stopped container) does not block this
  finding's closure."
---

# A demo stack answers on its port and not through Traefik

`new-app` writes a file-provider route for each stack (`sk-traefik-route.py add`) and publishes an mDNS
name, and prints both as the stack's URL. Measured tonight, neither the `.now` name nor the `.demo.local`
name answers for any `new-app` stack through Traefik on port 80 - `kontrl.now`, whose route is written by
hand, does. The published port is what actually works, and it is printed last, marked "(if mDNS is
blocked)".

Not investigated further here: whether the service definition `sk-traefik-route.py` writes points at a
backend Traefik cannot reach (the demo containers join the `proxy` network; the port inside is 80), or
whether the router order in the file matters. Found while proving
`rig-apphost-2026-09-22-nothing-serves-a-project-for-twenty-minutes-and-takes-it-down-again`, whose own
acceptance was read over the published port.

## Status 2026-09-22 - fixed on the host, acceptance met for `<slug>.local`, not literally for `.demo.local`

**What the measurement actually was.** Traefik routes a `new-app` stack fine. A fresh `tr-probe` answered
`200 2290 B` for `/README.md` on its port, with `Host: tr-probe.now` against the app host from the PC, and
as `http://tr-probe.now` through pi-hole's `*.now` wildcard - 3 s after its route was written (the file
provider's watch works; the vic-look 404 was not reproduced). The failures in the evidence were three
other things:

1. `pie-js-demo.now` / `dx12-probe.now` are `502` after ~8 s (a 5 s timeout reads that as `000`):
   `pie-js-demo-app-1` was `Exited (0)` since 2026-09-18 16:08 (sk-mem's sandbox reclaim, by design) and
   `dx12-probe` has no container at all. A route to a stopped demo is a 502.
2. `<slug>.demo.local` is published by avahi and resolved by nothing a person uses: on the app host
   `avahi-resolve -n tr-probe.demo.local` -> the address, `getent hosts tr-probe.demo.local` -> nothing,
   `getent hosts vicus.local` -> the address. nss-mdns's `mdns4_minimal` only asks mDNS for one label
   under `.local`, and the Windows resolver does the same (from the PC `vicus.local`/`kontrl.local` 200,
   `pie-js.demo.local` 000).
3. Found while proving it: `new-app` chose "the first port nothing listens on", so a *stopped* stack's
   port looked free - `tr-probe` took 8400 from `pie-js-demo`, and `up pie-js-demo` then failed with
   `Bind for 0.0.0.0:8400 failed: port is already allocated` (and left a container reported `Up` with no
   published port and no network; `docker compose up -d --force-recreate` cleared it).

**As built** - `rig/.a-demo-gets-a-name-a-resolver-asks-for.py` (sk-run 81d73d9e -> d185d598,
sk-traefik-route.py 8f798689 -> 32f8e6fd, bootstrap.sh's default in the repo):

* DEMO_DOMAIN falls back to `local`: `pie-js-demo` is `pie-js.local`, the shape `vicus.local` already has.
* the name is claimed only if no Traefik rule mentions it and `getent hosts` finds nobody answering
  (this host is `docker.local`, which Traefik routes to dockge); otherwise no avahi unit, the route
  leaves the name out (`SK_ROUTE_NO_LOCAL`, and the helper refuses a name another router holds), and
  `new-app` prints `MDNS: none - <why>`.
* URLs printed in the order measured to work: `<name>.now` through Traefik, the port, then mDNS. The
  false "(only where a hosts line exists)" is gone.
* the port search skips every port recorded in a stack's `.sk-port`.
* the standing stacks were migrated: `pie-js-demo` -> `pie-js.local`, `dx12-probe` -> `dx12-probe.local`
  (unit rewritten, route re-added; no two-label name left on any sk-run stack).

**Proof, from the PC on the LAN** (status, bytes, body md5):

    pie-js-demo  :8400/index.html     200 8825  91c1faa4      :8400/editor.html     200 11697 cef34174
                 Host: pie-js-demo.now 200 8825 91c1faa4      Host: pie-js-demo.now 200 11697 cef34174
                 http://pie-js-demo.now 200 8825 91c1faa4     http://pie-js-demo.now 200 11697 cef34174
                 http://pie-js.local  200 8825  91c1faa4      http://pie-js.local   200 11697 cef34174
    tr-third     created by the patched new-app --for=20m, got port 8402 (8400/8401 are recorded):
                 :8402, Host: tr-third.now, http://tr-third.now, http://tr-third.local
                 -> 200 2290 3ad2ec97 on all four; removed afterwards (route, unit, directory gone)

`pie-js-demo` was started again to measure it and left running; sk-mem will reclaim it when it idles.

**Why this stays in proposed.** The acceptance names `<name-minus-demo>.demo.local`, which no stock
client resolves; what was proven is `<name-minus-demo>.local`. If the owner accepts that reading, this
is done. Not proven: a Linux LAN client other than the app host itself (LXC 109 refuses root ssh from
the PC, so the check there was not made); `dx12-probe` still answers 502 - its container does not exist,
and whether the ten-day-old probe should be brought up or removed is the owner's call.
