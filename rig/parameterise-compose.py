"""Take our addresses and paths out of the compose files, into variables.

Measured on 2026-09-05 in the live stacks:

    agent-canvas/compose.yaml   /mnt/mega:/workspace, /mnt/mega:/projects,
                                /opt/data/cloud/mega/Domains:/opt/data/cloud/mega/Domains
    studio-bridge/compose.yaml    SK_MCP_URL=http://192.168.1.232:8933/mcp

That is exactly what somebody else's rig does not have. The values stay the same — they move into the
`.env` next to the stack, which docker compose reads by itself. So nothing changes for us (verified with
`docker compose config`), while the file becomes usable for a reader.

Re-measured 2026-09-13 (`rig-host-29-a-fresh-rig-inherits-this-rigs-addresses.md`), on a real fresh LXC
(122) built from this rig's own mirror: `searxng/compose.yaml` and `ntfy/compose.yaml` carry this rig's
own address the same way `studio-bridge/compose.yaml` used to, and a fresh install inherits it unchanged.
Same fix, same shape — two more RULES lines, not a new mechanism.

Run it on the canvas host. It restarts nothing: editing compose without an `up` affects nothing.
"""
import pathlib
import re
import subprocess

STACKS = pathlib.Path('/opt/stacks')

# (stack, what to replace, what with, the variable, the default value for .env)
RULES = [
    ('agent-canvas', '/opt/data/cloud/mega/Domains', '${PROJECTS_ROOT}', 'PROJECTS_ROOT', '/opt/data/cloud/mega/Domains'),
    ('agent-canvas', '/mnt/mega', '${WORKSPACE_ROOT}', 'WORKSPACE_ROOT', '/mnt/mega'),
    ('studio-bridge', 'http://192.168.1.232:8933/mcp', '${SK_MCP_URL}', 'SK_MCP_URL', 'http://192.168.1.232:8933/mcp'),
    ('searxng', 'http://192.168.1.232:8936/', '${SEARXNG_BASE_URL:-http://localhost:8936/}',
     'SEARXNG_BASE_URL', 'http://192.168.1.232:8936/'),
    ('ntfy', 'http://192.168.1.232:8934', '${NTFY_BASE_URL:-http://localhost:8934}',
     'NTFY_BASE_URL', 'http://192.168.1.232:8934'),
]

for stack, old, new, var, default in RULES:
    compose = STACKS / stack / 'compose.yaml'
    env = STACKS / stack / '.env'

    if not compose.exists():
        print(f'{stack}: no compose file, skipped')
        continue

    text = compose.read_text(encoding='utf-8')

    # Comments are left as they are: they hold explanations, not values, and a placeholder inside an
    # explanation reads worse than the real thing.
    lines = []
    changed = 0
    for line in text.split('\n'):
        if old in line and not line.lstrip().startswith('#'):
            line = line.replace(old, new)
            changed += 1
        lines.append(line)

    if changed:
        compose.write_text('\n'.join(lines), encoding='utf-8')

    body = env.read_text(encoding='utf-8') if env.exists() else ''
    if f'{var}=' not in body:
        env.write_text(body.rstrip('\n') + f'\n{var}={default}\n', encoding='utf-8')
        env.chmod(0o600)
        print(f'{stack}: {var}={default} -> .env, lines replaced: {changed}')
    else:
        print(f'{stack}: {var} already in .env, lines replaced: {changed}')

# The check that nothing changed for us: the expanded config must contain the same paths.
for stack in ('agent-canvas', 'studio-bridge', 'searxng', 'ntfy'):
    result = subprocess.run(['docker', 'compose', 'config'], cwd=STACKS / stack,
                            capture_output=True, text=True)
    if result.returncode:
        print(f'{stack}: docker compose config FAILED: {result.stderr.strip()[:200]}')
        continue
    out = result.stdout
    for probe in ('/mnt/mega', '192.168.1.232'):
        print(f'{stack}: {probe} in the expanded config:', 'yes' if probe in out else 'NO')
