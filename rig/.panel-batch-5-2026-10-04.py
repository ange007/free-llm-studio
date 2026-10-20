#!/usr/bin/env python3
"""Install panel batch 5 (2026-10-04) on devtools (LXC 109): the decision's lasting state, the reviewer-room link, the providers'
stale marks and plan refusal, the small leftovers of live review 3, and the queue hold line that counts places.

What it carries: the panel's own files (panel.js, cards.js, review.js, review.css, panel.css, pages now / projects / task / providers),
`/usr/local/bin/review-server` (the `/api/decide/result` answer, the room reference, the pending decision handed to every page) and
`/usr/local/bin/rig-autodispatch` (a task's older attempts hold one place of a project, not one each).

The rigcore half (panel.decisions and panel.roomref are new; states, inbox, now, projects, taskpage, holds, provider_state and
providers changed) is NOT here: it goes FIRST, by `devtools-stacks/rig-core/install --ref <sha>`. review-server imports the two new
modules, so it must not be installed before them. Then this script, then `systemctl restart review-server` (the operator's). The
next rig-autodispatch tick picks its change up by itself (it is run by a timer, not a service).

The live files are those committed in e8f9936 (what the live review 3 install left on 109, verified with md5sum on 2026-10-04). A file
is replaced only when its live md5 is exactly that; the md5 of the target means "already installed"; anything else is drift and
nothing at all is written. A change travels as anchored hunks applied to the live text (an anchor found other than once is drift
too), and the result must have the repo's md5. A `.bak-panel-batch-5-2026-10-04` copy is kept beside each file it replaces.

    python3 .panel-batch-5-2026-10-04.py            check, change nothing (exit 1 on drift)
    python3 .panel-batch-5-2026-10-04.py --apply    write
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

SLUG = "panel-batch-5-2026-10-04"

# (live path, md5 live now = e8f9936, md5 after = the repo's file, payload key, "file" | "hunks")
ENTRIES = [
    ['/usr/local/share/review-panel/panel.js', 'b1a89f75f4e621c920009412a2c64449', '786fe32632389a807979a69541f98849', 'review_panel_panel_js', 'hunks'],
    ['/usr/local/share/review-panel/cards.js', 'f70bb7884e59dc7fa6b552119586494e', 'c65df75d8faa0c9bb52abf58318f96e7', 'review_panel_cards_js', 'hunks'],
    ['/usr/local/share/review-panel/review.js', '6a24e7d85e9722afd4991021251ee707', '2ede2836523835421b13136bb8e2259d', 'review_panel_review_js', 'hunks'],
    ['/usr/local/share/review-panel/review.css', 'd6cac893a417f2419143f26a72235b7c', '2e1ff6e2802a4a2231436683a5db6e23', 'review_panel_review_css', 'hunks'],
    ['/usr/local/share/review-panel/panel.css', '427ec54f2d8e8382cfc75fdadc0999f5', 'd1f3b69a0d1e0e162b1626f7c3bd3a41', 'review_panel_panel_css', 'hunks'],
    ['/usr/local/share/review-panel/pages/now.html', 'e6234c6987c93c74f1876c93856df64c', 'fd1b476e2310c3ae7fcf95bf2515f9cb', 'review_panel_pages_now_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/projects.html', '19d0b4f0fe806638663faf481d4b694b', 'f5697a661049821e257b4f6810606a81', 'review_panel_pages_projects_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/task.html', '8a7f4ba609cb940c77bf5c0a3451415f', '523f004dd0303fa7056eb71ad5087727', 'review_panel_pages_task_html', 'hunks'],
    ['/usr/local/share/review-panel/pages/providers.html', '8258cd8f7f763dd803af856ba2ffa427', 'ffa24d1e4cc894f5756ebcc9e0e28c7f', 'review_panel_pages_providers_html', 'hunks'],
    ['/usr/local/bin/review-server', '4943f675dbc01882f404249d33058501', '6241f9f902f52ad665069b05c409273c', 'host_scripts_review_server', 'hunks'],
    ['/usr/local/bin/rig-autodispatch', 'f036a49321d647787719d1d62bdae076', '29e5fc36c11d425a1470939bbaf826ed', 'host_scripts_rig_autodispatch', 'hunks'],
]

PAYLOADS = {
    'review_panel_panel_js': (
        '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'
    ),
    'review_panel_cards_js': (
        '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'
    ),
    'review_panel_review_js': (
        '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'
        '8c256PXr/w8E57EIv1wAAA=='
    ),
    'review_panel_review_css': (
        'H4sIAAAAAAAC/9VT0Y6bMBD8ldVJVS+nwEEuF10d9UvSPCx4Y6wzNrJNIEX999ohoVyT9rXqC8J4ZnZndtntHlJ7TLwRQtEOrcSE+gY1J/7V25b2kJYVHQdvUbuDsTWzxqOnxy8ZJ7H4'
        '8U1HekXIIXVtMZRGGcuOaB+ThMt6sT0Y7RMnvxPLX9LXpt8eFPUshxxWmywca6mTTnJfsWwmhqV3A5euUXhikXGmJZ3FhsXHVoSXt6YfKV1aKuMotBDoheGniaqNpgsGqpdh1sw61kYr'
        'pGb5qukhg81VbpRokHOpBYuXEQ355qbdhyX87/E9P4GvCDiV0kmjoaBgGkq0VoZATeuXEOxEjAbpXfxSmpqWIDUE+ZIYIBxapcCaDtrg3J4FYxufHRSt90Y7eHoeuwt1Qrz9MNnIs+zT'
        'BxcwgzGqG39vmhHwV4OopNCJ9FQ7VpL2ZM+eN3GOq0tuFUlRebaOq3Cd9gQojA1WWB7OzijJYRyK87G0jNjFBZNY5LJ1Mc9tgeW7sCbEwG7wSSE+zHM97VtApE6ZbrgIOn9SxDi6ivgM'
        'EqIf5r4KdKSkpq05kj0E/ugf9amryNKUZCSCC1s53G7L5To179fi8xUM3ddkBWGhaHHX3HQd3f2mWSD/g6jAI7XNfcXx7pfcv/u59/ufdzDf1x4FAAA='
    ),
    'review_panel_panel_css': (
        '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'
    ),
    'review_panel_pages_now_html': (
        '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'
    ),
    'review_panel_pages_projects_html': (
        'H4sIAAAAAAAC/+1Wy5KcNhT9FaUXbig39MzESWz64ao4i+yyyHKY6lIj0WgQEiWJYTrt+a7s/WW+Eo+GIeOKVy6XewOC+zhX554ruL2dhaWS91tdFQVWxyjCqaHqlEhhqDBRPIvjm19+'
        'fxvPVonkUkUPWHlBQFjhr+4rbVh6DDTlaUQFWRmFhWaGSRG5ZSpVgcLrG/0UC4dyK0sq7p5j9b6RkgYb6r27IvTg/3fQaS8VoSrYS2NkEV2Xj0hLzghqCuNM0CZS4IKeUthGUFN2yEz0'
        '29XVSj5QlXJZB7XCZYTFsc6oor0/0gXm/ESYLjk+Rnsuk3w1zPEGcrhnzf6h0fVN+TihxSXTdh+6T5Ry+riylwbXXlYHWLyB6n8tH21IQgG4YCKoGTFZ9FKpQ/SfXeRsgX7gFu4VxXlQ'
        'Q8Lvu4l3C3Q7Qwh6pg0qqDpQtEFlyLE2u+bxPaI68dLC/GH5HZpCbHwfvUbxDH36F60TSegW1q9dwMiRkcZvveycIngCYcSiw5YOV3JCtRm8rjEzYJFtGfggPRnCTitgaADewxovnrFd'
        'vnMvZJgzQV6uUYYG6xx9/AieSsoi1Jwl1LtaoLf+FwpW1FRKWGsrrO2asAeUwIb1xklhSIPVIU2MRbHFlfc7Idt38ayDcdLZjnYBjla9MczZSUTAjQGF86e+sCZkvQRoF2grQ9YyqKVR'
        'UpPXSzJWaluGxSuxaJ10tZ8AC9lAn8HAH7y6xzGmVV8Xme1UZQMXCO7WfWx0cnBmt5o62H47u1306C3Njv/26Llo9ttpNlQUTiZAXcbxcnlYQNrlut6rs0Iuev4qPbtTOK1EYj+AyDb4'
        'T1Nwr1yg3D8NhJUdQVfeB6yIhh5gLYWX+5YCL3eyaRU3ElTeCapRg6OgyWBx/sZHDcFNMv+ZVM7Mz42SNSJtQkJLk7m9zBHBBgeMbOY953k/OvOhyEzWtMX18AP0DhzdeuHqWjilwfS1'
        'GM5ki216As4wQXayx92el4xzR+580vWjrKYt72iwCsrDqoAPOed4ktemnSTsvDsNuyoPVD99AWQqrxGxptiucbeGX5FM0bTlEv5H8r9SJwJg1F7tvHfMjui2EshfPA5wOzBWPu+fwat2'
        'mqxtVGy/g55/vJeVmSTA7bTBTxj85YjOz38hW/9ylKMtEGIPdAd9HugYaE8yLA6UONZNhOx52nv6T2dlD7O3wOfvxWW6/sd0vXrV2dBPmw1ECkqJhpjL2F3G7uvH7u7uM27aF5bnDwAA'
    ),
    'review_panel_pages_task_html': (
        'H4sIAAAAAAAC/+1bbW8bxxH+K2u1iEmEoiw0KArKcuAYNRLEcQzbQT+YhrC8W5JnkXfs3VGyShPIS500QBC3hSsDBYqgLdB+yBfZsSL5RQrgX0D+hf6SPjOze7yjSDVpmgBNZAP03e7s'
        '7LzPzuz5xo2FapLqlklUMPCDpNfRW7VGJ/LWVzYDP23Xln/Ru73SNkGrndbosRHFvokXY+0H/aT2MxrR3norjvqhX9vQcWlxMUkXf903feOXh/Uww17d1EEahK3BLHg7Vx6qHHwUr8+F'
        'l7kCfGw2ArM5b0U2WySqa+KW0Y2Ombkomy1sxKP+/AV+ATo0xk9mAvNMkZyW3jD93kxomSqg7ul+MocQmWLkno79RnR70NVxKwhrZ9QZtfwK9Oa03YoDf6Wle7XlM73bsqDTifopbTRo'
        'RmG6mAS/MbXln8tsSvCD4mL8LKami5HULHpRp98Nk1o3CLv6dulMZbm63IzLavKOt6k1OjY6qdUXLGs6pZk0qS+o+oLXNt56cUgnSb9rimNJz4R+bohZsqzmWH+FuVioqBO7/yHbfQ7a'
        'N17gzxOPmzzxlHmecrOibiwo/Flf68XRrRoQjL4avzs6HN8fPR2/X4crra/1u43YdDpaZkc7mN8Zvzc6HD0bfzJ6OtoRKKZ5LWoy1O74/dHO6Cs16A0xWw9li2bQMa/z/GfAsT96MnoO'
        'qIPRwfie4CCAa/0Gg+yp8W8x+wS7fKBGe3h8jG0/Gm8LaBr5kUX1AVCA2NF+TQ38KDRDgKtBOBRAuIhvQs8w8AOgeT7ept0rBDW+Bwb2x3fzG2C3R+NtvDwlMOA9FES+IdEmQhygn412'
        'R18SwPgTuwLb59kNQQtD/w3QTyHTBwU+FMjeJQmM79fwTANT+44fVNyEwug2gA8ADtGO71aFqE6k/Ys66PA+fxntApTwg7jD8Xvje8pq8yNGSEv3C6xCYqZAsrmdrm1FfUZ3n/CMt2uK'
        'ltn9GCAOWkUADOTnw6gR+VtFEOJjfJe4quQoGO3ghSgcPWR5gr1qjpzNtmD5JwCeQzGDwB+q8cfE5gH97GFRTkMAf4tjFS1i2BkQ17rwawKA3TwH3kciEgbD33u57b32+lorNia0Ot91'
        'NCr+GX8IlTxRoy/IFQiTs01aFwsVYHEX/D3C9IHzFJruh124et9CCTegRIwTVlkADiPIvM9UFJiHh40/gCc+ZYXDJ8efMPWUAE+c+sSpLckmjmFv62G0KYb859ym+2oQR1F3mKM7o87T'
        '4YZOctSyxWHT94hW5/T5XXS3EbT6UV/k+RnTSLs8JfkfkBOzN+yoF5/Lti+eOfl8JQ7EPNwXwVhLLEipVpAneV9Bx3ugFOQJkdh1msAwWkt1sn5EDDt5MbB3Fy3hS1D3mORQ3HFblcYf'
        'YgE2g0ED6iEHlJ0pxZKoypDjToHaChsqW6ZEBwWWdkePTo8/JRzk0ZXM1Q/Yax5z+Dmc5qqhfcQbcdJ/uPgAS7kLvF9afnLyL1LnIrsVj8Pzd0UqAWP7RAj787ZDzAFnj0cPhQuOhi4o'
        'ZZH9SeaNhxQkVT4KFXUTwQuvQgG8ddFh9q0d2mASR92rfOo18QzgQ97RiXGxyKgaeCe57geX67IjbLjGR2RHDcx3VyyBU8NT530Zaxi+T/u6dVNkTi0XP82IHn9KgSG/PEf4rLUZByR3'
        'u1ZkH661t1qBCc1a08X8PQiaAiDlMfGafRgNcAIBx6M9DgePKNrZfDraF2IcrixPWUREQ4EsocLGhjn4HIEbuhP4KFAyCt2AdWkJTUJABusomMDOkgFWtAg6afdTcWhECIoSFDcL3s0S'
        'p/yH/AbbnrgyWOZDBmcdHBEmZ4zt0aOcifdQLrvElMmCovo9zhnWNXcoTBAYWWRDJyLFP0jEc+NSoMmx509yLBIFuKm3m44YOrZ0j3ong10gyznOYh5LkM0x4So72fuvGdl2dzftDlyS'
        'Nw7EY8e/E11/wSK2K7pRbM7bVZnXgXBIuRMk6dC5Jii1x7xpv7I7czGaPwmSqj/mIHJQCDUCaSlMPKqx2bUe0tEA54zxA5wu6JAxer6SM1pAcB4cf2Qz58cU7m14+IITNPay0qVTndDy'
        'Rw5270oKyM1ej1JtYyMFE0lRuflLHk12NPoIXlvjrKle7FlvIeuhGIQkVjhvn0SgkwgkTj8I7zg27kz4uZMPTMOTyHQSmb7zyDSjwUf/Gi892gZwz0dLf35WUXNe6X/e80wvJVKOlPx0'
        'YFdp2yiquxRNFEv9N6DfJKvxaYtZNf51ILCxsWvCFAh1qqhoMH6G/EhBbx9VFM6p4S9HKul7bSUlIcIno1QaDVR6CehxS1FhOKMwvxD1OwKHpu2EiuM6apfxXFN4mVFgyBxhmVtgCIi8'
        'VyYyDRJFwptRS/yqvSVlBECIUGnkqy2TzqshAChAR0sIHldeFPq41YjCZF7twA8k87QNbG3I5kihEBt/XnUgZMr7zKKABd4PLROzel0n9v192vdUcwmMxEbsjRHbvkqFNiMUUsurKHYD'
        'sPbTCbbwcAWXHNtPIhlBUXFKUqSlga/qdRgu70BPEH+aqMRsmFh3eHssZJYnCiJ1aUX545je0NUJ5aphOlHYSlQaEU+MpBSkxKLGVvFGgPjLnFqqpNdDMp54KMmQexa+2tTii026qjqm'
        'kXOdLMCPjEB3omgdRK/jskc2C/yZbRuSUScI1ycrE72lNtuBtQLWg7xaN5nXhcnEdlz3xVooC1U4tEr3TkLg9xgCOckvLanFb/mHBUrkmjgzYFIA3M706iF2IPsSA4DteyQEklfKTr/Z'
        'zjtaWyfOVjfbUYJp3G4T8K2+z+LWoXIBeTKsGluKfZiPqnAjBV/2Ay+dIIUTNmKE4na1HkIVSUqjlqZVdUWtnlOnTl2xF+dVXACrl15SGHCbrdTDZj8U2kF3VLpSHpAWBVcPV7CIv0BU'
        'tY+vqrRUX5jkC1LJoEd6OKtVG363ehqR52V1QVMAo4HSwPpWjbDIY8UGT4d2WMaS+sLpc7zWJF7JzcjE2SWNKUDRRrjFnVCIqJ8wfTb8r4EPR6MdYhL9WgEGAsEds2dKS5WlVkXxXXG5'
        'itvrIC0t1evJy0vlKrJXauLSa1HUMTosV7u6V4L8Vs9Jmj2xsK9tYWDkxef/+vD3ii9B3ucy4SGO87jZeM51x+6LZzXiB1wRQ8iekIincZtPwbQirCJvULpAZHPJhfJWIi/gqKdD01El'
        'mmjE0SayEVLpa5o+E+gkEcsjWRFQkaHaCJIAX34or2/KGXevnb/wJhgb1BeW6gtkbw0dX442yYowFIT4aiIbf0PeeMaadpJNXskGhnkvo08zLiEplcTR0nhrIGFTtufssQoz2FTvXL1U'
        '8iOvT2cgyLeJ5GbwkYRAxybtxyGDVyNkCGSy1dVVpEZP0zZuDLoghm4wXE+n7RBSvQkXmXZYcroCEMb4PTE69trOQUmLGXxamoG7nHfZvMMOodHUa5fARhSXB44Dnlf4/GJ4Eor+m1Bk'
        'a1qhQcPemAY+sLCWG/00peS71TOr9tlDtZysNtJQoQ+kF9urBH0up1Z8TMPHH1DiuJalAoSPdkyefzgBlpDOiPR24OMkDyqa8DszA4C3v0wmtkoFCn2KJDZVmkQNpt1+MsZmdIW+ckpN'
        'eQa+IES4eP36W5cY31k/2LAcEsA5ej+XH/TPZfaROe1PhHmEAN+8c/WNC1G3hzgTpqXMTmaZRX6G7OJsghgkEPabJZnJhsV1p9nMLXPin5RqORU4MJE8jZYyVyhgsaNzV7GlTq3hsXkr'
        'aJTF2F7OC4A8x03bmYxD3aB+EW/Ss5LnIVnfRDMraIUOziHpzdl2oj0ycEFxq9/t4R+2+Bwo/1q7zIJnGqQdw37BaY3AqUt0ESfTS5feYuihK55PHOnrOxJvNklowuGJc30j58rIpjS6'
        'ZivjeILBSrsXdDrTbOQLUE4tHqm3gGd4DIM/Eq+2CVJMnT9UnbZ1sSc6J+DMQbvbNvtkhNvqOQDujE/euRFtX3N+JUoouPKp7PDsQINmKT9Wtuf9ahctkbQ0haiirkDNsF20pmqKfodl'
        'YZNP2d+6IKHmFgIFVyPQAcUMGxZ/yOI7goWOzdMOiaHr56+9WZUuz0X07E6tku2h4sFhdmrKTqw4amimVMYxl/wIitKuBUY1CreoqIPGzkXlmCX4O9Zr4eTYjzsc9Zd0L1jyddJeIqfC'
        'R+Yt86rkFAQ+3U2qLUPBx2Mz4EiAx9V5EX7GGpyc7TWmlDjXuL64woC5A3phZdbELqs7dziQuGN7AUz6whkMYt/KrBILB2elKSUqWgbGXU0FK/Crrjz5KRDieUYizk+lKNcv4HN4qU3s'
        '6hVb23BZQ4hn4UrjvrH7svHQCYJQ2DE/1pslIix/KvkRKUmHCXmd01TTUOlIuqrk9CdA1VtJBO+qSnmJYwhaEqWBQ8z+dj50CKnuJ3lRJ5dahyRnagsnaDJscT+YWu+qpBXJicGpr42V'
        'rWCDWiQyP2k6tEwZPVjqsgswDld99mluU5Cj43/KUH/dmdgpSzV62JDBxOBsPZy0o81f0hBskUlwNST1tuU0weMVacnXOGv7VXouc1kq0O7ygs8FxkHxXrStpUGoxboKmjiCt/y/sdrs'
        'qlUp0XvRZsVcj7cuf7pG9znRQ7FVSDosNUnRNvTSVRM56AqTcBFvHG6LRjEYOpMYzmhIzGf6P7n9bIlfS2PEWcGO/1CUJGR1EL1sZ0mZ6ntE4SWNNbAGGEom4LKTq+KE4C75/s8kOzHs'
        '+RZ6vMzYTlkZM4U32aCddjsVbobmW0g4DICRiRYr7v5tVfqmyPBU3MFr337nOmd33JKGvmnClxEUaR4T1Y4JW2nbvt04c/PG8k1uveEqQm9csPdD8Fo7e+bmVIU3p64rHKmIAQrnlkCK'
        '4Opov05mjxRPIl53fZWrcXIdOXtq/IaGd/PmvwGXpsWtRTsAAA=='
    ),
    'review_panel_pages_providers_html': (
        'H4sIAAAAAAAC/+1UXU4bMRC+yoinVloukENwAUCR2TWJlWCn6w1RhJAgEdC+0JeI1x6gLyEQJc2vxAnsK/Qk/ca7hIYUxFsrlUhJvLPzjb/5vrF3d7cIHyvjHSkTW6K9LffNLXzHn7mh'
        'u/Vd3yPf4aUb7m1Fq8Qdk8mQPHJT13czfOduERH+b92C/BUgE9cHGvE+lxj4G/eD3ASFF26CWnuad25V22VtsrJIEpmEihM39dcoANQXN2T8kOv73hrmUKi60pWAmHPaEoX7/hLQXolO'
        'ZJqa9HQNYVVFK11uSJ0UwCeWJQr87gO9ceCJ8BloT3yX+LmPhA6E4dcj381TFu6egRe88N213RqptLZsxbF8vhPAQQv/GdKNg2RTbmDGVZA29TdPnRNCHA7y0s+zXE8wGftzrMb08B0W'
        'wJzg1x2/eJiuEfnUNJkoW7SdbfQ8cYPgNVocoOJVKLMsNuOd6aSpM1U/DTszYX/tRtADnO44JVce0M7KIAzJfzNSjbrQ5VQeNm2x0SYM7Jl0181953HI2OkBKH31vYj85SMj6O3P2Q0o'
        'Os/V7f+m9TLIMsd0fCi4fFyf70zUZflIpLUNn5eoMcPgTvNxHqHOMkxQ7vRJ1TRTe0q8Dyaa59zNfDcq+Ibne+zLQ8Ja8i9eDAr/YSlii3BMQM9fMGB9Ntzg/Sj+haO4H9Hm/R4W1DbN'
        'Px2+g9TUpI7IpNQSKoM7ZDQJsplskDlkWGpfPmnaUE22qS2zl04W0qll0lp4fNs1XRApkUGQsqqkWKQJCY1vM6uaVFkZwgzdVppik8hXJmBVj/NlQgr9HjQzAvkjIOuWQj/cBW1TwBJj'
        'X/NyVTPEKcQpGLbybTtwrIhMtkSbEiMtsRjC1khlL16d/7hbz2/ANQD3K+LYQADKc2yEoLKk8t5BVmWWuMibLrWVylw5pKNvi9qxSdmxx4usSqJiIjY0FnX4aZWOZRgYbQ5M0qYqUBAe'
        'EFERSr8PYDGA+/u/APG8rogRCgAA'
    ),
    'host_scripts_review_server': (
        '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'
    ),
    'host_scripts_rig_autodispatch': (
        'H4sIAAAAAAAC/+VU72vbMBD9Vw6PMhu8fC6BDlbWfRodLOmHEYegWJdYjSwZSe4Ipf/7Tj8SO03pYPuwQQUh5E7v3bunuywWGdARG2i05EJtp5WCdDotRb2HK+iMvsfarWJgZZDxvPCY'
        'dENYuNUKAaXFFBtYpGiFK8GyDY6pmGFSolzpTZ5iZYIWA1axFjmhqqykz+ReC5Wjcma/qLJa8CpbLqaXS9hoAyEMQh36GLGQUIkqPyTg41UUNWrVH4OuNwq+MOrClzNat7kt4MLCT212'
        'BAXXoEHIAxoueFFlcAF5UFlGzsIjG5Sk7USA0i5Y8Mc1PUHLzI78OHj3wRNGDUnCUJoM+58f9h0wcMzu3lsgdWiAOYdt5yzkjPrrLbXpvQCmOAgKNyhMAYyc8Ho6yWryi1nvDnBhO+bq'
        'hmaAdzQijli3PTMcat0rFy6103Fxj7I0MahqDN7ZQBsqdqQm8VsdbnZMoSTOKrsFvYl9k+siVld9uyYIJQLKlqDwIQY8nx3ZHvLk1ePTEHxpdp8NScRNLDqOG9ZLF3dgskWXV5m3scoK'
        'OPAcV6OMv/9ynVLxByZ7tHlxvlbxwhvZKjI1/mEmAdYx11vv0/Xd7MdqNv80v5mFoU2z/0zZurf7VUqdvOhxVRbLYsK6jkY5P4X685jeaQr0demVrQ1TdeMj1pncN5rG4pAIg0Has6I8'
        '56OEN4QL8wLDMTNQPI2eH+VJ//Pv3+6uv958/r0Hzuh+LZG/7oNvkKoN/2Rv03FfMW742e3R4v+7x1kufwFzS7HjQggAAA=='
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
    mode = os.stat(path).st_mode & 0o777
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
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
        elif have != before:
            drift.append("%s: md5 %s, expected %s (e8f9936) or %s (installed)" % (path, have, before, after))
        else:
            try:
                plan.append((path, patched(text, json.loads(payload(key))) if kind == "hunks" else payload(key), after))
            except ValueError as error:
                drift.append("%s: %s" % (path, error))
    for path, new, want in plan:
        if md5(new) != want:
            sys.exit("%s: the payload is not the repo's file (md5 %s, expected %s)" % (path, md5(new), want))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for path, new, _want in plan:
        if not args.apply:
            print("  [ ? ] %s would be replaced" % path)
        else:
            write(path, new)
            print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, _before, after, _key, _kind in ENTRIES:
            if md5(read(where(live))) != after:
                sys.exit("%s: not the repo's file after install" % where(live))
        print("installed: every file has the repo's md5; now restart review-server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
