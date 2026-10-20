#!/usr/bin/env python3
"""Install the task page with its Review section (slice 4 of the panel redesign) on devtools (LXC 109), over the live-review-1 fixes.

rig-panel-2026-09-30-one-place-to-see-projects-tasks-and-what-needs-me: `/task` (`GET /api/dash/task-page`, the owner's edits
through `POST /api/dash/task`), the shared card (`cards.js`) the inbox and the task page both use, the Review section
(`review.js`, `review.css`), and the deletion of the standalone /review page. `/review` and `/?cid=` now redirect, so the
links Telegram carries keep working. Order matters: the rigcore half goes first, by
`devtools-stacks/rig-core/install --ref <sha>` (it carries rigcore.panel.taskpage, taskfile, scrub and the inbox's enabled
actions); without that release review-server answers `/api/dash/task-page` with "not installed" and the rest of the panel is
unaffected. This script writes files only; the restart (`systemctl restart review-server`) is the operator's, after both
halves are in.

What the live files are: panel.js, panel.css, pages/now.html and pages/inbox.html as committed in 16fa04a (what
`.panel-live-review-1-2026-10-04.py` installed), every other file as committed in 42eb31b. A file is replaced only when its
live md5 is exactly that; the live md5 equal to the target means "already installed"; anything else is drift and nothing at
all is written. A change travels as a whole new file or as anchored hunks applied to the live text (an anchor found other than
once is drift too), and the result must have the repo's md5. A `.bak-panel-task-2026-10-04`
copy is kept beside each file it replaces or deletes (`pages/review.html`).

    python3 .panel-task-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-task-2026-10-04.py --apply    write
    --root DIR                  prefix every live path (tests)
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import shutil
import sys
import tempfile

SLUG = "panel-task-2026-10-04"

# (live path, md5 live now = 16fa04a or 42eb31b, or None for a new file, md5 after = the repo's file or None for a deletion,
#  payload key, "file" | "hunks" | "delete")
ENTRIES = [
    ['/usr/local/share/review-panel/panel.js', '5d5c0fef7efd25a0bb7be1d09b320879', '89e64f863c4f057624f7d105570bb566', 'review_panel_panel_js', 'hunks'],
    ['/usr/local/share/review-panel/panel.css', '6a7c603b10aac76bc900769ec391f9b6', '1e1c9e916450db94a44923ec6d625607', 'review_panel_panel_css', 'hunks'],
    ['/usr/local/share/review-panel/pages/now.html', '214005a4206929a3e82834b38b9e6945', 'e186e0be8e6319f282301b2701a0ffa9', 'review_panel_pages_now_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/inbox.html', '89762d13b31f7eeaf52037f06d938d34', '3f0e4ce4268f413174611fd120fd73e8', 'review_panel_pages_inbox_html', 'file'],
    ['/usr/local/share/review-panel/review.css', '1770a66b352239c34b9a50c5fcec8091', '5340fee3063496f6c49ac6e57edba81a', 'review_panel_review_css', 'file'],
    ['/usr/local/share/review-panel/cards.js', None, 'fe50d7b0eb05b736ae980ae0087ae2ce', 'review_panel_cards_js', 'file'],
    ['/usr/local/share/review-panel/review.js', None, '934cff4ba2053fe4547623bd4573b2e7', 'review_panel_review_js', 'file'],
    ['/usr/local/share/review-panel/pages/task.html', None, '76c231d23f155aff829d4afcdc5907a1', 'review_panel_pages_task_html', 'file'],
    ['/usr/local/share/review-panel/pages/tasks.html', 'c0c37f418ac71fe19622f079eae2df19', '40cce30cee6dda6b9123474b3deaf99b', 'review_panel_pages_tasks_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/dash.html', '993b3f794530a439aad3a167ab38f79f', '9fb23a76fe6a207de97b6ee43e666736', 'review_panel_pages_dash_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/review.html', 'e665ed333688262a8c2217b3871b550a', None, None, 'delete'],
    ['/usr/local/bin/review-server', 'aff6806e209477b4ac78a5ad7c0b52d5', 'e0016cd51e7e4963b321df176166600c', 'host_scripts_review_server', 'hunks'],
]

PAYLOADS = {
    'review_panel_panel_js': (
        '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'
    ),
    'review_panel_panel_css': (
        'H4sIAAAAAAAC/7WQ0WrDMAxFf8UUBgvMJSnbSO1Pafug2I6jxZWN7bTpyv59bjrGXgfbi9DlSpcj7XYrxjoftYmiCTNL3qFmJ4iPnDskU8m7ySNonJJ4DbMMoDWSFTV7CfPHnjSC83YNaWRrUDldNa'
        'bg4CJ6Z2ZpIYi2bL1NKWN/4cpTNpQXkxvScmnOsYzdSslbPbE/hcpmzhANfHN1zqtRnlHnQTR1/SCPSHwwaIcs2ucSdoRokUpWzZpN0R2o0UY/kRZ3is5WUnnn45dGGiu5p19Rtz+oywVsW3RfnsMT'
        'vhvR3DiiWfqTiRkVuP/49eHwCeDYiyUDAgAA'
    ),
    'review_panel_pages_now_html': (
        'H4sIAAAAAAAC/92SsU7DMBCGX+XIUkdEjlhLk0owITGgok5NhNzkmqZN7NR2qFDbjWeAR2GHN+FJcJKGphIDCxKwxPbl/u/u93kysQAiwZUGKUqN4MFE0lWJJTogaS5izEI6SzONklwIkSHjNl2IlJ'
        'PAgtcXCCz7POAtI0v50iACyx1GaeyZlFNAHhnKeHR1KfJCcOSaSGr+dnU5ataUliW/UxoLBSce8DLLYGhwA1Uw7jc4FRFtijdpgeXAhvehI3RgWp2nZZyg3tm20RiA2xL65mRUATfKH/KumVr+Af+h'
        'A53pI4sfTAtkRZvtdguT0KY5KwiRDqQ2eH4FitN7iDKmlFdIsfbrzvaBpf/++AR1lyQ1n7Oj2gcPlW+ojUhqIAuMdJMJLgwYzCXOvF59i6rnD6YH35JWwZY69Qcu81u6axozmZ8DOh7OHLO4cVfvOu'
        'aS7/h6e657SGgkSq6/dlV3mBwb6kPj9+it/cqbHtYwjmsYj65vkclofsMkyxXZ7IXVo9pvHagkVaBadw3yv4wqDD8AqwqggRUFAAA='
    ),
    'review_panel_pages_inbox_html': (
        'H4sIAAAAAAAC/6VZbW/bxh1/r09x0YqGbCXKbrGi01PgJs4D6thBnGwDDMM4kyeSNUVyd5QVzTXQpi/aAgMKDEX2atiwfYE0S9A0bVpgn0D6Rvv970iKenDdYjYgkfd/vP/znbpXvMTNJqlgQTaM+r'
        'UufbGIx36vPjqp97tDkXHmBlwqkWEpGzTfrwNNL8d8KHr101CM00RmdeYmcSZioI1DLwt6njgNXdHUL40wDrOQR03l8kj0NhsFVXMQZj03ORVyia2bRIkEeiCGosI6Cv0gYx6XJ0v4KY9F1MySExFX'
        '0I+O7m3tbu8cPdj7cHv36GgtjScGfBRlag3Zje2bWw93HuwbyizMItGf/jT9cfZ49sn0xfSb2Wezr9n0Bzy+nr7otgxCrRuF8QmTIurVVTaJhAqEgHkCKQa9ektlPAvdlpbtuEoRZ+XKMM2Yku4ywk'
        'eAd1sGfgGiy6Wn1iP2eZpGk600FVzy2BWWXUUh3fq11ltsL44mLAtCxVLui6sKATBJRpnDHgSCEfsGoHgKwtQ8HY+yLImVeRnFXsKwZcF47OmVNEjwdswl4xJvxU41vNjWVeWwt1q1IQ9jRwovORvy'
        'RyZW2r97fyN9dF5z9MbOvFCl0Kfty9Dr+Dxtb2rob4aJFCCSfhjD7eWy35Shz5xUJuOSdBCJRyVphyOG4maYiaFqu3C3kJ0heASCQqv97ntAoXgcRMm4OZag4vFkHAgpzmuwnjFa9zjxJviK+SlzI6'
        '5UDyrQhkMvf4IzAOzXEHDYYo5EG+3XGOsGm4QZbAILH7SS5ihqdEwgfAGWapAXFkLIA9gYIQzCCJorIAG8hCakVoS+gtDzRFxgEZoSbhYmsRbS5OqkRJnT+zLtd4N3tIqEQlq+0+8q+C7H0ORxDqP1'
        'XEJVV/Ieofk5moa3cvH9FVWGQvriMmU00oXqFNBLFSoQL1HJE27oXaqTwbpQqRJ8qVYl5iVq+fxUjNLL1DJYF6pVgi9Vq8TMA41CDTU0jFSOO0gij1ApI0ut1GiI5JwU682ARJm1n5XTJOzSBrmgJW'
        'ss5YoYptlkHul50qxVkWrDGg2xvKqgVgqQFWUuZh/Gg2Qdf1r/BRYgtFVp3RZVEKokRenmnncjdDPrDJqMTtrsTHslPNL9p83q039c0KLqDWDBasA5i8/Z9NX06eyT2ePpj9NXDpv+C7iP2fT76cvZ'
        'F9MXDOsvGmz6HI+gfTr7FCw/Q/d7PX05/Q604A86Qns2ezL9Dgz+iu/n1B/1yvPZX9jsM4b3pyR7+v3sCZt+ixeifDl9BpZfM+LJZp9i9QfCLRR6RS/P2AMRCV/yoVNv5FvUvqYt/n32ZPY5JP1n+i'
        'OpB3U/h4xXmimpq9WffjN94ehN8ygCFTb46exJycw/QmUy9noJdFLz9ewr2toTWIz2/FgT+0e6YBDm37R5HuP/qxxkspZg/4RKX2hDgwss92z6Ajt9jr2+mj1uMG2vb6HSIr0Je9DfR2wC/hx6PIOa'
        'X5VqUkaQ8l9il3CbpkNcksh/G67faH8/YRTe//2WkBrasuTO1yuGyiNj+rSUQIGn7aA98xMIvyz2wZSLUeBXcz2nDxGvxuauEAh3zHSLoWiGGDOJjAOeMQwjmEGkYlnCMF/E4hHmka0YM4QaC7S32E'
        'waNE0gkRIllF5QGOw0M8K4OHx2E4w7sU9SxhyTKR4HiSSJ1XDB50qs3E+SIfvTSCiqRmopPO7St1oOjBt4UKGelzBXeMhcPGEyCTO1HAM0cJETaYGN0uUQIEvRYyUECgraSSJPaCfoE4W74nyfxog0'
        'xCz7fJ/ci5EPpWgE45Cal1HDt+d2p1bDuKwydmf3g70/sh4783jG2yweRVGDmemkMCFII6/NNhrMx2CImDg/7+TU+7f3/rB7dGvr99sP74HJux1m/lot7U4qzGSLJvqdLxN8qiAZKzOsDjGYdQwa3M'
        'F0ET4W0NjLk2W3nku5dX/v4b2jvZukpnEjPqEXoINQDsv3wo/6m+ABTkJCVVa02/BunGtYZJKTU2G6CqDGVv5y51epvTw0qmtlMJiHemkr0xFu4xiBfbis12euIykcr7F6K8MOroFDr87eRuK5iSce'
        '3r9zPRmmMHmcWQbVZm0olmMTZizG7OH9nX0cENzgHk4JQ2WdYcb8SJCirpM/YtLXdnMd+ibvG5Uo027TkTFX6LpOYzpEWm6jorDl2iUNBd4qTbG6jq6GaNgyWW3SX+ABiTDExhj3E4aT0EQxqlPJQA'
        'dEFELQKM7CyJxXcHag4ZIjcjhOiHrRsOoQpzAeZYJSaIARXo8xGTzPwgz2QblyijDa290+ursPxd/bwF+5IXWLzjv5dm7wTDhxMrZs1mSWzg6Hwv7AdULvkH38MduwWbfgVfCIwlOhDQE2oASfnJSy'
        'ypyEiPTg0HZMblla2BUju2peSpB4kVXJ3FqkNhLMCuv1eiZdSU6RMFAaJQVqE7SKXopLUhFfT2DqUtpdngUOTnMW8r0qORKxnwUwiuFDNaHkkmLCyT7g5KSCjRJmQVl7xxSCDioUDm7WGQrTB1s3bm'
        '3vN9hZGB8nj9pzJSz7XAfMYBSbgdmTfHzTHJUsm3qRkYd9QlBFu04JigHwSQHgLFhrrU38Yl/EIBxYCya9Upr0zTfZlXgBaNtL5jeYcz3orEcuPDjIiyjpY2QdHjrAcXlmHeSFq6xP8zJSlI9D+CK1'
        '9I4OfNR0y7cP7TIOUlpPDzYOF/2fHmweapu8YdXzk2bdRo7GQt5+cHeHYp3U06w1i3rX3Akwukzq5c9mwL06IFwqNtZKwGnJKF/oWXWGkle3gVa/yijqm4PeVaLSOG/regoIlyFvpij4Sphat56p5t'
        'PXtVC51tIGr7HMqusmD3lt8+IfFbJsTcu6x32zsnlI790WHcjNxvqwxUdJGFvQd8VIZvyHheb+0qI3CHNLSj6hopolZCgHQ8c2dwMkeBRZC2wwYsjJPgYYN0vkFqD1A2OUw7rdYMdkczNaHTsIhSh0'
        'T8rMOVuOrGNdRZBQzqCjMwLxzs5JH6rk50vpUs0TjxVpTxyIYiGhKtGaF5x59TFQL3FHVKYdPf+RipVcJc9bZOTqGmxts3kwaOdoYhMbNJzclELs7Nyt57YPNmGvDAPidXN/BylVqhwLs+Z6NAKglM'
        'RLZYTI0He46TvHggahovs0GIbFcQjPEj8d83rgDNEoT4RA3mK2Y7AEu7F3tw0eoIHd2HBEBSbJmMCEq8dcakTAo4lWwVgQUjFpynpranSe1zDeHUwvcYizb3thjpp7hUYiQT6kNr8vMAXoXlutaqaY'
        'LXC2HYV4QlMhBajuF2KusQ2IwrKtEz+nDz1bGyvlmRt8KCbCM2Jg05RLGBrz0y+oU+WTvgGoli04z29SmPi2TfbFAF+KbuiL63Y5iJi5y8jdG+SIb1jGEA4GAEsrTJG3cOOgA85IWa7ztvFpm+GkAW'
        'YiKrPpeKQmxnKbumrSNSdiC71MWWXgc2TWqdiOBL3lcfWLynZeG4wNTK7PO9SqIy9vTyYNckvO69SVuAQGBXBNmpgC6dslcrweOS7qikbStq0Kyz2hwj+LCkozWJ+b+WGHkrNCeF4pPHT26THPoW89'
        'IOVc8b4gF+8VUxiEi6QSrRE6pyp3pO+ElpohoVG4StMK55c7dFur2wjd1Yvr6IOWdPQzPA0ZEKcybdh82TQffV9Xdi9ZTOGmALZYl5sfE3R7rAzL0nTPCiFN64Zjiy/e9a22MH02rtpszfDWN22sgr'
        '3GfDlo7iN9LUZO0g9VL9HCgptoYdFP5u5svSRNbjxVIay4Kudf9ZVGJGcVJ45FQ8wnUcv0Rq4mscvKDhkl3DMdMpOTalZSmeV0mcB8FNp6i6dhS4+n9TxlMB16jpAykfaZtqCU1a0PeKREZw5Y3G5O'
        '2UEnyUYyRvsu0nCJTSZHwsib922iN2t586cMRQlBvbZyhS7g9vNK7WcSDStnoZnCYKWlkngHp2fYaj4XkzL2fALRB7vm//nHqMCaW4+8V1vFL2J25ZS6R4dmU8ErhsFcfuE5Kx+xK+B5+NL8HHvzDq'
        'iLbaUzhHS0MQfbcShF2Q0Qq0TYzlVq0K+ECKi2DivqXUFCNyWeiMhr81GODkvs7Z4BdBaD1Ny1FaNJ3vIKwsrJs1c5mlbGQH2Vs/I7YadGCA/0T1n0ZsK+U8Pm7tBPZqc8soppE+69UrY7Ezp2niek'
        'HNv8LQ7LoJ3/9vg/m9ETTnceAAA='
    ),
    'review_panel_review_css': (
        'H4sIAAAAAAAC/61ZS4/juBG+968gBljEHlga2e7ucSQkCDbAAjlMAuwkp8UeaImyOJZEh6Ta7TX6v6f4kqmX7W7k0i3zUSzW86vil8/o3wVBv5IXSo5IkFRSViOWIwmjEos9OuAdQTOuF4Q/xDzWU5'
        'w1dSYW+jundUbrnf2V0TxHuM7MD5JSARRFiH5uaCkREIfxB4SAbk3KPwnEjjDE9qQWaKbHwlSIeajZKgjO4KgjKliZCYRh4W5XErRtpARK/VPsuECCZrDoZP4HqCYvhCOsTrU7aa2nMEpLmu7xtjRn'
        'ER6ifwFdoAg3V6S3LDshClweSJ0o7jE6FKwmiEokJOZSAAkmSIZmofmYt2wJXJHLmUKtB1paAPq0EP2TyQIkB784QSUBYmpOS1yknJWlvsERn4SResrUvdirnRXuHlQKUuYh+vzlIeQvx3MQ8JegpD'
        'WJXzCfBfpznujR7c6OaVnbQdHUezusPucJsK0nKlazuKH6vzjglCy+//INvoNfya4pMV98I3XJFn+H67ESi0W7TlHYMg4SjZcH4JeVNEPmBMvaPNnidL/ThhS3M9vdPKkw39E6Xj7DxigxVAKOM9qI'
        'eLk6vCYVrYMjzWQRR2/qwoGS5jmj4lDiU5yX5DVRf4Ijx4dY/UlwSXd1QCWpRJySWhKe7GBuAycsH4HiAWfKhONl5EbssVsGuqsm76CPP1rNo5aV7mbLpLHdlk1aKwqB5naaPV9INdid5SuOWpaBWa'
        'SEkrKScStIqnSYNlzAyIFRTVAJrSB0V8j4Efb4PKFidbZCj5Kc1TIQ9A8SLze9ZWFakJf+BbYlS/eJ5BhMUQWPWH/mjFcoXD6JDl8ZreY+xd8wpzggr2CLGcn+InlDfrentFRiziSWZPbnKCO7+UXf'
        'KBTN9tyn7rO/Dp8OxhLiJVqi1XM0ZTs4leKq/VhtDNWt4kO7UynILEHF+uxxogzKWfVKWTV6dqLVBJwuV9b6kLL9AatHFL4EadG5s5BBTUgm7MWPRsFfo+gNuR1s399REb4jKuhd2VWzCdl6iy1TYs'
        'ooPAkslSa62xMIeGCYgYoX6vJhtCZVz93Xnm9G6KkVY8CNITuVaCZCfSrh50FggTvv8AtpDvOOObLaDbt7KyoV/sHGaVhJ90iYUZ8PUNwEhf82pCGZjnJ9fwUCeYl3gcoaHxLnRLgd5/sy2hX445TA'
        'S5JreSfHAuKUVhoBg1feYQyZVAd5usMfrR/o4P728PDls8USNnkF5tfZGP4yin5yHALpEh8Eid3HJG3r2ZauLM6SvMpAB9lY3aMjumcQ3TWuV5qykwl8o8370kPLR9b6+fO7qCSAXiRNcWmvINmhQz'
        'isstJEmxxXtDxdsqlKx93LwKEMyOUlO5rwhuvTUcGPLsUSwEFQt2Zo7O+qlFw8sxTwvQwp6ZqdFeOkTUMQIjf+xF9FU8HcPQbmhLzR8KET1SfyrAq292RLn5EPJcMLmd8UoPy9R2wy5ykv0bja+oj6'
        'bo/ecZol6k8A94IR8E4QUlPVItYpD8FdKvw6ixbLnM+TW6jM08CyvXlOSyIcrDGxd5KAr5CxhKtpobBoveGrSnhRD8KMu+F73M6cg++Rk0I6XTEh3EjWGodvUppTHVCg7GAcazVraNZC3psO7dvhFg'
        'N2h9GxhHC5hUFKYKQczNYApdEEc2R8D5yqDNOR9uH/FCAsufod5KYShiUlCKmnAYpOzG5pUw8WXxClXZNnvailNW4UHa++PPa5G02KPsWMSExL0QagHtgDy7jKfUbK/rzDHPoQVdKdBz6iC70wL26C'
        '0mdnkSOhzc82es2d1tl14C5DugQ9D/xy3GQ87B1FIyWKKwVYeX5Hrah9bVDtdGGM77SP7vq9wDQd8derS+HDSuN6B06EcDXKqOu1atfw7gJaJkyjpR+DjtVQNsxtloiQp5LEGRYFyRzbNVOIBkROsj'
        'eVHvz2QKy7E7ZF4DoI3V7B4tJpMN2RjBGRICVsVDfVlnBhJ5RGdd7Rmm8V/RrrCPmOLJ/oDGlFvAyfnhKAYNs9lUFL1PCslCZZkxZv5lCAIwD42fGeSK6SNdJ/IJbDKKi2ll4O0oCyq/n2FLawH7UP'
        'GHW2c8Zkc99mLFkN41zSCKU9UpJUunhhTkjP/mqwLQ906x5EhEzuVWS0C0Bo68ji5vX9bDZKaMCDdt7p6D+kUDT1/ty9Nq9wOU3Cv0GIFQueI2mBBhV9ndEaCb7bLkbcBjDJTwuNkw5YpcJ5n2p2P1'
        'Ubh6dJ6vsNnXKkbWW6Zk6HaxdxRkziwCwyFADp96dE11VR/xaw78waqVt4q8mCzq4IWJ4LIuPAhK0OITA+z7D9wW4e1TF0WN9bf2CSnMcZTzy3Uh5nfkKtks5gDAriAD2CJOaDZIQ2nbBsQ0iADwcI'
        'oOIkwLQXP8Pt9t9w+l3//AXWLT59JztG0H/+8WlhFgUNXQjQHbgZp/mwGhgxT+v+GclxU8rOLVEI4fN2MjJh2ZXEnUXpoqelaxV2i3wnWqE93o4FO1+BL9o6O4DBNRFvd0NtlW+hwdozJHV0aFv8Z7'
        'jfEMcgf6XpnnTWWUzVXQaC7K6yyLV3ZxWIwSux3w/wMvXz44TwjENOoISbmh1BEa5kH+/qPZpuhkrpChAOUt9ATVPYDGp7zZ1J9n327mhRjijX1o/2kcS8JBjh4j0xTw55U5ZIi9gAA/dksWMIxAoo'
        'AACFqz2BTkbuycXdulPxp2765lG5S709iX9chZtr3jZuMB1mw62s728Tt7uOxench56jFYy3AW2vFg3AyHveEZ4/JLap55mBUz2oxzxPxOuh0gYNt+luS2sicMlwx65D7ds4e9DwZXOf/AV8e+d4YC'
        'CZwORXnHQMoNsD29PU7AyOn38c87s75NQlrGC8wXulwlX7FVibIDDWMx8xRSQgq9oO5NFpMRrtDlakbi5IghOIF/SFXObaKrukcJCRgan3+pC9tyGOXTFh6/UARtVbwOBtRm9DIciVyF4Us65ic6EK'
        'xZtu+HinF22uxRpbV2OeBRAEOe7HCL8Pp4LWgNW2OXehgcL9SHfk4W8VyShGswtA+6oag/MzeG77ZtnPSG/epH4fu4To/hRyMamt93Vt+KMBqJifXBXWZiOExh++ot7Jbf/ef901evQXLPy1nfc43Q'
        'DqU+O9/tCdTRFfPFGfZjZK03ukXY7uimtZBGlBy2y2nPcC+ujL3MTWON6SXHXPnaSxlHyWYYmDco4+oU/XTn4cnOy/+GyG6vA3r9qzF1NL1tfZS+55YxitDm7h/9Ut1q+w7AzTCGHEKPsvJF3RmS7B'
        '82WXbtjfgZLc+pF+e3R389sjMdm9nIILA1x6A7lcy+Tu/oOWoTcOxenQte9odKw33RaP3vfOZsl6M+yTtKfX527Lx1emBwffGfre2lhsBRanDHNB5otOdF750RmoL1yvcDF4DxsTuPcMt/BfQibWuu'
        'mxyuHt4X+JUbZ8IiYAAA=='
    ),
    'review_panel_cards_js': (
        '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'
    ),
    'review_panel_review_js': (
        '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'
        '/uFl9nr4vIenfGoONOQhz+f5YkOP3LfAAA'
    ),
    'review_panel_pages_task_html': (
        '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'
        '6BSapdAAA='
    ),
    'review_panel_pages_tasks_html': (
        'H4sIAAAAAAAC/91Uy27aQBT9lStvMAqBRXcpD1WpKlXqIqLNCrOY2JPgBM8gz5CoSiLRUqntqjv2/QOKgqBQEqlfMP6j3hkbY5SULNpGalgg3cc5c+65M240LIh/bpuSsE5l+HYHHCt6p2ZqqhZRP3'
        'qvpqBu1LWaqIUaRh/VLOoXABtuoh5mv0V9NcK8bos+qzFgdqgmjlVASi7oM/GcM6o5kWCI4J6axs1f1AzUJCZRczVG+jHCHJYo4h3K3hBx8sJvx/hRNFBXWYYPSPhdzcEwX2lx0SDLgODdtbHU141j'
        'Qch5sM270uUB3SZdz5egq3AukeoSogHgMRoywv95IkP9QPwnQzu415ea0YfmPELfU+QeOaLxNNh/HfUQv8C5hv/hopoF+M0TMRHIFoWAhCcFwDSQI+KzO1ZgQpwSPExs8lrHhlPPAYeY3WiTie4wIy'
        'eMKOBs6QhhHrSpTPS6LZ/RleJ7LuXDTXrrBpliB4MHtCFZucuZkIZUQAVsj0hSjKOLC2g088WAdOwQKtVYl2OVCbRCeljJlWqu71UcC7aAMpd7dL/+cpcHHXSESTssYjWPNcfKVeMm4WJW+rJNNXem'
        'oVwiVdA96RmiQxh6ToSoiO5BFi8kkQbvWI6l4Zg7paHnuxJqmuTnBDLtSSkPOylAn6f5kTVfPOY+szFzEOrw6fJ6/IEregOP05n0I4HZ1pPV0cadVL2ef0mWdKXiPf800R7ys2pZW7OiyQJNZU1wJ+'
        'THVMvdWj3hv6VjfXeGj9Ez2K+/eo0vzm3tkZAEwj5PNBQM9+WtFUo7fu/Ll422rbZYLuGh/8aNZvMX1CFRn+AIAAA='
    ),
    'review_panel_pages_dash_html': (
        'H4sIAAAAAAAC/9WQsQrCMBCGX+XI0pSK3bXVwUkQhKJT06GkVwyll5KkU/G53H0yU4IOQicn1/u/+z/uypK1I0mnNAFppySeFHXcxJMgANVys5aqicGgGw2BYPB8QFbDzWCbR+neh7kfJoAkdYPX4n'
        'jQ/aAJyb1XE78V7QJkJXdcsGA6D0iF1r1gcaCytPbc9mN2te0W1XNoF3svPhVsBdOMbSB03b89Hvjp/Ln0319QVS+Fd7tBBAIAAA=='
    ),
    'host_scripts_review_server': (
        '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'
        'A='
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


def write(path, text):
    backup(path)
    mode = (os.stat(path).st_mode & 0o777) if os.path.exists(path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="")
    args = parser.parse_args()
    where = lambda live: (args.root.rstrip("/") + live) if args.root else live
    plan, drift = [], []
    for live, before, after, key, kind in ENTRIES:
        path = where(live)
        try:
            text = read(path)
        except OSError:
            text = None
        if kind == "delete":
            if text is None:
                print("  [ok] %s already deleted" % path)
            elif md5(text) != before:
                drift.append("%s: md5 %s, expected %s (42eb31b) to delete it" % (path, md5(text), before))
            else:
                plan.append((path, None))
            continue
        if text is None and before is None:
            plan.append((path, payload(key)))
            continue
        if text is None:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
        elif have != before:
            drift.append("%s: md5 %s, expected %s (live) or %s (installed)" % (path, have, before, after))
        else:
            try:
                plan.append((path, patched(text, json.loads(payload(key))) if kind == "hunks" else payload(key)))
            except ValueError as error:
                drift.append("%s: %s" % (path, error))
    for path, new in plan:
        want = next(e[2] for e in ENTRIES if where(e[0]) == path)
        if new is not None and md5(new) != want:
            sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), want))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for path, new in plan:
        if not args.apply:
            print("  [ ? ] %s would be %s" % (path, "deleted" if new is None else "replaced" if os.path.exists(path) else "created"))
        elif new is None:
            backup(path)
            os.remove(path)
            print("  [->] %s deleted" % path)
        else:
            write(path, new)
            print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, before, after, key, kind in ENTRIES:
            path = where(live)
            if kind == "delete":
                if os.path.exists(path):
                    sys.exit("%s: still there after install" % path)
            elif md5(read(path)) != after:
                sys.exit("%s: not the repo's file after install" % path)
        print("installed: every file has the repo's md5; now restart review-server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
