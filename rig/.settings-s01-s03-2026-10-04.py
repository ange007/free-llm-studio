#!/usr/bin/env python3
"""Install the settings registry, its one store, and the first three settings (2026-10-04) - the files on the three hosts,
and the migration of today's values into the store.

    --host devtools      LXC 109: review-server, rig-autodispatch, rig-notify, the new rig-setting, the panel's settings.html,
                         now.html and panel.css, the canvas hook deny-npm-install.py, the oh-telegram and agent-canvas compose
                         files; and the migration (below)
    --host gateway       LXC 104: rig-notify
    --host hypervisor    serv1: rig-notify and litellm-usage-push

What changes: one registry (`rigcore.common.settings`) and one store, `/var/lib/rig/settings.json`, replace
/etc/rig-autodispatch.conf, the panel's settings.json and project-policy.json with their mirrors, and the three copies of the
room limit (autodispatch 2, the bridge's compose line 4, the dashboard's 2). The store's directory is mounted read-only into
oh-telegram (as /rig) and agent-canvas; litellm-usage-push carries the store to the other hosts' rig-notify.

The migration (devtools only; a store that already exists is left alone - the panel may have written to it):
  * dispatch.mode      from /etc/rig-autodispatch.conf, parsed as rig-autodispatch parsed it (the first word that is not a
                       comment; a missing, empty or unknown word is dry)
  * rooms.max_running  the value in force: autodispatch's 2 (AUTODISPATCH_MAX_ACTIVE, from its unit, else its default) and the
                       bridge's compose 4 (MAX_ACTIVE_TASKS) were two limits for two kinds of start; one value now, and the
                       lower of the two is the one a machine could never exceed. A Telegram /task that the bridge took at 3
                       or 4 rooms is queued at 2 until the owner raises it on /settings. The output says both numbers.
  * every other key    from /var/lib/review-server/settings.json, those the registry knows and accepts (the rest are named
                       as dropped, never printed); /var/lib/review-server/project-policy.json becomes `projects`
  The old files are left where they are (nothing reads them any more; delete them after one release). The conf file is moved to
  `<it>.bak-<slug>`: one source only.

Install order and what restarts are in the task's report; this script only writes. rigcore goes FIRST, by
`devtools-stacks/rig-core/install --ref <sha>`: rig-autodispatch, review-server, rig-setting and the migration import it.

A file is replaced only when its md5 is exactly the one live now (origin/main d2753a9); the md5 of the target means "already
installed"; anything else is drift and nothing at all is written. A change travels as anchored hunks applied to the live text (an
anchor found other than once is drift too), and the result must have the repo's md5. A `.bak-<slug>` copy is kept beside each file.

    python3 .settings-s01-s03-2026-10-04.py --host devtools            check, change nothing (exit 1 on drift)
    python3 .settings-s01-s03-2026-10-04.py --host devtools --apply    write
    python3 .settings-s01-s03-2026-10-04.py --host devtools --rollback restore the backups (a file changed since is left alone)
    --root DIR                  prefix every live path (tests)
    --rigcore DIR               where `rigcore` is importable from (default /usr/local/lib/free-llm)
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time

SLUG = "settings-s01-s03-2026-10-04"
STORE = "/var/lib/rig/settings.json"
CONF = "/etc/rig-autodispatch.conf"
LEGACY_SETTINGS = "/var/lib/review-server/settings.json"
LEGACY_POLICY = "/var/lib/review-server/project-policy.json"
UNITS = ("/etc/systemd/system/rig-autodispatch.service", "/lib/systemd/system/rig-autodispatch.service")
BRIDGE_COMPOSE = "/opt/stacks/oh-telegram/compose.yaml"

# host -> [(live path, md5 live now = d2753a9 or None for a new file, md5 after = the repo's file, payload key, "hunks"|"file", mode)]
ENTRIES = {'devtools': [('/usr/local/bin/review-server',
               '8223f68882cbfe1fa73a8845ad397fab',
               '14f305adb2276b7ca98bf8ea2be23b92',
               'devtools_stacks_host_scripts_review_server',
               'hunks',
               None),
              ('/usr/local/bin/rig-autodispatch',
               'c77a21c54823199d0345914a365c1c14',
               'f41bdf15adcb24c2a2dc214f999a75ab',
               'devtools_stacks_host_scripts_rig_autodispatch',
               'hunks',
               None),
              ('/usr/local/bin/rig-notify',
               '15aeec653ab25b843e87792a49c8eab2',
               '00857e47e5e3b459b156775a0f9ff0aa',
               'devtools_stacks_litellm_rig_notify',
               'hunks',
               None),
              ('/usr/local/bin/rig-setting',
               None,
               'f9e463115f82a6e47a725b77ef5eda61',
               'devtools_stacks_host_scripts_rig_setting',
               'file',
               '755'),
              ('/usr/local/share/review-panel/pages/settings.html',
               '85b7de32717337aa265d1563c842de1b',
               'ad552bf5d17a4ee1dce164aadc03f951',
               'devtools_stacks_review_panel_pages_settings_html',
               'hunks',
               None),
              ('/usr/local/share/review-panel/pages/now.html',
               'fd1b476e2310c3ae7fcf95bf2515f9cb',
               'b47ab467bc8d64fcf196377f1a0a5471',
               'devtools_stacks_review_panel_pages_now_html',
               'hunks',
               None),
              ('/usr/local/share/review-panel/panel.css',
               'd1f3b69a0d1e0e162b1626f7c3bd3a41',
               '72166eebedfa56aeea6812c64548b9a8',
               'devtools_stacks_review_panel_panel_css',
               'hunks',
               None),
              ('/root/.openhands-canvas/hooks/deny-npm-install.py',
               '865d0f6a122d5ff05e585a65209815ef',
               'aa34a34f5c81556419e6f7861768713f',
               'devtools_stacks_canvas_workspace_deny_npm_install_py',
               'hunks',
               None),
              ('/opt/stacks/oh-telegram/compose.yaml',
               'ff59f4e8879a04e5e09961904db6ae1a',
               '8082930fdd14d2fbae9854a5a5225535',
               'devtools_stacks_oh_telegram_compose_yaml',
               'hunks',
               None),
              ('/opt/stacks/agent-canvas/compose.yaml',
               '6fa609fdd4c08d265bd913b37a1f2e8c',
               '1b6c13b1b459102f4270b6c7ac50fbf3',
               'devtools_stacks_agent_canvas_compose_yaml',
               'hunks',
               None)],
 'gateway': [('/usr/local/bin/rig-notify',
              '15aeec653ab25b843e87792a49c8eab2',
              '00857e47e5e3b459b156775a0f9ff0aa',
              'devtools_stacks_litellm_rig_notify',
              'hunks',
              None)],
 'hypervisor': [('/usr/local/bin/rig-notify',
                 '15aeec653ab25b843e87792a49c8eab2',
                 '00857e47e5e3b459b156775a0f9ff0aa',
                 'devtools_stacks_litellm_rig_notify',
                 'hunks',
                 None),
                ('/usr/local/bin/litellm-usage-push',
                 '4904589f6132b868018d4f855af1ee0d',
                 '91cb042ddae5ec7c6a7a8b0c5d07c8cc',
                 'devtools_stacks_host_scripts_litellm_usage_push',
                 'hunks',
                 None)]}

PAYLOADS = {
    'devtools_stacks_host_scripts_review_server': (
        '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'
    ),
    'devtools_stacks_host_scripts_rig_autodispatch': (
        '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'
    ),
    'devtools_stacks_litellm_rig_notify': (
        'H4sIAAAAAAAC/+VWYW/bNhD9Kwf3Q+1BtpK0BTJnGRAkSmAgizdb6VZEga1IJ4uFTLokZdco+t93JKVUdu01LYatwxQgoGjq3fHe4zve3bUkxilkUsxB5wgL'
        'KRJUCrRE9AALhXZarZXGeQolZ7oX8YiHZm3MsXiuQKHWjM9ooBGlgylVDgXOQHAIXgejN5ALpSHmKXBcVou40IyCQcYK7MGQ28kUl1qIQtkPIk5Ta4glwtRf'
        'xtIv2IMvcclw1VUoCcivg/feKsGnJzblVY70RcE0FsW8W6p4hl2bURJLyShiDIlYrEGLiDdw2axrUsrWvt1ZdxMaTN5rOHwFc8ZLjaoHvzOd037oP8o+hEgb'
        'lvHcq1YmscaZoIHgHu014u9Khpr2VUr6drooYp0JOe/TbxyncLpRD/qoWJ9srNLZegoLqgqxI+wrME4lJ/pE9hid2AlseIcGeWy3W+fSnna79cvUpxfKletp'
        'RfV4eDs6DybnZ2FwNSTSHigEhVOUcrIhh0SyBbHT8uC70U9YK8XGqyAjLnHGlJZrE0cLSUltML6ln76LbhKDlSQBKSqASeIzaXo2mUe1RfwpcnO5xXMTgqTz'
        'uaLOHhTR8f/U0r0Hd63fboPbgPIXqmdK1HsrGG+PQwKZXAxGHkStdyWWaNmKWp2Inw9vLt165EsmBe/NULej1mhwNbkZhoPLNxOzJGqZb33USeOc9xLBM4vy'
        '69lNcD0ZB2E4uLka78LbXFHBPcGSLPxNSGncjq73A5sVDjTXetH3/UIkcWGE1j/+8cVLXyyQ56Q45fBoY+fBePLL2R8E+erwCH6Aw4Ojl2CeZ1RqEtMJaYyO'
        'jM6ZsnW2SjBjyeZzTA3vhg+OK6RleVxk7jz/Swz8Z0pUyXQQhJOL4PLs9jokfEry6EX/4MDld3Bshx0bqWlHFG+G5ERixclNsrgsCJ6OJNjjPLEu6lcvpjlF'
        '/BnsdEoy3aT2D1uBnR4FuumJNYgJbnZ60nSvZ09ol9t2BW0bkUlMNKviE7XPTQFjrhZC0u7iwjSINciSd8hP6gNEvjAaDYKLLwined72C3JHu6bqd1z9Nhys'
        'saPKuJyPN+szddKc/FQv+XkKasU0FTzFhKW2J6hHk6zaVH14vi9dADk2dQTLt+cI2uqHe5RDXa86FA3ZnJi4X3PB+jsV8xVKaTrzdou35vDP6sI6RsSJWIc1'
        'qRNqd/oRN34UtczfLkb7FrM+sntuImbK7SBt1N2RZOjy4MNHYJmLVd1XAd8z0/4NI/yLFw5o3DegawM+YB4vGU3QiKTa8Bhize7HxTMytrcdxqG92UU92LaD'
        'uiDmIZE23hxUSZycguGxV4g4bTPRM7bfNgEodZ6IlKp2GrVKnXWPnQk0EVhGsjY3nZgn2LZ4Hukx0Z2tUOaRqEvJXdRPv+L7BBca2sNxIKWQHryOixLteBuE'
        'mhuRWKKbreA+fDT6c3bxzaLYdZIrls3RTQWJkeTqSH4ixy7qtxO9ydd+rj6xv5+vJxa5UdJtwv6Canf3fOTh/v5Pan8aHwYPAAA='
    ),
    'devtools_stacks_host_scripts_rig_setting': (
        'H4sIAAAAAAAC/3VUTW/bMAy9+1dwLoLZQOz0Y6egCbABPQ3YaZeiCFzVphO1suSJctL8+1GSnQQIqost8eOR71G6+bYYyC7epF6g3kN/dDujH5I0Ta3cFoTO'
        'Sb2Fxw88ruHlsbfmHWu33kABvZXagdsh7IUaEKSG1tgawbRgNH8OGi2MGebeBgJoh0oB1Vb2PlY46AZyoI2DXljCxOcjZyznc4SqLeHvGYHglauq2VrWpuuM'
        'Lsf0VG7RvS7hFP2dQLY+TDZzQEUYTBa3kpw9srXBVgzKlUkCvC57bST1wtW7sjMNwsUq1tDY45W/NaajshOflR209idn//sr75HBUuEeFXwY7ayavMXgTNGh'
        '3eJVWFEorhyuF4dxJnsM3gfJFbNUIHTj+Yu8JU+f0sH9qIA3X3IBjUEKAnxocyjhJ7wZo6K6BM4y7xzXCuaw9GORyK431sE7GT3905GShPlOwywpUwu1UPJt'
        '0VrEQqkuDfl5QNixZHJ3y9DgtCtF36Nusi/D8wnoC/VBEJz+4YbR/oklPP24vU+ShJXmsTOHLJCRR2iLbrA6NFE2Q9fTaPVTI0lqckLXGA/nkHlK5uAlyPM4'
        'TkzdGDJCdELqTNjtfkTgRH73srzbwGoFL2mUMN1Es19eEJZjfr5Ap3EOJ5TlpXTY8fcc5FcQJ0tntJpRCjPIQpaLJvP85D92ejsV5ZXwhXlVQ4G3m5M6E/qv'
        '5+r30/MZc8S7GMglxwAN9W4KgpmFzI9TbDMPZU35Ry4ic2ma82sgFa68/uQatPaq3HhxIm7o6/KiT3nnsYG7AKBwpB/WcBeR/vAzNFFxoiEMalVp0WFVeWXS'
        'qvLaVVV6nkrkG5MFRf0uoiw3eZ78B8MYdvwvBQAA'
    ),
    'devtools_stacks_review_panel_pages_settings_html': (
        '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'
        'QQAA'
    ),
    'devtools_stacks_review_panel_pages_now_html': (
        'H4sIAAAAAAAC/+1UT0sbQRT/Kq+xkIRqcm9MSumlBXvSnoyEcXc2WVxn05lZFxGhGoo9CC0i9ugH6CUNpg2JRvATzHyjvpnN/0ZIeygo9eBmZt77/XnvzWxu'
        'pgD/4kqV1J9DOaW+qJY+Vn31UzXVrW7oI9UFfaLaqqua+hzULX4aeNoBda0v1A9QXfxcqxvcP8aca9Upp5bBHQLioswSCicMg9DzLM2lvkDonv4MmNlWLXWF'
        'uT3V118B92/1B5Tw3ZA05+hBEW2MaOsTpO7i5nlCOUEwQStiXzq1ypB5nkHk76DyrtVyo/oJ3EziZUJqHNpinIBuQJ5KJ8/96gqJZOj6ok4wJeeEzMtNSAgI'
        'o5U6iQR1DdQaLo3v5qic+iKhnAlUZ2jwyihChVgsfaxP9ZEpWh8OiDyEdxuvJnnqmB5UKOchv98regSsLRpQHQNoRVjnPX2ayJjBsQx48H9UFhyVs9GQnI9b'
        '1rItR+VN/Ql3G4hkyn6Dbf1omghsALPmsx0L07Ld76J+bBQ6vPs2X5JZXJmG3vUe29BtLcPMC/Vy4qJBTHwpYJvKmFIGPAx3xQIjNQXhCzBHPqsCHgPxJOVA'
        'wCN+QF2QfH/xgZnFTU4RBc/nzclGjQ5iTLTP/u41MShmy2Aku3Pb+kYCpyLapQKIXKSRU24cwlhoEAguJDLa4D94LR5R27CSU1HMtM7URFApUZCYe5vDOlpd'
        'l4SbEJBE7GAF9gELQQPvoXV3cC19L/MkztVo4GYP4GmmnIprWPdszmeM8tcbb9egaFMKCC0jzgpwaOTgQAsJLpXYLIyQmOhWyil4BjEOu0uX8btHuMgWTPS9'
        'uKuuvwdOQIQoph0SBGEk0zhMAS0KSWQkSqtojw0jkJFR6op0aTVv9ksmvTSBse1XS0ZEUjAqnIwRFk8Ky2bxJxLnZ1JFtG1TbVbiKzsEysS5gdMXmAo2zAs5'
        '9atsdJSFpLRT8Pb/WBDuk6FSyaDGqVdML72PaETTIOQ+2k7vEl712UpAPfncPCHpsSrjhVWSOg5pyIikMLyx/6SjSbQM15O3rzgIgmLRgI8vGwLYmqHxxG5+'
        'eMOW4pDv/OZufOGmTGJUUt6HPU7jgj20ydra+gWWps0YZwwAAA=='
    ),
    'devtools_stacks_review_panel_panel_css': (
        'H4sIAAAAAAAC/91SO27cMBC9ymAryRHlNeANbKrKBZImndfFSJyVCHNJgqTkdRY+QM6SOlU6nyC5UYbS5mMXPoAFUAQHw/cb3tysAOrkfIsBUFqXiroNaFVZ'
        '/am2Y0rOHpWO3uADt1h6hGff+RmkgeDp26+vP78//YA4ECVoybh76DAETXFu4LUnYPD5ZND2I/YEZ+dbC9A69XD0qJS2vWgdc+5lh6Yr3l/6A7wDslMRcUcC'
        'A6HQNlI6tZXlYwaoE7as96/QPmjV5J9ItOdKItE5M+5tlIE8YSouq4tdKBvvok7aWbnTB1KNoV2S6ybofsj7Scq6+cKkig5ys24yHSvG7q4PbrRKThgKIeJo'
        '70q+EBQFwenJC1YendEKlgajLTHfc5OvGGOiVQVvZkKs4gN4BhSGJjIQcSLIBjj/CJ8+LhKwzbUK2ClwthRAJwleW0ssy81NCyyQYnE6wT1G6NxEgVQ1q0fw'
        'A6fAxdGoZVozHgvrBtiuMvN2BZgAjanh8z9e0BE21+yn2FyxpyxsGWgJ3oxLStkkZJP1KZk64/HlOps7/h/NDPV6NC/fw5U/vOX3fHv7GxI0CLZ0BAAA'
    ),
    'devtools_stacks_canvas_workspace_deny_npm_install_py': (
        'H4sIAAAAAAAC/71Uf2vbMBD9Koc3mL059r+jrA1ltBAW1pKVjRGnjmKfY7W2zkhK3DD23XeynawtHfvBNhOIrZPu3b33TvO59+li9u5qdnYGx6AxyqhuZIW+'
        'Trxrf3z5RhPZk+jlOIiTJGpJ31qNaOIhVJ/Mr+PFq8AfH3VLFYpiWArG8fh54gWJStQzuCoRaqk1acwho2YHVEC8FTqu5CrWuJXYjgzqLeq40XSDmR01VMls'
        'F90YUiG0WlqLClZoZI5gS2mg4EJfGKC2g8il5lOkdxxEMKJGaMUOliXRremyLEFUGkW+Az48AoMID5A5V19jOpSQ9iWkltKVlvka/SB0UG0psxIUtZzQUFcb'
        'GiiR+YMZA0Ch0ZRACpDT7iATVXUEAoa0oIU0zIMlaITmGFYjIwpmaGMsWHGLDgSLwu3lJK4fhXccIqq6ZCGDPww5MaJEXV5MJ28/p+eTqdOTTNQIW0Y3JJW/'
        '/2CeFJNz+BYr4/79NHV8pmkQhJB4T4gwiDl5/+HqdDpNZ48ckygvhP/nJoPWSrU2DLOWxuodq2dYfgRfy3VGPXpNKtrv5L6+O06u9/SVZGwIK6nyUU0bZVkY'
        'Z5IRqYqNolgkZzYHm5GyQirUIAy4FBFMrIHlwJVZQo31isNsLxTskCHQexQGKn/PIQ73Byb5E4fA6WH6XIAUds123rcliwEVN9h1q9kU3IsthQL+ybohbY/6'
        'yXMzBXqjDBPUJcqE2jIpB4bCYUZKXlQEe0UeGzTxHI3xXqHBZj9x2SKEuQf8sOhHiYLhaaVlQhtU/j2MEFBllHPy48Tb2GL0mk3k5CvKe0fd06vDYK6GqCKR'
        '+0UZAGn48rXfiXcZNhb8iw9n7pII4aOoNti9B/eSabQbreCcrwbsV2XRiSGNVMYKlaHfg4V8Z2XWnXWT8+868p9oKYjWaP3DnBuX5Nd6DeHUWi1XG/uXel8s'
        'vgFOOp4ShgYAAA=='
    ),
    'devtools_stacks_oh_telegram_compose_yaml': (
        'H4sIAAAAAAAC/91UwWobMRD9lSE51AZrbZzSUkMKaZJDaJqUxC0tSXBmtbNexVppkbR29+87kr3YOfdQWoMNnhnNe/P0NA8PR5A+Ar7eXl8vLm5vLk9PJo+m'
        'j57df158+jaf397cn1rTx4/BqaWobUFavDuZgUPlqYDS2RpCRSA5AwWV2OoAg+kQgoWa0LeOUn6Jgd54sBsDKCU1AY0k0MoQiD3GzccpdzKydY5MAGdt7WGj'
        'QgXGMmQgoVWtApSodOyMcDLhAuSQtK0uuCwA5t66PIM7WpMLkch0jzCwDhzVdr2lFQkMwUYuocLQU64juvIQcEVM2BR8RlpX8MTKpIMB/QpKpSnbK/fl7Mfi'
        '7Hx+9f1yMWcV70/fvlbPUWPFdDJ9JyYfxPS9iLGomyhRay9ylCsRrAiV8jHnBRaFI+/JzyAGE16k1bS5Vr6i4mCu0hGro2vu6HgkERXr76Mil86lJty5v4ht'
        '+wzmPJAPqEnICs2SPPgNUbMtezRHI/gDz/yzUz+NoH8rx0BlSZK9VQZybDtHeat0MUreSM5hDPqFMugONlXHMWYGDQZZceNNomK2diywOzBNNs6dKpaUNd1s'
        'jE1z8NfZ10rGGZkxNTCZzJILOZqCDYuIS4JBpKNM6XCRNBhzwcLyjzLj+JgWK+o85OQVv1YVhsDEuc8exmOdWFeALEMbYuEIvN2ikcag+OU873CfwXc1P6FV'
        'SisT1dSsT43KBP6y7OStXpM/NNHfFzPdPIWgzDJSXCofXMf37kMUc7CbLpO2rq3J+srhDMZrdGOt8qjruI9nL96aUZLA8jpLdk1TVFYXfo8aCxo0pCPS7uwI'
        '4pLqoHH2hSXhTGO1kt1OCkorENLS2xr24uru8nx+e/czalTb1gRi4RxhIazR3YwP7hEx2FpJzjYaecPZMrVMBDdpXWrCddyinrnwO0iZXDF06sxc+B45tbMJ'
        '8DwsPL/dA8kPJZmln//Ltk9PvwEw52fdMgcAAA=='
    ),
    'devtools_stacks_agent_canvas_compose_yaml': (
        'H4sIAAAAAAAC/82RMXLCQAxFr6KBIg2Le3fpM6noCIWwZXthvfJIAuIuh8gJc5LIJjDkBImLnfHI2v/e93a7gPlZgkajMGB1xJYUavYjs4EQVh1EgwDKYB1B'
        'E9+hQwVj2BMg9FyfEs0jJTmTQOwHFtP1W75eHqAQZisqzGfUcGE5qidRIbENxpy0LHiwh1fh624mm78ub1ctYTPlYE+3GTjKRpCaeHxS+Pr4nDjjD7hLTFwV'
        'Z8OYHW0/QvblFVyidXwy5395foWJ13EXK/jffdwLILOYW3WcNqrJ6OpqLC7mgHXgnMYSaspjyEMfYlbDlNbDOI8VZolB+ECV+eqA4mNKQbFxoYQtNMK9a65/'
        '59ZRfINlXM1lXPWTp3oXmAGN+1h5xpBcB7i5g64PyhmiUxLlxyLOKEWK+8m1nI+/+vW73TdJTWVXDQMAAA=='
    ),
    'devtools_stacks_host_scripts_litellm_usage_push': (
        'H4sIAAAAAAAC/81V207bQBD9leEiSKRsDBFFahFIFfDAS5FI3giCjT2xt7F33d113Px9Z9e5OTcuAql5sJTEM+fM5cx5fNzPQwv4F0Po7x/edHvP173+PjAG'
        '2SgSGljufv9137u7vu0+39w90J9XQYTjQBZpCp2ro9O+7MsD+CkjsAmCooeGkk9a/mvOJabHBjI0BmVMfxm0VsjYgFWAY9QT0CJmUlkxnFAItxByCRp5mEAP'
        'U4w1z6ChSom65YA6J51zdvKddc5+eARTChsmaKBEjSBiqTRGMMCQF4boyHTiXyPKVqnUQKIMQagijRyIJ50129BbIktgDmnGtP3bKElxaWSqmlJuh0pnrWli'
        'Q29xK5Ssfgi5xVhRXXNmfNqbP4VAS4kKbYCBVNSCEUpfVZkIqtdYPjEgJPjqHVNi00Y59vwkvDA2TAuTvFBdi3daYBTwKjurskciJloQK0JXhQViklDa028O'
        'KxOysO6PoWdVChmpElBGVKwbiSQ29KCRJP6X1LiiUurdYlLtvuxdHjaykcUsb/alGIJbpNwtxfIiBWOug1QMAo1jgSUzqGnmQb21FNBb36sLx44GAbC8ot2H'
        '6/UVXaAsVmltSwHmJE1SSzXF35AlaPudYDW+bYklweeoMwPnZ2erUNDvOzT6HB1t5z4GNnwf5Dyt/2wK3RC5vasAGCaKeEG1+AtlsiuYc3Vvug1YiXjc23ta'
        'DSMSThshyY9waxmGwj13zot6JSQJgHiyzLd1x1g2FTprDyXaURjtdHUDKmIHXvgDLaIYSWsxadefhUrphme4iB5qlYGw/j5AEHHLoVFbazoruUAfmrmHRq9T'
        'd+QqLMPHeFFREBXCgIcjY1UOdFBIw/WKwoTTyYzofkwWd7XZXpXE8tWmzWYhHFunfhZBoHIbUFMJJFAJs9N7WpFf7/ib1Lor56bBHG/Vx2uTWhqMz+5GNtvF'
        'eWCD7uhKsNu+qilNF7Lfgi92uTmyxlgYqyfEmKZK8/+AyS07nMP8RJO7l0hSTLFVE1V9vt6Ovs7sdjidA56b3XT0q2KkaWFoHeCAbItlqpAWI++AleCEu0NO'
        'iBPXe3+OvLaE3eahVb3vs9HP8tBu7/7h1i3c5fJA3uitzlFm8fUZLjzt4566nH2THF610xq99pqdebjP8NDXcXY26n/0x5Xeb7XG3Rvwfj/8yHF9evoHnF2U'
        'SEUMAAA='
    ),
}


def payload(key):
    return gzip.decompress(base64.b64decode("".join(PAYLOADS[key]))).decode("utf-8")


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def patched(text, hunks):
    spans = []
    for old, new in hunks:
        if text.count(old) != 1:
            raise ValueError("anchor found %d times: %r" % (text.count(old), old[:70]))
        spans.append((text.index(old), len(old), new))
    spans.sort()
    for (s1, l1, _a), (s2, _b, _c) in zip(spans, spans[1:]):
        if s1 + l1 > s2:
            raise ValueError("two hunks overlap")
    for start, length, new in reversed(spans):
        text = text[:start] + new + text[start + length:]
    return text


def backup(path):
    bak = path + ".bak-" + SLUG
    if os.path.exists(path) and not os.path.exists(bak):
        shutil.copy2(path, bak)


def write(path, text, mode=None):
    """Atomic: a temp file beside it, then one replace. The old file is kept as `.bak-<slug>` the first time."""
    backup(path)
    if mode is None:
        mode = (os.stat(path).st_mode & 0o777) if os.path.exists(path) else 0o644
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def load_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            found = json.load(handle)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------------------------ the migration

def conf_mode(text):
    """dispatch.mode as rig-autodispatch parsed the conf: the first line that is not a comment; the word after `=` if any."""
    for line in (text or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        word = (line.split("=", 1)[1] if "=" in line else line).strip().strip('"').lower()
        return word if word in ("off", "dry", "on") else "dry"
    return "dry"


def first_number(pattern, texts, default):
    for text in texts:
        found = re.search(pattern, text)
        if found:
            return int(found.group(1))
    return default


def plan_store(where, rigcore):
    """(the store as it should be, the lines that say what was taken from where). Names only: never a value that may be a chat id."""
    if rigcore not in sys.path:
        sys.path.append(rigcore)
    import rigcore.common.settings as registry
    said, values, dropped = [], {}, []
    for key, value in load_json(where(LEGACY_SETTINGS)).items():
        setting = registry.BY_KEY.get(key)
        ok, got = registry.check(setting, value) if setting is not None and setting.scope != "project" else (False, None)
        if ok and key not in ("dispatch.mode", "rooms.max_running"):
            values[key] = got
        else:
            dropped.append(key)
    try:
        conf = read(where(CONF))
    except OSError:
        conf = None
    values["dispatch.mode"] = conf_mode(conf)
    said.append("dispatch.mode = %s (from %s)" % (values["dispatch.mode"], CONF if conf is not None else "nothing: no conf file means dry"))
    units = []
    for path in UNITS:
        try:
            units.append(read(where(path)))
        except OSError:
            pass
    try:
        compose = read(where(BRIDGE_COMPOSE))
    except OSError:
        compose = ""
    machine = first_number(r"AUTODISPATCH_MAX_ACTIVE=(\d+)", units, 2)
    bridge = first_number(r"MAX_ACTIVE_TASKS=(\d+)", [compose], 2)
    setting = registry.BY_KEY["rooms.max_running"]
    values["rooms.max_running"] = max(setting.min, min(setting.max, min(machine, bridge)))
    said.append("rooms.max_running = %d (autodispatch had %d, the bridge's compose %d: one value now, the lower, which is what "
                "a machine could never exceed; a Telegram task that took %d rooms is queued at %d until it is raised on /settings)"
                % (values["rooms.max_running"], machine, bridge, bridge, values["rooms.max_running"]))
    policy = load_json(where(LEGACY_POLICY))
    projects = {name: entry for name, entry in policy.items() if isinstance(entry, (str, dict))}
    said.append("%d setting(s) copied, %d dropped%s; %d project(s) with their own policy"
                % (len(values) - 2, len(dropped), (" (" + ", ".join(sorted(dropped)) + ")") if dropped else "", len(projects)))
    return dict(values, projects=projects, history=[]), said


# ------------------------------------------------------------------------------------------------------ the run

def rollback(entries, where):
    for live, _before, after, _key, _kind, _mode in entries:
        path, bak = where(live), where(live) + ".bak-" + SLUG
        try:
            have = md5(read(path))
        except OSError:
            have = None
        if have != after:
            print("  [!!] %s changed since the install (or is absent): left alone" % path)
        elif os.path.exists(bak):
            write_back = read(bak)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".rollback.")
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(write_back)
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
            os.replace(tmp, path)
            print("  [<-] %s restored from its backup" % path)
        else:
            os.remove(path)
            print("  [<-] %s removed (it did not exist before)" % path)
    conf, bak = where(CONF), where(CONF) + ".bak-" + SLUG
    if os.path.exists(bak) and not os.path.exists(conf):
        os.replace(bak, conf)
        print("  [<-] %s put back" % conf)
    if os.path.exists(where(STORE)):
        moved = where(STORE) + ".rolled-back-%d" % time.time()
        os.replace(where(STORE), moved)
        print("  [<-] the store moved to %s (settings changed on /settings since the install are in it, not lost)" % moved)
    print("rolled back: restart review-server, and run rig-core/install --rollback for rigcore")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True, choices=sorted(ENTRIES))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--root", default="")
    parser.add_argument("--rigcore", default="/usr/local/lib/free-llm")
    args = parser.parse_args()
    where = lambda live: (args.root.rstrip("/") + live) if args.root else live
    entries = ENTRIES[args.host]
    if args.rollback:
        return rollback(entries, where) if args.apply else (print("would roll back %d file(s); add --apply" % len(entries)) or 0)
    plan, drift = [], []
    for live, before, after, key, kind, mode in entries:
        path = where(live)
        try:
            text = read(path)
        except OSError:
            text = None
        if text is None and before is None:
            plan.append((path, payload(key), mode, after))
        elif text is None:
            drift.append("%s: cannot read" % path)
        elif md5(text) == after:
            print("  [ok] %s already installed" % path)
        elif before is None or md5(text) != before:
            drift.append("%s: md5 %s, expected %s (d2753a9) or %s (installed)" % (path, md5(text), before, after))
        else:
            try:
                plan.append((path, patched(text, json.loads(payload(key))) if kind == "hunks" else payload(key), mode, after))
            except ValueError as error:
                drift.append("%s: %s" % (path, error))
    for path, new, _mode, want in plan:
        if md5(new) != want:
            sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), want))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1

    store, said, conf_left = None, [], False
    if args.host == "devtools":
        conf_left = os.path.exists(where(CONF))
        if not os.path.exists(where(STORE)):
            store, said = plan_store(where, args.rigcore)
            for line in said:
                print("  [migrate] " + line)
        else:
            print("  [ok] %s exists: left alone (the panel may have written to it)" % where(STORE))
    if not plan and store is None and not conf_left:
        print("already installed: every file has the repo's md5 and the store exists, nothing to do")
        return 0
    for path, _new, _mode, _want in plan:
        print("  [%s] %s would be %s" % ("->" if args.apply else " ? ", path, "replaced" if os.path.exists(path) else "created"))
    if store is not None:
        print("  [%s] %s would be created" % ("->" if args.apply else " ? ", where(STORE)))
    if conf_left:
        print("  [%s] %s would move to its .bak: one source only" % ("->" if args.apply else " ? ", where(CONF)))
    if not args.apply:
        return 0
    # the store first: every new reader finds it; then the files; the conf last, so the old scheduler still has its switch
    # until the new one is in place
    if store is not None:
        write(where(STORE), json.dumps(store, ensure_ascii=False, indent=1), 0o644)
        os.chmod(os.path.dirname(where(STORE)), 0o755)
    for path, new, mode, _want in plan:
        write(path, new, int(mode, 8) if mode else None)
        print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if conf_left:
        os.replace(where(CONF), where(CONF) + ".bak-" + SLUG)
        print("  [->] %s moved to %s" % (CONF, CONF + ".bak-" + SLUG))
    for live, _before, after, _key, _kind, _mode in entries:
        if md5(read(where(live))) != after:
            sys.exit("%s: not the repo's file after install" % where(live))
    print("installed: every file has the repo's md5%s" % ("; restart review-server" if args.host == "devtools" else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
