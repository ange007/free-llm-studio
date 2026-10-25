---
id: rig-apphost-2026-10-25-a-packs-superseded-image-waits-two-days-on-a-full-disk
project: free-llm-studio
source: operator
severity: minor
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "2026-10-25 16:45, VM 105 (`docker system df -v`, read-only): rig-flutter344:14455fae1e7b 1.6 GB (the installed tag) and rig-flutter344:627797353abd 1.48 GB (the tag before 107e5065 changed the Dockerfile), 1.12 GB of it unique; 17 GB free against the 15 GB floor (DISK_GC_MIN_FREE_GB)."
  - "rig-apphost-gc removes an unused image no installed pack names only when it is older than 2 days (OPERATOR.md, 'The GC'); a pack's previous tag is such an image from the moment its new tag is built, so every Dockerfile change of a big pack holds its old image for two days."
  - "Toolchain packs s7 moves php83's tag once (rig-php83:763c3c052138 -> rig-php83:4057690fe32e, composer pinned): the next ship leaves 703 MB the same way (170 MB unique)."
acceptance: "A `rig-<pack>:<tag>` image whose pack is installed with another current tag and that no container uses is removed on the next rig-apphost-gc run, not after two days (the 2-day rule stays for images no pack names); a test of plan_images with a superseded flutter344 tag; measured once on 105 after the s7 ship (free space before and after the hourly run)."
generated_by: operator
proposed_on: 2026-10-25
---

# A pack's superseded image waits two days on a full disk

A toolchain pack's image tag is the md5 of what it is built from, so every Dockerfile change makes a new tag and leaves the old one. The GC
keeps any unused image younger than two days, and the old tag of a pack is exactly that right after a ship. On VM 105 the old flutter344
tag held 1.12 GB of a disk that has about 2 GB above its floor. A superseded tag of an installed pack is known garbage the moment the new
tag exists: remove it on the next run.
