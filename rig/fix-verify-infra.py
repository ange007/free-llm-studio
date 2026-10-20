"""Repair oh-verify-infra: addresses from /etc/rig.conf, with today's values as the fallback.

The previous attempt went through several layers of shell quoting and lost characters
(`APPHOST=92.168.1.247`, `MCP=\\http://...`). Written as a file and piped to python instead, so nothing
interprets the dollar signs on the way.
"""
import pathlib
import re

PATH = pathlib.Path('/usr/local/bin/oh-verify-infra')
text = PATH.read_text(encoding='utf-8')

GOOD = """# Addresses belong to the rig, not to this script: read from /etc/rig.conf, with the values below as
# fallbacks so nothing changes here. On another rig it is enough to add the lines to rig.conf.
[ -r /etc/rig.conf ] && . /etc/rig.conf
APPHOST=${APPHOST:-192.168.1.247}
MCP=${SK_MCP_URL:-http://192.168.1.232:8933/mcp}"""

# Витерти все, що лишилось від зіпсованої спроби, і поставити цілий блок.
broken = re.search(
    r'(?:# Адреси стенда[^\n]*\n(?:#[^\n]*\n)*)?\[ -r /etc/rig\.conf \][^\n]*\n'
    r'APPHOST=[^\n]*\nMCP=[^\n]*\n(?:NTFY=\\?http[^\n]*\n)?',
    text,
)

if broken:
    text = text[:broken.start()] + GOOD + '\n' + text[broken.end():]
else:
    plain = re.search(r'APPHOST=[^\n]*\nMCP=[^\n]*\n', text)
    if not plain:
        raise SystemExit('the address block is not where it was')
    text = text[:plain.start()] + GOOD + '\n' + text[plain.end():]

# Той самий підхід для ntfy, який уже мав власний рядок нижче.
text = re.sub(r'^NTFY=http://localhost:8934$',
              'NTFY=${NTFY_URL:-http://localhost:8934}', text, count=1, flags=re.M)

PATH.write_text(text, encoding='utf-8')

for line in text.split('\n')[:14]:
    if line.startswith(('APPHOST=', 'MCP=', 'NTFY=', '[ -r')):
        print(line)
