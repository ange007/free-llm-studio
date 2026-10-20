# Docker Address Pools Investigation — VM 105

**Date:** 2026-10-13  
**Environment:** VM 105 (192.168.1.247), apphost  
**Investigation Type:** Read-only diagnostics  

## Current State

### Network Count and Headroom

| Metric | Value |
|--------|-------|
| Total networks | 23 |
| Built-in networks | 3 (bridge, host, none) |
| User-defined networks | 20 |
| Old pool limit | 31 user networks |
| Headroom remaining | +11 networks |
| Status | **SAFE — well below 31-network ceiling** |

The system is currently operating safely with 11 networks of headroom before hitting the original limit.

### daemon.json Configuration

```json
{
  "storage-driver": "overlay2",
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "10m",
    "max-file": "3"
  },
  "default-address-pools": [
    {
      "base": "10.200.0.0/16",
      "size": 24
    }
  ]
}
```

**Status:** `default-address-pools` is **ALREADY CONFIGURED**. The fix described in the task acceptance criteria has been applied.

### Docker Daemon Validation

```
Default Address Pools:
  Base: 10.200.0.0/16, Size: 24
```

The daemon is correctly reading and enforcing the 10.200.0.0/16 pool with /24 subnets.

### Network IP Allocation by Source

#### New Pool (10.200.0.0/16 with /24 subnets)
- `10.200.0.1/24` - Docker default gateway
- `10.200.1.1/24` - 1 stack
- `10.200.2.1/24` - 1 stack
- **Total: 3 networks allocated** in the new pool

#### Old Pools Still in Use (pre-fix legacy networks)
- **172.18–172.31.0.0/16 range:** 14 network bridges (172.18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31)
- **192.168.x.0/20 ranges:** 3 network bridges (192.168.16.1, 192.168.32.1, 192.168.96.1)
- **LAN (host only, not Docker):** 192.168.1.247/24

#### Built-in (Non-Removable)
- `bridge` (0 containers)
- `host` (0 containers)
- `none` (0 containers)

**Conclusion:** The old pool ranges (172.x and 192.168.x) still exist because their stacks have not been recreated since the daemon.json change. New networks now allocate from 10.200.0.0/16.

### Active Networks and Container Attachment

Networks **in use** (have attached containers):
- `kontrl_kontrl`: 7 containers (app stack)
- `proxy`: 6 containers (shared proxy)
- `vicus_vicus`: 7 containers (app stack)
- `proxmox-mcp-http_default`: 2 containers
- `pie-js-demo_default`, `pie-js-pv-85b26495_default`, `serverkit_serverkit_network`, `postgresql_default`, `server-mcp_default`, `foundation_default`, `lampac_default`, `dockge_default`: 1 container each

**Total in-use networks:** 14 (out of 20 user networks)

### Orphaned Networks (No Attached Containers)

| Network Name | Pool | Reason | Removable |
|--------------|------|--------|-----------|
| `dnsmasq_default` | 192.168.x | Unused stack | ✓ Yes |
| `node-kit_default` | 172.x | Unused stack | ✓ Yes |
| `poster-gen-demo_default` | 172.x | Test/demo only | ✓ Yes |
| `poster-gen-test_default` | 172.x | Test/demo only | ✓ Yes |
| `vue-block-builder_default` | 172.x | Test/demo only | ✓ Yes |
| `vue-edit-form-inputs_default` | 172.x | Test/demo only | ✓ Yes |
| `zz-unpin-test_default` | 172.x | Cleanup tag prefix | ✓ Yes |

**Total orphaned user networks:** 6  
**Total built-ins (cannot remove):** 3 (bridge, host, none)

Removing all 6 orphaned networks would free 6 pool slots from the old ranges, leaving 17 user networks active.

## Detailed Analysis

### 1. Has the Address Pool Fix Already Been Applied?

**YES.** The task acceptance criteria required:
- `default-address-pools` entry in daemon.json ✓
- Base 10.200.0.0/16 with /24 subnets ✓
- Docker daemon running with the config ✓
- New networks allocated from 10.200.x.0/24 ✓

All criteria are met. The fix has been completed and is in production.

### 2. Address Pool Collision Check

| Range | LAN Conflict | Existing Routes | In Use |
|-------|--------------|-----------------|--------|
| 10.200.0.0/16 | No (LAN is 192.168.1.0/24) | No routes to 10.x | **3 networks active** |
| 172.16.0.0/12 | No | Contains old pools 172.18-31 | **14 networks legacy** |
| 192.168.0.0/16 | No (LAN is 192.168.1.0/24, pools use 192.168.16+) | Partial overlap with Docker legacy ranges | **3 networks legacy** |

**No collisions detected.** The 10.200.0.0/16 pool is clean and does not conflict with the LAN (192.168.1.0/24) or any routing.

### 3. Does the Docker Daemon Restart?

**The daemon.json change is ALREADY APPLIED.** Therefore, NO restart is needed now. However, for reference:

- **If a new pool configuration were applied**, a `systemctl restart docker` would be required.
- **Impact on 105:** All containers would briefly restart (live-restore is not enabled).
- **Services affected:** kontrl, vicus, poster-gen-demo, pie-js-demo, serverkit, and all preview stacks.
- **Mitigation:** Restart during quiet windows when stack-update is idle and no previews are building.

### 4. Would Removing Only Orphaned Networks Buy Enough Room?

**Current state:** 20 user networks, 11 slots to the 31-network ceiling.

**If 6 orphaned networks are pruned:** 14 user networks remain, 17 slots to the ceiling.

**Assessment:** Yes, orphan removal buys 6 additional slots. However, since the system is already safely below the limit and the new 10.200.0.0/16 pool allows 256 networks, a restart is not urgent. Orphan removal is a low-risk hygiene task that can be done without any service restart.

```bash
# Orphaned networks removable via docker network rm:
docker network rm dnsmasq_default node-kit_default \
  poster-gen-demo_default poster-gen-test_default \
  vue-block-builder_default vue-edit-form-inputs_default \
  zz-unpin-test_default
```

**Note:** The built-in networks (bridge, host, none) cannot and should not be removed.

## Recommended Actions

1. **No immediate action required** on the daemon.json — the fix is already in production and working correctly.

2. **Optional hygiene task:** Remove the 6 orphaned networks at any time (no restart needed):
   - Low risk: only affects unused stacks
   - Frees 6 pool slots from the old ranges
   - Cleans up stale infrastructure

3. **Long-term:** As stacks are recreated or updated, they will naturally migrate from old 172.x and 192.168.x ranges to the new 10.200.x.0/24 subnets, gradually shifting the load to the high-capacity pool.

4. **Monitoring:** The 10.200.0.0/16 pool can accommodate 256 /24 subnets, so the new limit is effectively 256 concurrent networks — a 10× improvement over the original 31-network ceiling.

## Summary

- **Status:** The fix is complete and operational.
- **Network count:** 20 user networks, safely below the 31-ceiling by 11 networks.
- **Address pool:** 10.200.0.0/16 with /24 subnets, correctly configured and active.
- **Orphaned networks:** 6 unused networks can be safely pruned without a restart.
- **Collision risk:** None detected; the new pool does not conflict with the LAN or routing.
- **Next action:** Orthogonal to this investigation — either accept the current state or schedule an optional cleanup of orphaned networks.
