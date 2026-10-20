"""Stop spending the free band in order to measure it.

Reading the band costs one request out of the band. At a fifteen-minute timer that is 96 requests a day, a
tenth of the whole allowance, spent on nothing but looking. And it is unnecessary: when the band is spent the
provider says exactly when it returns (`X-RateLimit-Reset`), so until that moment there is nothing to ask.

The rule this installs:
  * the band is read at most once every two hours while it is healthy — enough to notice it running low;
  * while it is spent, it is not read at all until the reset the provider named;
  * the money check keeps running every fifteen minutes: it asks a different endpoint and costs no requests.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

OLD = """    # The free band, in requests. This is what actually stops the agents: the money can sit at zero all day
    # while every `:free` route answers 429 because the shared daily counter is spent.
    band = free_band(env_value("OPENROUTER_API_KEY"))"""

NEW = """    # The free band, in requests. This is what actually stops the agents: the money can sit at zero all day
    # while every `:free` route answers 429 because the shared daily counter is spent.
    known = last_band()
    band = None
    if band_due(known):
        band = free_band(env_value("OPENROUTER_API_KEY"))
    else:
        limit, left, reset = known
        when = time.strftime("%H:%M", time.localtime(reset)) if reset else "?"
        if left == 0:
            print("  free band: spent, nothing to ask until %s (the provider named the reset)" % when)
        else:
            print("  free band: %d of %d left at the last reading — not re-asking yet" % (left, limit))
        data["free_limit"], data["free_left"], data["free_reset"] = limit, left, reset"""

assert OLD in text, "the band block is not the one this patch knows"
text = text.replace(OLD, NEW, 1)

HELPERS = '''

# Reading the band costs a request from the band, so it is read on a schedule of its own: rarely while it is
# healthy, and not at all while it is spent and the provider has already said when it returns.
BAND_EVERY = 2 * 3600


def last_band():
    """(limit, left, reset) from the last reading, or (0, -1, 0) when there has never been one."""
    try:
        saved = json.load(io.open(STATE, encoding="utf-8"))
    except Exception:                                         # noqa: BLE001
        return (0, -1, 0)
    return (int(saved.get("free_limit") or 0), int(saved.get("free_left", -1)),
            int(saved.get("free_reset") or 0))


def band_due(known):
    """Is it worth spending a request to look at the band right now?"""
    limit, left, reset = known
    if left < 0:
        return True                                           # never read it
    now = time.time()
    if left == 0:
        return now >= reset                                   # spent: the provider said when to come back
    if reset and now >= reset:
        return True                                           # the window has turned over since the reading
    return (now - band_seen()) >= BAND_EVERY


def band_seen():
    try:
        return float(json.load(io.open(STATE, encoding="utf-8")).get("free_seen") or 0)
    except Exception:                                         # noqa: BLE001
        return 0.0
'''

anchor = "def main():"
text = text.replace(anchor, HELPERS.strip("\n") + "\n\n\n" + anchor, 1)

OLD_SAVE = """            json.dump({"left": data["left"], "daily": data["daily"],"""
NEW_SAVE = """            json.dump({"free_limit": data.get("free_limit", 0), "free_left": data.get("free_left", -1),
                       "free_reset": data.get("free_reset", 0),
                       "free_seen": time.time() if band else band_seen(),
                       "left": data["left"], "daily": data["daily"],"""
assert OLD_SAVE in text, "the state write is not the one this patch knows"
text = text.replace(OLD_SAVE, NEW_SAVE, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("patched: the band is read rarely, and never while it is known to be spent")
