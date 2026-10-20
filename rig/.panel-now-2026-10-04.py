#!/usr/bin/env python3
"""Install the Зараз page (slice 1 + 2b of the panel redesign) on devtools (LXC 109): the panel files, review-server and rig-autodispatch.

rig-panel-2026-09-30-one-place-to-see-projects-tasks-and-what-needs-me: the shared state vocabulary and CSS, the
theme (system / light / dark), the phone bar, `/` = Зараз, `GET /api/now`, and rig-autodispatch's `last.json`.
The rigcore half goes first, by `devtools-stacks/rig-core/install --ref <sha>`: review-server's `/api/now` calls
`rigcore.panel.now`, which only that release has (without it `/api/now` answers 'not installed', and the rest of the
panel is unaffected). This script writes files only; the restart (`systemctl restart review-server`) is the operator's,
after both halves are in. rig-autodispatch is a oneshot timer: the next tick runs the new file.

Each file is changed only when its live md5 is the origin/main one this script was cut from (9c47a0f); the live md5
equal to the target means "already installed"; anything else is drift and nothing at all is written. The change
travels as anchored hunks applied to the live text (an anchor found other than once is drift too), and the result
must have the repo's md5. A `.bak-panel-now-2026-10-04` copy is kept beside each file it replaces.

    python3 .panel-now-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-now-2026-10-04.py --apply    write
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

SLUG = "panel-now-2026-10-04"

# (live path, md5 before = origin/main, md5 after = this change, payload key, "hunks" | "file")
ENTRIES = [
    [
        "/usr/local/share/review-panel/panel.js",
        "15bbb7afed13ce6d454f3b83cff1329d",
        "81893c795a849b1738ae9b265cc6384a",
        "devtools-stacks_review-panel_panel_js",
        "hunks"
    ],
    [
        "/usr/local/share/review-panel/panel.css",
        "8efc24f94aa62c2581f7e916ef70a4d8",
        "3692b5d2c3d21da335c321bf98581b3e",
        "devtools-stacks_review-panel_panel_css",
        "hunks"
    ],
    [
        "/usr/local/share/review-panel/dash.css",
        "3c7e1476f0e55d7e95042330d7258522",
        "8cadf833adffff2b61a85f3319905e2c",
        "devtools-stacks_review-panel_dash_css",
        "hunks"
    ],
    [
        "/usr/local/share/review-panel/pages/dash.html",
        "085dcff5162780826af8b02edd2530fa",
        "993b3f794530a439aad3a167ab38f79f",
        "devtools-stacks_review-panel_pages_dash_html",
        "hunks"
    ],
    [
        "/usr/local/share/review-panel/pages/now.html",
        None,
        "13f631f5335e9dddad1d5a853b6d0cc5",
        "devtools-stacks_review-panel_pages_now_html",
        "file"
    ],
    [
        "/usr/local/bin/review-server",
        "1dfecc8a923f1a04cd208d51dd493985",
        "9fb62e57bf2b75665b73bbaaa7666572",
        "devtools-stacks_host-scripts_review-server",
        "hunks"
    ],
    [
        "/usr/local/bin/rig-autodispatch",
        "c9d68b7e516a2f585b341d81e35a50c6",
        "2dc210dd61ef53b2282ac78e6e067c27",
        "devtools-stacks_host-scripts_rig-autodispatch",
        "hunks"
    ]
]

PAYLOADS = {
    "devtools-stacks_review-panel_panel_js": (
    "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"),
    "devtools-stacks_review-panel_panel_css": (
    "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"
    "f/9v3GAWAg1AAAA="),
    "devtools-stacks_review-panel_dash_css": (
    "H4sIAAAAAAAC/+1SwU7DMAz9FYsTQ2u3Dmli6Rdw4z44pI3bREvjKEmXwcS/k2wwxrQjEhcukez3np9je72+ARiUKaISQbKqerC792dTttwJaP"
    "ZCeav5K2s0tZu6IxMKr96QLeZ2dwwjql4GtpzPTzJvudm3pMmxLXe3RSHUMDkTV4ujh0Sugzx5dBp3dc8te8i1U1BEl6L8fLOhVAGHfcPbTe9o"
    "NOLTIlmintQNOYGOVXYHnrQScES1MvgFFo4LNXq2Wq2Sj+VCKNOz+6Sokqx+NgA/W60vv3LZTZrTlVF8MWiT8PMSPZGYvMOJ0HBxwUiZcwLpS0"
    "LkzuQ2ZncwPmkKoDx4dFsU0DkaIMiUkOTDNI0hRQit5C5AJLfxEFWqaggifwUaA1B3oBgMGS/hMXjQ2KMRuW5Ho8tDyQYKs1rgFKJUrcxwlDyA"
    "Hb1M3rmKoHYc0KQc9wE43K/SqcBWYbTkQgl3s3wmuZvfWGI1P9vh8rC+myn82Un/7+PKPl5ePgCasNrVZQQAAA=="),
    "devtools-stacks_review-panel_pages_dash_html": (
    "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"
    "7+uVnw4VleP71Ym7yH00Krlx4z9AV6T2ASgAAA=="),
    "devtools-stacks_review-panel_pages_now_html": (
    "H4sIAAAAAAAC/7VcW48bR3b+KyWtd0V6Sc6MHTsbjkaO1hfYWVlaSzL2QRIGPewm2Z5mN9XdHGoyS8C21vYGWNjBRtACGySLbB6CIC8jWbK0ug"
    "KbP0D+Bf+SfOecqurqZnM0FhA9aPpSderUqXP9qponT5/wk16+Pw7UMB9FZ67Gp+mvirx4sHX15GT36skzp0dB7qne0EuzIKeHeb/9MzxHW34T"
    "e6MAj/fCYDpO0vzqSdVL4jyIqe009PPhlh/shb2gzTetMA7z0IvaWc+Lgq2NlunX7of5Vi/ZC9Jl2r0kSlL0GAajoEQ/CgfDXPleurvcaezFQd"
    "TOk90gLvXZ3v7l2fPvntu+fOEX757f3l7V0Q/63iTKs9q+77z73tmPz12+ZLrnYR4FZ+YP5oeLT+eH8wen1+QJXkVhvKvSIELvLN+PgmwYBCSk"
    "YRr08Wwty7087K3xoJ1elgnBrJeG41xlaW+pzSfU5PSatCjanvHG42j/7HgceKkX94JGs9SGhsbF2qvqQhztq3wYZmrsDYJTGRZ7P5nkHfUuZL"
    "+PyY7GSYzpqgYNG2Dlw3FL9bzUb6k0meK/MB60FCQWpC01DLwIq6p2JnmexFkLlAM1HoKC2vHS5tVYKcVD6emdQpMMuhT4ahrmQxXwoMQJSIRR"
    "rpKYSIw66tW1q/HIC+MO2iYHI++GKFB3440318c3ZlfxIklG2YEfZmNMoTtIQ3+T/mvnwQhP8qANvZmM4qybBpBK3vAmeQI1i6LWKATpGw38aW"
    "ysr/+49drPQLLZ2uinzebmwBt3N16TIXIsU/ADhnjdkF53if3N+MbmyEsHYQx9xP2buPegu3E7BKGsC0GnOYb7+1Hgh55qFJP9u3Vi7EDzUT90"
    "acQZcT3wJoMq1+ADc9oce76P9ev+7fiGWt/cSVI/SNs7CRZv1N3AsyyJQl/teWmj3YbqBs3NPrS/nYX/GHQ3Xu+8IWLhAbqRl+VtqEfkH5QJrd"
    "s2qrNn+ehHwQ2Rx3pl/j2oW5BuUoP2NEUL+q+gkY28KDpgJ9AVzvxwVGKMZkauox8lU6HgxfvTYZAGvIjJ+NhM6Paqk+fRASSr12F9c0mar2sN"
    "0Y2Vd8AM9b1RGO13J2F7lMRJNvZ6QevSex/iun0xGEwiL219GMRR0rKvSxIGU3w7Dci1dd9cXz9iYl4vz8ozK4uQ+XyzonxiPHAO2iWc3kn8ff"
    "jQ3Gsn07i94/mDIKPnsbeneljjbAv9YMwq9PUV3A9eog15TpiobkaGeoYs/vRwgxoPN9AQ//GjsW6UTXboHVR+NMbrcfntFEaE2VELfVm08cM9"
    "fj7cxzPcFE+l7xiWnfG47JOUl4ZeO/J22PfKM/ac0lX4fI3bt9mTELOvVYnyG2pkmtiBKxOi93GSB2V+pUmQ8ozozzD0/SAuc1E0ZDPn3nicBb"
    "08TIxwx+SBiQoWm/rrty9ofH0STIIf0DrJvazS3LB6eo2WWhbdBhZ4k3fCXt44oJaT3a46kBHibQ6AXXX15PwPJipePdnCC8iLH//3/Jma313c"
    "nt+b31ncnN9Fq1uLzxe/W3y2+EYtbqvFN/NHaDB/Nn9KLZ8TjcWXi68Xtzpq/u/0EC8f073tNX+Eh9/Nn6L3xhtq8VlHRpyMod2Bz6M+Mx3n9+"
    "kKDQzDvMDc5o9g6gneHi4+nz8UEvzyknB+EM8URnkIKg8XX6i/PsC46PEYTHw5v6++//QWPfgUwzyaP1Rg+Xe4/NbMgS/B4k01f6AOdmZCP04u"
    "2uFvW9JMV3Oi8Oc+biCljsO1N0ioEzh9Nn+yuKlFnAdjJqXZUGB5zY6FxCvK7EQwEvh8rEWFpGSSiajkLa/PExKZNPDibBqkTFzePad3i9uQvx"
    "VWMg5ipwUx8VC/tWxH4Z5ohwjyPonxINccXp+EQa6n9XDx2/mhOhjN1OKL+V2WNqVZGG7xKVTkWxKLWnw1v49R7pNII2lpJDHp7fI45U6PHZou"
    "W9kuS4boQSqQtQIL9+d35veNfPJ0n+nJvCH2xafqRwee5nzsGfGhwSHUGsPKGxh/ktqeTzDrxzSCvBx4ewHUlF6n4YBmeA8Gc5eU2uEuC1JKpJ"
    "nBz6BvNyG8O6zNmkw2TKZno8iO8oisTtRYMTVYVakjHpDcY809nFOg+6PxF0Kae6/u5prPefg/Hvw/Kq1dRQa1Bq/V3VOLr3nZHiIl7CEFbSqX"
    "azZjCIkU4H510R/Tu0OiT2ZUEumzxddwEH+ihWFje9hVf/0fo0h/fUxWeJun8406uC4a0EKLZQWptM2k7QHcb5DNXBukJ2bqmwpLR+3poeLGs6"
    "4MdNvScPrqKPcxr/1FWnvX0cmy6DbvB5Ff16pFknhMMnpaL242EdcYeVm/Nm6zs8zOO8gEeCH/WXSc1+P54iZk8ahETls/qWuV3Rc5tG6hd7rH"
    "WW195HmsBTKbNOaha4oVfj8yDoOdFrsrEDikrqURLhl3wO2qK144qCmvabbdn2hr+reXkiyN7VdJ/SfbIT1scYwjqk8kbmGObPYViS9utpjZ+V"
    "9gE9/QW8gOuR9c6Ew0AZw8JsagrZ+TnqEe2NYNOs6kdtLA29Xeu3ZlH8Bqn2MWT2kmMiat8B3Q/o4fPpIpuYT+LOM/4wgAqxW7rciJKN0lY4cR"
    "PmSj5nj9nC2UOj3TNkurcRuLTDGfeCJmwJ32YJ/i8it64M7K9/YR0yTg/auRwlLsPCTDpKnc5JinI8ZzGVxm5RJateBuSPu6SDweyLqRUbqsDT"
    "S1OmE7McbGCgzwhGRdHvaQfJuwqAk6Q/QS1EX9Pg/zJ+utOFm4y1HkMaT6B5KlZB93aJDDusV/LjF08RWGhs4tbsmQzgDOsBmq995w24xcq02U"
    "WjzBFJ/aXAvkKh3/pAP3E05DDhdfKSzQWpD31hAI21SxU33joUsHMEy/UzFRJ+CeI4crC63FubhdGKAbmX/Pa2gSyG+KVXwGs8pn6uPLb7vjMH"
    "bhxO/VPvEOTYByHfJYolr3KS8UNip0nBG8iR/m25MYVuV7OzptXjmMDCGK8x1efEqTnj9WTEWGqiPojOdkeStWrkj7yBMUvszpSQ9gfDodqtXw"
    "m4rXllI8qLVCW21ouhMtxFMyHtJzxLHFPxU1gXanJNSHToSDhn9l0ula53vLXToUZENCO6xFSxQiJu+xsulgXfa2Tqot/Dpk9Ky1Th4hQ5oLOe"
    "yaGTm2LRm7XyHozGAS78ZHBWMMc19L4jl5VTJtMva7WkjkTimBYr+sF9Gh6YbS4b5OfbmSUEzrCekbeaBHtuUQTigPpp60/i2VYFLaDeE84z2P"
    "Q7hcyVMzN55DjeeRVlnsjZG/5jpZf8oyeqbdiHjWxefSdBRaW7yHpuRAHomjkwrw6eI36P2tyHaI6YZ5pqsJiqFPJOl0JsQtTM6jU4M75DaljC"
    "iYOzsIbILyhXlp5mfys5L1kH+5VW53Kfe0iZtERTyGQ1UYG29TrW+LZeO+uTG8I1Edb3tANmTYWySDxW3JFUgdHktwmz+RlmlAEJchJ7opb2LA"
    "tfzcMS+HC4YF0D2THAsyvkuRmkoofjWTQM7xnVTRTX9oWDuL2lbKpTdOkz0UIemMYOaBjUlmMhSVFFsmEgnOBtyyciyeHoxORgGvOCfh7F9I0D"
    "dXhG/hs2LT5dr1WcVqUauiVpw5Q4vLzRPRAb7rslyclOZQsbXc4wzrkJECS8eSoBIzDKpUbK1Z1wEC7pV7kHlRJqFD7zK7bgg4PEYIsF2vO8jO"
    "f/HqfCvl53WD7BxQVvotr2hRKw6h25+zA3ziZsj87kYBQ+DNV0W2cH2bApjEin9xCDLEQgw+ALYCc26VvO0DfoWwSxlroWVPGKT40ikfrm8Pjc"
    "n+uYY1GsV4Q+HG2slzXV0S1vQ7w6uWPfsZUuhvDCwhApIxE0d8f9R6j4TsLybZRkVC1JLtKOiLtUkF/JDzuM/ITUQzho5GM2lo7VKny/d0El7K"
    "Z1oliCR0KvdkuwfcVhjnFP87aqnsFOFG1SsH/RmLQyP+tL/kErwAwOciCngAtzwNazXCoQxwYbcQHblnpuqwQahRykS2+0BBqbFDlx4JNaddwb"
    "nLwSPm6h5xoMePkonfB/LORN+2d+rsB874Uw8bkxLk3dRcOycy+bGWuG75cZyH0VF+7Wjxg1AoAScvxNAv1EPy2TvcpVAOUcX+dgYGtBpZiOQZ"
    "Z7XkZFgFNLrURwYfk+dPDQh60BMNokBnYsSjEodj+F/2HQ8k8ZLqj1InKSLuciC9xwXd7fldlKOhO4fBBIDytm8C0yq8QLiTxnD8mbEtPR3tEu"
    "h/Ra5M1+o3yeJx97lBBB5x5anDnKE38NIdT6J13dCU3Ui1/Dlq8CcO7wmrKXlBXaWrwi1UjHRSArnvSJ3l5BgkGmlnHcd3epFMiMW7FdnUBPLb"
    "y1F7cSAz106+NsEWjBdGtl64BeKygI8rybGZ+WMGDjKzUjP+n6DaZdD+fDItofW/Gno57eMOscscxNA95cW+AtyowlxNk3Q366iLAYwU29uZ3t"
    "QFBJ8tI/D6sg54Z8SoHm8nuJhiBe0u0/4z8ULXhHRnKunLhnY6iVt0Uwern0+ECFOuQdDxpwye098jgHO+qQXN9W0VL5erMkJOf+tQcc/MdxkS"
    "5wvGrrE7SU0Y4la4psCAZxXgW17r9jVQt3Zmqp+kCucAKjA3X9Ti23JVwbb5ohbSpls1Gdej2VTqI/s25BwYmy4VJK1sk1WANV3WtarDpy/aZr"
    "K910gDOoYSpJlGorOmovhAo8c4kYADE9hzjbWoISieZ+B31OUhqTySPpLlVb06dKG8PgUjAn4h9xa/5O7uy4xfvhBRXoKSyfZ051VQ8mU2FLYT"
    "Mk+scD2YvNyOz3KoOFFxMNXyIVnsBKQlpLCY92rEmOjZTDolsiielej+EhPWOM9ZyzwaFSZldTT1KBSYeJbVWAkA8xLzmqzCfc+XREAzccVQB+"
    "/KIRpeMRe8UiNvX8Fg2G8BOo0dBBee1YNvGmFq5LtejN2SjPUt+E/gkf3SYEsYLXWg1E3x/rKeURD76Ift/mi/oy4lo4DO7Aw98Jcozinh2lfA"
    "rJcT3ODkEBGCIxzTrDKIJF/CUQsBkshAepTAdKY1GOlZV1q0zhlknU8D9EpNXHgB/lkiAZboFa9Wv68tzlN9hExMOzdQ1HHQzSpdeQsqeF8Hap"
    "K45Qm1hmd+KTxTFi0O5PiUcbZLaOYHudIFLynSMfDL0myA05BWQ1Vww0e3qPHL4JUryPpMlTvgtodjQj8UoSwRdmLrajCyul5YAbxRo8QPSvgj"
    "REdAGDwfZzeUyEwinzW1xT6WrtiBDbXrqsEVz8slWU3Z/l4AGpaY/GQC4xSnAh0lfT8+LFgiRPZLkp+mYY4zi4rMyA96YUanPfaD/BgAIP6o4A"
    "Y8ULRfj/npy+NCflXPVIb6Jhkd/TNPqvgemQiCkzyooHl5OELAPgrFE1tfieDpXGkZwGO9wtKtgO0yUMXxyIJEFa3jZDnXgdVPgqyC1J0PbuRQ"
    "MJg1Oug44sJz/0DaIJm2eWkKCK1Uq8E5GtagcvyHDnTCN+x4HOZKeBy3tYjbUvOWnUMatKkPOXyU2NkLADft672BJwKuQmslPedofjwwLQ4CH0"
    "5OjbHs0ObjomeSwh4LNjOPjoTLvHp/tISOfURHr5aAMQa0DCJG8JNBwIIbvWjiy3o7uNdFbt+WpIF0JksS/kvZDMcG7S2qkBYpM/rBmsvYFU6P"
    "5vsVwArZVKqua36XcKqP+FQYO0RSs3QvKCNUVHfQtWQvVVSKL0qxqcXFyioMCsf1kPKT5jHqhIOPUJB2CXlCFpNMBkMXdqJoHyU6MpQRJ6Hw/w"
    "Q2ycOXhJnc0ktsURthPcxENrlKjscBkzKqZ1Jepj5KKiKXVcEkT8m1omPrq9EjWmmuyuPdzC4Ho0YhssoxpZbwkMa1ZEfjQ+QhnSqhFhWieEYZ"
    "jiIUhGtvtgE40hWgj9DK5JC5fr6E8gRFsk6B07NyqaA77+mk0UQcB9Ghv0s4jhMhfyiMcxYGPkl7VET5jlCquM2suUkHMbE2CBXnL/xKbakDOs"
    "ILL4lCpKVsCY0ZZcFs0zSd5D00DcYJfNfWGS7x3gGzDXnyqsJp+PUmzjR/cOnCpZwKtkazk0Uo0xsbGy218WbTUgrjyxCHSwwuMW58iDKrI8fR"
    "FV9DN2Jf02/zYB3kHo2mWpPBmgVJnOoGPf4ABeSunjzNB7/PoF7+qTz9KT1cM09tP0A36IdYTMGJutrLLRaHeosTHdV1WBS2TMNX1ZvghOkrHi"
    "5vYGm3GRMSSa+tKS6V4WzpkwlUZzCojE0QdbOfdfi1fDGBNCSI+qpBJ9Yn+EYiBJsEKKTolcG5IOqRuZ/95QfsVHWNTNnxaAx2gKvBtXeuxv1J"
    "LMd0adRfYZRG2mSoTqa9h0mn+DrCQzTs4Fx8pn79a3VAa610+dGwr3vIfZsa5ut5qEM1xnT1JAfISRqbKcvTFkJglwQLEpLvICuLm6x2Dg1dYF"
    "do2LL7YNRVex0t5JaK6I4iRZWMLsIrZExpXiZT7cvhfamvfoq+HvX1cvpqIi866697Kr146csy4/Y4Lz8jJSgtyPvQyPKCjHs5lkQsQL4sKdkA"
    "7qFokCdjlmu42pngrH3elEGEBgcbULmSdjggYx+0Q4VLdK2DL1cQcho/hwMJvLjZ+STBIGAZCYRoqaHBnxxt4eHaWz2c6uZZBTFN5+OLH7xtvu"
    "/ByuKt248/gsLQZHkwFDG8IOs1zHoEYxYpAo2eBbCirp3HTFsQLFR6ax+3gpwFUIlePBkRP/SouYoOLQyyLTg0Nuhaok59WJA13ZYpq1IJlHb4"
    "a7Fa8iO8apgGLyLjTxAtoSfbmTrhuKAKSXZGbuMVZK+ZlTarrHUWLfHZUNhDtJZz/KfkID+n1VqVxSER1VNn3O8MkjHzYRfI+eCBMhL+NmTrVL"
    "vd0x/cIPlaotjcbLfHXX5Mms+DyHck0dYp25p0XY8vHxLUD4svaM6c9uSrOOnMWiw9rciwAEjMyc+J8mp5eQ5V5u9tfLPW0Ly2dAHuOFHqR3oR"
    "DrYFBn7LOn7EoIaj8oJRY67oI6thxqS5VGfUEOt9qzw1MqszvPb2mxK0ciZFt6Wlt3TtkIZ+hz4xqQ7gQz0GrpCokcvnMqVlBrk7e4BSv2JkWf"
    "itLXIsXIrhbYUR+h6JVlGr404O8Hz31IsWVQcenfw1i0U9gvk1rfmSBpSdM0qeC/2G73rmKdya3yFkg0IkeULGHgQGuXpy5jhBfoTmu5RIvPPB"
    "25c7k90ru9dgyFsKXjzo46M432lPxKg5dcNEphJEphI9ICC5UhZXIOfkWjFz01JStp04Me3QVYu+wMssRtwFFbnCd5cWHqanxR0AhZyeTKhcwL"
    "jI9Br6zqjuTDso+edjramwmHbkikQjlpIJ0jHt8MVsScB+6k1/JXj6spiN9PHJqAhdf9FV5CbSlsAQai6DgGFRA2c7gVa8qxoikWoDKm+lQenx"
    "x2PSIGeYHULAENNKrexGI8WIXoc328Df+qx5jbuG/UavQxtkTe7fGU+yYaNEgTYlCgLUdKaH5b6cAa3s/JHNj7g3Ny5158xnZfdLNi/i7tx4Vp"
    "40i7bhd/SXcJjblWtNk0Bwsj5EIrYXRNqefRY3tSs/n3ppbKLOK6TdwgEedUIgV+n7lz88RyUArJjXs0igmXcdt8gDi1V3zIUqXAuYhRqPhS0d"
    "JI0HGUZCzXBV8RwyPXbqw2rwLPIjmUCNCg/3V6uvWQxtkM0DmT+hKeW5k8lsamPepEzRUNNWtcUK6rtuAWAw5+uOXOvoOo71FGVGCBOnEMUQmM"
    "kVT7JSTDmFEdkrU5yVIMIRqqCxEw4ch24cb9lflYJb0RX4VSF0mVcRk6z/+MlPjLM7wcrjbFToUCGLCbgDH7fGtuNxIivlOmYeiCoSUX7EGfIp"
    "k63oj1wZliKQbinEiJSX48uSdpT06sC1qyzQCzrc1oq5G+xbZeE7bTqMRqMNpEJbPXDETbfYcOBqY8q62cytQ2lEN1ro+2Vlfp9ZNvpMOmW+eC"
    "2r1ZJTsKanq8MooM1frkFYteVpZXIFXi8+o3hjoPqmISKTdeD3YrqAZKiqtEVZZZBi08ASq/Vab+kxSkC9GcWpv+yAqAMosNS5uiViRZwp8m83"
    "AxdT+yE+60gdwfgl5dPxraRt1vRUqVhASquTQ5PDchpYtS7dXOraZrm0WFYrjpRlL0nYGwV22dZlLXJCjxyZ2KJWJt6kpF0n3HSb83c3n6TTIX"
    "Q4hN4Azepo+KpwkPoT7brAows//VobT31xqA8VGd1gXrFK8YB/waLLTMstpIibK+vXdG0LIb6+vr5UP7oxN7kBhohXw4oNIe44TWq42tGXPK1w"
    "rc8wOZ7Lei24caB7xnLPpqm33wFkmif0iy4d+Nl3PdpnxkwaNCrcZbp/KYjwcXeSQrwg38VxF/z4yxnVhbI0rnD1tnuticFaKmAYDj/bkQYj/A"
    "ZBo2m0nw3jF8F+4Dd4apDmGDh3TPtyVzDQtZaCngIYoP5cqLUYv+ta3AS7MNzhAvbLAQWiGbpRLzp6JQ8EuLT4ixEzloaUL7fnbiSxbCnZedpS"
    "F3Y+wfzIULIGTF8ecxs3Q5LP8EWPjVpu64eUCVrFM5/1H61557kF5HAd9jqUjG6bz/1k/IBzNH5gLJf56sof9sEsbKFoTv8wRbpBO+zXMCXucA"
    "Vo0NIY9o0dDOrq2PesuZR6NYoZO1YnVZ38oIsiTdrS10X8pR9wQGOG4elXFsZYDYR5gZpcUjSgE8ZN3lEdzZ7k0sWePQNmgwUzWtifcOTUhq4l"
    "5rG2RM2jY4t416QGHWxqANYmmEzU7aDE9pY64dxuOq6QHpOVNJHrLXlM2iS9jD0JlPTTKlKr9RISpNyHNJbOwRSwrWVxr8N7QE2lL3QMTSQEmL"
    "duUkCvxxq8TEyKuVfv0H8JFsv+fMxWQKwbU0rpTAQEE4UZ9ql7AM5IQnRXeEe+I70lI6/BFE7BD02ZJfQ3AJATJnfFzVGVmgKeLcMfZeddSLVZ"
    "i5K4Sq66NbwsOVXZT6/3qKQ3NGJNPk6/DlImoxsaMmjgDhv02sNqDz4EsDSyrFzWGHf4vURVKptUf5Kvgm1q6cspgiMGkAbFCKsiP29flzXlOm"
    "sKJ91GVca0Hbelrnf4olrjy2Y3NOl6Ry6dnLNBGyNNXfM5P+ICNiuK8v1vbktG1Qjx38YKVSnKmpRiIBmb9ndrygKLawQfUom0U8UUrWM5I5XB"
    "Sg0rQRiRL7PjK2dyg+PM63//wDwMdOa32gAG5Ql1HQ9uaqkBgVsMa4Ic8qpBkpokU38WKgXY91/+3pGGHHut1En6XECpUnIxuKMN0NqQPk7wQi"
    "PSJybc1K3Y9SsaZTptQywkVesE+OWmEHumHK2RXujHZiHWbaC9gYSCX8kZNHrHcuJniYGm1t29AR5ffgzo5HEtTx/ZqDO8htX9o73S9Xqv1Dw+"
    "C0MpVpY5MGJ5OQaW/AOHoOX9L/6tJd6ULEocfYjBVlb2WAOv5ph2j+wJJFPtJGYjztbWVJTuedHEVKUtt0TVv0XnFqwIo2mHqitTaGUkF50nG0"
    "JowsdWTqt1No7vf/v7V3hgrhm9nUw3oP3w98IbyHZfk2LqFc0evXTemfTYFr5pfbVKEzTnRphecV6FhdInofCpFZP+SprPk6qRrJmXHpf2u+j0"
    "bkXefIxEdkSBE0vc5YZN2sTu6v18+3Bm6kaXg4oAhT5JQTJVs9/GQsOq2Hs62+zsHetCkY7GELty9PktZY8ObNRum/JarZn2XNeua4rF+pcqcX"
    "msbXDlWkxkGdJ6NAAwFucxrvs7VeyP7cn+l0yG3v0YwSWE8wjPlIvElcvDdy+9LuXtwMK2+YfzqnGE7bO6xwjZyHq+VRHfXtGRGzRlfwgSrduk"
    "tF6qAj5U8qu6PINOl5UTjf6OIFX2mJIbW/sOWKVrQiSH6NAX8FEW0D21ZJ1P+TATC72HIzL0G37bHIThV+iezzUhudHvsBB05RxtmtlEU5WHld"
    "NTzoDmgfFtffFtfb0/BOn3DX7KAZo387mBfroKeKpfaz7LZNetz0XhcsJkV7gWuOrXA1ck5Ur4L2UBtYiSWaIJp46Mdy1lifKUzx04B6fcw1LX"
    "BKVM0Bhr35hcoctrRilMTVITJWvNgJZhogE10Gn+APmQ39AiWcHFsnyKHMKYRrVr+SBHs37ntj7HIts5RpKVVJIsm9yQlQkV18RsfC+VVsdMQ/"
    "pLYxV5CAz7hVkIHc57+SRocsToVv2OZmBy3DSI3JdxXAYXID3n9cHvKuNQdIwEgfjR0TK23EmuixV/D2dNz5370Kk+hxu0omRub8sPDy91tk35"
    "VzRXteaUeflQm/0A031lDwJSsnMuod9mprCjzwBG/KBR2mPEdyFVuM3v8MciJUCDuMRT4tFibieorzaYaqPyRJyGdgPYOTDJHhzoFzdzNxvLUR"
    "Jx8+f8q6aNA/nAslFCr5svAVQ3LWwcxoAuu3BufKG3kUUDStvkm86e42Z5y2azBLVvujjNZqkW3yxHTKOQXrYf95RVyyjx/IZoJQ7BlSIllase"
    "f0QHTBvCWvPG4VpMCY6zB6OXUW95VhePcdnN1Uume1e2RJUxFp1O9ghCbuhxpMHLDKb1U+g4R/WsLJIYJ59xiPWAJmaxO2HGhfJYjNUf0AZBan"
    "iZf/OWb0W0uIBKfUA/F4zMqGEARIL6rdXLFJp6MTACTs++QeddN/m3d83vp578P/XmE3yCXQAA"),
    "devtools-stacks_host-scripts_review-server": (
    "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"),
    "devtools-stacks_host-scripts_rig-autodispatch": (
    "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"),
}


def payload(key):
    return json.loads(gzip.decompress(base64.b64decode("".join(PAYLOADS[key]))).decode("utf-8"))


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def write(path, text):
    bak = path + ".bak-" + SLUG
    if os.path.exists(path) and not os.path.exists(bak):
        shutil.copy2(path, bak)
    mode = (os.stat(path).st_mode & 0o777) if os.path.exists(path) else 0o644
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="")
    args = parser.parse_args()
    plan, drift = [], []
    for live, before, after, key, kind in ENTRIES:
        path = (args.root.rstrip("/") + live) if args.root else live
        try:
            text = read(path)
        except OSError:
            text = None
        if text is None and kind == "file":
            new = payload(key)
            if md5(new) != after:
                sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), after))
            plan.append((path, new))
            continue
        if text is None:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
            continue
        if before is None or have != before:
            drift.append("%s: md5 %s, expected %s (origin/main) or %s (installed)" % (path, have, before, after))
            continue
        try:
            new = patched(text, payload(key))
        except ValueError as error:
            drift.append("%s: %s" % (path, error))
            continue
        if md5(new) != after:
            sys.exit("%s: the new file is not the repo's (md5 %s, expected %s)" % (path, md5(new), after))
        plan.append((path, new))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    for path, new in plan:
        if not args.apply:
            print("  [ ? ] %s would be %s" % (path, "replaced" if os.path.exists(path) else "created"))
            continue
        write(path, new)
        print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, before, after, key, kind in ENTRIES:
            path = (args.root.rstrip("/") + live) if args.root else live
            if md5(read(path)) != after:
                sys.exit("%s: not the repo's file after install" % path)
        print("installed: every file has the repo's md5; now restart review-server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
