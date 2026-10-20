# Spliced into review-server by install.py, verbatim. In its own file for the same reason messenger.py
# is: an escape inside the installer's literal does not survive being unescaped twice.
#
# Measured by an audit from a third host with no credentials: `curl -D - http://192.168.1.232:8099/`
# answered `HTTP/1.0 200 OK` with no `WWW-Authenticate`, no cookie and no check of any kind in do_GET or
# do_POST, and `post()` in panel.js sent no Content-Type - which made every write a CORS *simple*
# request. Any page the operator happened to visit could drive `remove` for all 49 providers, or `apply`
# with somebody else's key, and the gateway would carry it out within two minutes.
#
# What this does, and deliberately not more: the reads stay open, the writes need a token. The token is
# served inside the page, so the operator still browses from another machine with no login. It is not a
# password and does not pretend to be one: it stops a cross-origin page and a passer-by, which is what
# was actually wrong.
PANEL_TOKEN_FILE = os.path.join(STATE_DIR, "panel-token")
TOKEN_MARK = "__PANEL_TOKEN__"
# Kept in memory after the first read: a POST should not wait on a file every time, and the file only
# changes when somebody deletes it to rotate the token.
_TOKEN = []


def panel_token():
    """The token this panel carries, made once and kept 0600."""
    if _TOKEN:
        return _TOKEN[0]
    said = ""
    try:
        said = io.open(PANEL_TOKEN_FILE, encoding="utf-8").read().strip()
    except OSError:
        said = ""
    if not said:
        said = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            with io.open(PANEL_TOKEN_FILE, "w", encoding="utf-8") as handle:
                handle.write(said + chr(10))
            os.chmod(PANEL_TOKEN_FILE, 0o600)
        except OSError:
            pass                                                   # in memory is still better than open
    _TOKEN.append(said)
    return said


def page_body(text):
    """A page with its token in it. The marker is replaced at serve time, never stored with a value."""
    return text.replace(TOKEN_MARK, panel_token()).encode()


def write_refused(handler):
    """"" when this POST may write, else the sentence to answer with.

    Two things have to hold. The token has to be right, which a page from another origin cannot read out
    of this document; and it arrives in a header, which a cross-origin page cannot set without a
    preflight this server never answers. Either one alone would do most of the work; both cost nothing.
    """
    here = (handler.client_address or ("",))[0]
    # Anything that can open a socket from the host itself can read the token file, so requiring it
    # there buys nothing - and `canvas-lane-follow` resumes rooms through this endpoint from localhost.
    # This is only true while nothing proxies for us: a reverse proxy in front would make every request
    # look local, and then this line has to go.
    if here in ("127.0.0.1", "::1", "localhost"):
        return ""
    if (handler.headers.get("X-Panel-Token") or "") != panel_token():
        return ("this write needs the panel's own token. Open the panel and act from the page, or send "
                "the X-Panel-Token header with the contents of " + PANEL_TOKEN_FILE)
    # Same origin, when the browser says where it came from. A request with no Origin is not a browser
    # doing it on somebody's behalf.
    origin = handler.headers.get("Origin") or ""
    if origin:
        came = origin.split("//", 1)[-1]
        host = handler.headers.get("Host") or ""
        if host and came != host:
            return "this write says it came from " + came[:60] + ", which is not " + host[:60]
    return ""
