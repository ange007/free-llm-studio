# -*- coding: utf-8 -*-
"""File what the poster-gen demo actually does once PHP runs: it returns warnings inside the PNG."""
import io
import os

PATH = "/opt/data/cloud/mega/Domains/components/poster-gen/docs/TASKS/poster-gen-01-warnings-in-the-png.md"
os.makedirs(os.path.dirname(PATH), exist_ok=True)

TEXT = """---
id: poster-gen-01-warnings-in-the-png
project: components/poster-gen
source: measurement
severity: major
evidence:
  - "measured 2026-09-07 against the demo served from the project root on php 8.3 with GD+FreeType: POST /demo/ajax.php returns 200 and an <img src=\\"data:image/png;base64,...\\">, but the payload is not a PNG - the first bytes decode to '<br /><b>Warning</b>: Trying to access array offset on null in <b>/app/src/Utils.php</b> on line <b>275</b>'"
  - "with the owner's own request (width=800, height=300, background-color=#00bd39, background-image=./backgrounds/1.jpg, three text blocks) the response is 447111 bytes of which the decoded payload is 335307 bytes and does not begin with the PNG signature"
  - "src/Utils.php:275 does `imageColorAllocateAlpha($image, $allocateColor[0], $allocateColor[1], $allocateColor[2], $transparent)` where $allocateColor comes from `sscanf($color, '#%2x%2x%2x')`"
  - "measured in the same container: sscanf('#ffc640') -> [255,198,64]; sscanf('') -> NULL; sscanf('ffc640') -> [null,null,null]; sscanf('#fff') -> [255,15,null]"
acceptance: "POST /demo/ajax.php with the request above returns a payload whose first eight bytes are the PNG signature, with no PHP notice or warning anywhere in the body; and a colour that cannot be parsed is reported as an error by the API rather than drawn over"
generated_by: measurement
---

# The generator answers with a picture made of warnings

## What happens

The demo's JavaScript half works and the PHP half now runs (it needed GD with FreeType, which the demo image
has). What comes back is still not an image: PHP's warnings are written into the same output stream as the
PNG, so the base64 blob the page puts into `<img src>` begins with `<br /><b>Warning</b>...`.

Two separate defects, and both matter:

1. **A colour is trusted to parse.** `Utils.php:275` indexes the result of
   `sscanf($color, '#%2x%2x%2x')` without checking it. Measured in the same container: an empty string makes
   `sscanf` return `NULL` (so `$allocateColor[0]` is an offset on null - exactly the warning), a value
   without `#` gives `[null, null, null]`, and a short form like `#fff` gives `[255, 15, null]`. Only the
   full `#rrggbb` form works.
2. **Warnings go into the picture.** Whatever is wrong with the input, a binary response must not carry
   HTML: the browser gets a corrupt image and the reason is invisible unless somebody decodes the payload by
   hand, which is how this was found.

## What to do

* Parse the colour in one place that returns either three integers or a failure: accept `#rgb`, `#rrggbb`
  and the named colours the file already has, and reject anything else with a clear error.
* Make the API answer an error as an error - a JSON body with a message and a 4xx status - rather than
  printing into the image stream. `display_errors` must be off for that entry point, and the image should be
  written to a buffer that is only sent when the drawing succeeded.
* Then the acceptance above is a single curl: the payload starts with the PNG signature and the body has no
  `Warning` in it.

## How the demo is served

```
sk-run new-app poster-gen-demo php components/poster-gen     # http://poster-gen.demo.local, /demo/
sk-run remove-app poster-gen-demo
```

The project root is the document root on purpose: `demo/ajax.php` requires `../src/*.php`, so serving
`demo/` alone breaks every include. The image is `rig-php-demo:8.3` (php:8.3-cli plus GD with FreeType);
without GD the same call died with "Call to undefined function imagettftext".
"""

io.open(PATH, "w", encoding="utf-8", newline="\n").write(TEXT)
print("wrote %s (%d chars)" % (PATH.rsplit("/", 1)[-1], len(TEXT)))
