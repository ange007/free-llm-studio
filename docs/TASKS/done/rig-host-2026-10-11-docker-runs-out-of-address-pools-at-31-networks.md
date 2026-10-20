---
id: rig-host-2026-10-11-docker-runs-out-of-address-pools-at-31-networks
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "2026-10-11, VM 105 (192.168.1.247): creating the network of a room's preview stack (`pie-js-pv-9be65e1d_default`)
    failed with docker's \"all predefined address pools have been fully subnetted\". `docker network ls` listed 32 networks:
    12 of them preview stacks of pie-js rooms, 7 of those for rooms that no longer exist and still running a container each
    (torn down by hand with `docker compose -p pie-js-pv-<cid8> down --remove-orphans`)."
  - "`/etc/docker/daemon.json` sets only `storage-driver`, `log-driver` and `log-opts`: no `default-address-pools`, so docker uses
    its built-in pools - 172.17.0.0/16 .. 172.31.0.0/16 as /16 (15 networks) and 192.168.0.0/16 as /20 (16 networks). That is
    31 user networks, then the error. A room preview stack, a project's demo, a test stack and every app stack each take one
    whole /16 or /20 for what is a handful of containers."
  - "`docker network inspect` on the live host after the clean-up: 25 networks, the first fifteen are 172.17-31.0.0/16, the rest
    192.168.16.0/20 .. 192.168.224.0/20; the host's own LAN is 192.168.1.0/24 (`ip -4 route`), nothing is routed in 10.0.0.0/8."
  - "The cause of the leak is fixed in the repository (`sk-run` removes containers and networks by compose project label when
    `compose down` fails, the `expire` sweep removes preview leftovers with no stack directory, `room-preview-gc` and the card tick
    take previews down with their room, `PREVIEW_MAX` caps them). That keeps the count down; it does not raise the ceiling of 31."
acceptance: "`/etc/docker/daemon.json` on VM 105 carries `\"default-address-pools\": [{\"base\": \"10.200.0.0/16\", \"size\": 24}]`
  (256 networks of 254 addresses; a base nothing on this LAN routes - recheck `ip -4 route` first), docker is restarted, every
  app stack is up again and answers through Traefik (kontrl, vicus, poster-gen-demo, pie-js-demo, serverkit), and a new compose
  stack's network is made from 10.200.x.0/24: `docker network inspect <new>_default --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}'`.
  Existing networks keep their old subnets until their stack is recreated; nothing else is touched."
generated_by: measurement
proposed_on: 2026-10-11
owner_decision: ""
---

Needs the owner's approval before it is done: a change to `default-address-pools` only takes effect after the docker daemon
restarts, and that restarts every container on VM 105, kontrl and vicus included (`live-restore` is not enabled there, so the
live sites are down for the restart). Do it in a quiet window, after `stack-update` has nothing running and with no preview
being built.

Steps once approved: back up `/etc/docker/daemon.json`; add the key beside the existing ones; `dockerd --validate` (or
`python3 -m json.tool`) on the file; `systemctl restart docker`; start the stacks that have no restart policy
(`sk-run up <app>` for the demos); check each route. If a stack fails because it pinned a subnet in its own compose file, that
is the stack's declaration and stays as it is.

Why /24 and 10.200.0.0/16: a stack here is two to five containers; a /24 holds 254. 256 networks is eight times today's
ceiling. A 10.x base is used because 172.16.0.0/12 and 192.168.0.0/16 are where the existing pools and the LAN live.
