# -*- coding: utf-8 -*-
"""rig-panel-2026-09-15: an accepted panel write logged only `what target -> result`; who or what
asked was recoverable only on the *refused* path (`note_action("refused write", ..., {"from":
self.client_address[0]})`). Room `7e80f8e9` was found stopped by an accepted `action=stop` call and
neither `actions.log` nor canvas's own event JSON (a bare `source: user/agent/environment` enum)
could say who issued it - see docs/TASKS/done/rig-panel-2026-09-15-a-room-stop-with-no-caller-\
behind-it.md for the measurement.

This is address-level attribution, not identity: a valid `X-Panel-Token` is this panel's only
credential, so every caller carrying one looks the same "user" to it - same as it already does to
canvas's own event model. What it adds is `caller_of(handler)`, called once per `do_POST` (both the
refused and the accepted path), recording the caller's IP and whether the request carried an
`Origin`/`Referer` (a cross-origin script cannot set either, per `write_refused`'s own reasoning -
"looks like the panel's own page" vs "a bare script call with a valid token") plus a truncated
User-Agent. Never a token value - only whether one was presented and where it came from. Threaded
into every `note_action` call reachable through `write_refused`'s gate: demo up/down, provider,
rig.conf, settings, dispatch, room run/stop/delete/key-revoke, reviewer-asked, and the two
messenger routes (`messenger_test`/`messenger_apply`, the one write path whose own `note_action`
calls sit behind a helper function rather than inline in `do_POST`).

Applied as 20 small, independently-asserted string patches (each checked unique in the target
before being applied) rather than a whole-file replace, because a live file half a step ahead of
this repo's git history should fail loudly on the one patch that no longer matches, not silently
lose whatever put it there.

Run anywhere devtools-stacks/host-scripts/review-server (or its deployed copy) lives. Idempotent:
running it twice changes nothing the second time.
"""
import ast
import base64
import io
import json
import os
import shutil
import sys

TARGET = os.environ.get("REVIEW_SERVER",
                        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                     "devtools-stacks", "host-scripts", "review-server"))

_PATCHES_B64 = (
    "W3sib2xkIjogImRlZiBtZXNzZW5nZXJfdGVzdChkYXRhKTpcbiIsICJuZXciOiAiZGVmIG1lc3Nlbmdlcl90ZXN0KGRhdGEs"
    "IGNhbGxlcj1Ob25lKTpcbiIsICJvbGRfcmFuZ2UiOiBbNDIxNywgNDIxN10sICJuZXdfcmFuZ2UiOiBbNDIxNywgNDIxN119"
    "LCB7Im9sZCI6ICIgICAgICAgIG5vdGVfYWN0aW9uKFwibWVzc2VuZ2VyIHRlc3RcIiwgd2hlcmUsIHtcIm9rXCI6IFRydWV9"
    "KVxuIiwgIm5ldyI6ICIgICAgICAgIG5vdGVfYWN0aW9uKFwibWVzc2VuZ2VyIHRlc3RcIiwgd2hlcmUsIHtcIm9rXCI6IFRy"
    "dWV9LCBjYWxsZXI9Y2FsbGVyKVxuIiwgIm9sZF9yYW5nZSI6IFs0MjM1LCA0MjM1XSwgIm5ld19yYW5nZSI6IFs0MjM1LCA0"
    "MjM1XX0sIHsib2xkIjogIiAgICAgICAgbm90ZV9hY3Rpb24oXCJtZXNzZW5nZXIgdGVzdFwiLCB3aGVyZSwge1wib2tcIjog"
    "RmFsc2UsIFwiZXJyb3JcIjogYm9keVs6MTIwXX0pXG4gICAgICAgIHJldHVybiB7XCJva1wiOiBGYWxzZSwgXCJlcnJvclwi"
    "OiBcIlRlbGVncmFtIGFuc3dlcmVkICVkOiAlc1wiICUgKGVycm9yLmNvZGUsIGJvZHlbOjE2MF0pfSwgMjAwXG4gICAgZXhj"
    "ZXB0IEV4Y2VwdGlvbiBhcyBlcnJvcjogICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAjIG5vcWE6IEJMRTAwMSAt"
    "IGEgdGVzdCBpcyBub3QgYSBjcmFzaFxuICAgICAgICBub3RlX2FjdGlvbihcIm1lc3NlbmdlciB0ZXN0XCIsIHdoZXJlLCB7"
    "XCJva1wiOiBGYWxzZSwgXCJlcnJvclwiOiBzdHIoZXJyb3IpWzoxMjBdfSlcbiAgICAgICAgcmV0dXJuIHtcIm9rXCI6IEZh"
    "bHNlLCBcImVycm9yXCI6IHN0cihlcnJvcilbOjE2MF19LCAyMDBcblxuXG5kZWYgbWVzc2VuZ2VyX2FwcGx5KGRhdGEpOlxu"
    "ICAgIFwiXCJcIlNhdmUgd2hhdCB0aGUgdG9vbHMgcmVhZCwgb3Igc2VuZCBvbmUgbWVzc2FnZSBhbmQgcmVwb3J0IHdoYXQg"
    "Y2FtZSBiYWNrLlwiXCJcIlxuICAgIGFjdGlvbiA9IHN0cihkYXRhLmdldChcImFjdGlvblwiKSBvciBcInNhdmVcIilcbiAg"
    "ICBpZiBhY3Rpb24gPT0gXCJ0ZXN0XCI6XG4gICAgICAgIHJldHVybiBtZXNzZW5nZXJfdGVzdChkYXRhKVxuIiwgIm5ldyI6"
    "ICIgICAgICAgIG5vdGVfYWN0aW9uKFwibWVzc2VuZ2VyIHRlc3RcIiwgd2hlcmUsIHtcIm9rXCI6IEZhbHNlLCBcImVycm9y"
    "XCI6IGJvZHlbOjEyMF19LCBjYWxsZXI9Y2FsbGVyKVxuICAgICAgICByZXR1cm4ge1wib2tcIjogRmFsc2UsIFwiZXJyb3Jc"
    "IjogXCJUZWxlZ3JhbSBhbnN3ZXJlZCAlZDogJXNcIiAlIChlcnJvci5jb2RlLCBib2R5WzoxNjBdKX0sIDIwMFxuICAgIGV4"
    "Y2VwdCBFeGNlcHRpb24gYXMgZXJyb3I6ICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIyBub3FhOiBCTEUwMDEg"
    "LSBhIHRlc3QgaXMgbm90IGEgY3Jhc2hcbiAgICAgICAgbm90ZV9hY3Rpb24oXCJtZXNzZW5nZXIgdGVzdFwiLCB3aGVyZSwg"
    "e1wib2tcIjogRmFsc2UsIFwiZXJyb3JcIjogc3RyKGVycm9yKVs6MTIwXX0sIGNhbGxlcj1jYWxsZXIpXG4gICAgICAgIHJl"
    "dHVybiB7XCJva1wiOiBGYWxzZSwgXCJlcnJvclwiOiBzdHIoZXJyb3IpWzoxNjBdfSwgMjAwXG5cblxuZGVmIG1lc3Nlbmdl"
    "cl9hcHBseShkYXRhLCBjYWxsZXI9Tm9uZSk6XG4gICAgXCJcIlwiU2F2ZSB3aGF0IHRoZSB0b29scyByZWFkLCBvciBzZW5k"
    "IG9uZSBtZXNzYWdlIGFuZCByZXBvcnQgd2hhdCBjYW1lIGJhY2suXCJcIlwiXG4gICAgYWN0aW9uID0gc3RyKGRhdGEuZ2V0"
    "KFwiYWN0aW9uXCIpIG9yIFwic2F2ZVwiKVxuICAgIGlmIGFjdGlvbiA9PSBcInRlc3RcIjpcbiAgICAgICAgcmV0dXJuIG1l"
    "c3Nlbmdlcl90ZXN0KGRhdGEsIGNhbGxlcj1jYWxsZXIpXG4iLCAib2xkX3JhbmdlIjogWzQyNDUsIDQyNTZdLCAibmV3X3Jh"
    "bmdlIjogWzQyNDUsIDQyNTZdfSwgeyJvbGQiOiAiICAgICAgICAgICAgbm90ZV9hY3Rpb24oXCJtZXNzZW5nZXIgc2F2ZVwi"
    "LCBCUklER0VfVVNFUlNfRklMRSwge1wib2tcIjogRmFsc2UsIFwiZXJyb3JcIjogZmFpbGVkfSlcbiIsICJuZXciOiAiICAg"
    "ICAgICAgICAgbm90ZV9hY3Rpb24oXCJtZXNzZW5nZXIgc2F2ZVwiLCBCUklER0VfVVNFUlNfRklMRSwge1wib2tcIjogRmFs"
    "c2UsIFwiZXJyb3JcIjogZmFpbGVkfSwgY2FsbGVyPWNhbGxlcilcbiIsICJvbGRfcmFuZ2UiOiBbNDI5MCwgNDI5MF0sICJu"
    "ZXdfcmFuZ2UiOiBbNDI5MCwgNDI5MF19LCB7Im9sZCI6ICIgICAgICAgICAgICBub3RlX2FjdGlvbihcIm1lc3NlbmdlciBz"
    "YXZlXCIsIEJSSURHRV9FTlYsIHtcIm9rXCI6IEZhbHNlLCBcImVycm9yXCI6IGZhaWxlZH0pXG4iLCAibmV3IjogIiAgICAg"
    "ICAgICAgIG5vdGVfYWN0aW9uKFwibWVzc2VuZ2VyIHNhdmVcIiwgQlJJREdFX0VOViwge1wib2tcIjogRmFsc2UsIFwiZXJy"
    "b3JcIjogZmFpbGVkfSwgY2FsbGVyPWNhbGxlcilcbiIsICJvbGRfcmFuZ2UiOiBbNDI5NywgNDI5N10sICJuZXdfcmFuZ2Ui"
    "OiBbNDI5NywgNDI5N119LCB7Im9sZCI6ICIgICAgbm90ZV9hY3Rpb24oXCJtZXNzZW5nZXIgc2F2ZVwiLCBcInNldHRpbmdz"
    "XCIsIHtcIm9rXCI6IFRydWUsIFwiZGlkXCI6IGRpZH0pXG4iLCAibmV3IjogIiAgICBub3RlX2FjdGlvbihcIm1lc3Nlbmdl"
    "ciBzYXZlXCIsIFwic2V0dGluZ3NcIiwge1wib2tcIjogVHJ1ZSwgXCJkaWRcIjogZGlkfSwgY2FsbGVyPWNhbGxlcilcbiIs"
    "ICJvbGRfcmFuZ2UiOiBbNDMyOCwgNDMyOF0sICJuZXdfcmFuZ2UiOiBbNDMyOCwgNDMyOF19LCB7Im9sZCI6ICJkZWYgbm90"
    "ZV9hY3Rpb24od2hhdCwgdGFyZ2V0LCByZXN1bHQpOlxuICAgIFwiXCJcIk9uZSBsaW5lIHBlciBhY3Rpb24sIHNvIGEgY2hh"
    "bmdlIG1hZGUgaGVyZSBjYW4gYmUgZm91bmQgbGF0ZXIuXCJcIlwiXG4gICAgb3MubWFrZWRpcnMoU1RBVEVfRElSLCBleGlz"
    "dF9vaz1UcnVlKVxuICAgIHdpdGggaW8ub3BlbihBQ1RJT05fTE9HLCBcImFcIiwgZW5jb2Rpbmc9XCJ1dGYtOFwiKSBhcyBo"
    "YW5kbGU6XG4gICAgICAgIGhhbmRsZS53cml0ZShcIiVzICVzICVzIC0+ICVzXFxuXCIgJSAodGltZS5zdHJmdGltZShcIiVZ"
    "LSVtLSVkICVIOiVNOiVTXCIpLCB3aGF0LCB0YXJnZXQsXG4gICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAg"
    "ICAgICAgIHN0cihyZXN1bHQpWzoyMDBdLnJlcGxhY2UoXCJcXG5cIiwgXCIgXCIpKSlcbiIsICJuZXciOiAiZGVmIGNhbGxl"
    "cl9vZihoYW5kbGVyKTpcbiAgICBcIlwiXCJUaGUgYWRkcmVzcyBhbmQgc2hhcGUgb2Ygd2hvZXZlciBpcyBhc2tpbmcsIGZv"
    "ciB0aGUgb25lIGxpbmUgYG5vdGVfYWN0aW9uYCBhbHJlYWR5IHdyaXRlcy5cblxuICAgIHJpZy1wYW5lbC0yMDI2LTA5LTE1"
    "OiByb29tIGA3ZTgwZjhlOWAgd2FzIGZvdW5kIHN0b3BwZWQgYnkgYW4gYWNjZXB0ZWQgYGFjdGlvbj1zdG9wYCBjYWxsLCBh"
    "bmRcbiAgICBuZWl0aGVyIGBhY3Rpb25zLmxvZ2AgKGNhbGxlciBhZGRyZXNzIHJlY29yZGVkIG9ubHkgb24gdGhlICpyZWZ1"
    "c2VkKiBwYXRoKSBub3IgY2FudmFzJ3Mgb3duXG4gICAgZXZlbnQgSlNPTiAoYSBiYXJlIGBzb3VyY2U6IHVzZXIvYWdlbnQv"
    "ZW52aXJvbm1lbnRgIGVudW0pIGNvdWxkIHNheSB3aG8gb3Igd2hhdCBhc2tlZC4gVGhpcyBpc1xuICAgIGFkZHJlc3MtbGV2"
    "ZWwgYXR0cmlidXRpb24sIG5vdCBpZGVudGl0eTogYSB2YWxpZCBgWC1QYW5lbC1Ub2tlbmAgaXMgdGhlIG9ubHkgY3JlZGVu"
    "dGlhbCB0aGlzXG4gICAgcGFuZWwgaGFzLCBzbyBldmVyeSBjYWxsZXIgY2Fycnlpbmcgb25lIGxvb2tzIHRoZSBzYW1lIFwi"
    "dXNlclwiIHRvIGl0LCBzYW1lIGFzIGl0IGRvZXMgdG9cbiAgICBjYW52YXMncyBldmVudCBtb2RlbC4gV2hhdCB0aGlzICpj"
    "YW4qIHRlbGwgYXBhcnQgaXMgd2hlcmUgdGhlIHJlcXVlc3QgY2FtZSBmcm9tIChJUCkgYW5kXG4gICAgd2hldGhlciBpdCBk"
    "cmVzc2VkIGxpa2UgdGhlIHBhbmVsJ3Mgb3duIHBhZ2UgKGFuIGBPcmlnaW5gL2BSZWZlcmVyYCBhIGNyb3NzLW9yaWdpbiBz"
    "Y3JpcHRcbiAgICBjYW5ub3Qgc2V0LCBwZXIgYHdyaXRlX3JlZnVzZWRgJ3Mgb3duIHJlYXNvbmluZykgb3IgbGlrZSBhIGJh"
    "cmUgc2NyaXB0IGhvbGRpbmcgdGhlIHRva2VuLlxuICAgIFwiXCJcIlxuICAgIG9yaWdpbiA9IGhhbmRsZXIuaGVhZGVycy5n"
    "ZXQoXCJPcmlnaW5cIikgb3IgXCJcIlxuICAgIHJlZmVyZXIgPSBoYW5kbGVyLmhlYWRlcnMuZ2V0KFwiUmVmZXJlclwiKSBv"
    "ciBcIlwiXG4gICAgdWEgPSAoaGFuZGxlci5oZWFkZXJzLmdldChcIlVzZXItQWdlbnRcIikgb3IgXCJcIilbOjgwXVxuICAg"
    "IHJldHVybiB7XCJmcm9tXCI6IGhhbmRsZXIuY2xpZW50X2FkZHJlc3NbMF0sXG4gICAgICAgICAgICBcInNoYXBlXCI6IFwi"
    "cGFnZVwiIGlmIChvcmlnaW4gb3IgcmVmZXJlcikgZWxzZSBcInNjcmlwdFwiLFxuICAgICAgICAgICAgXCJ1YVwiOiB1YX1c"
    "blxuXG5kZWYgbm90ZV9hY3Rpb24od2hhdCwgdGFyZ2V0LCByZXN1bHQsIGNhbGxlcj1Ob25lKTpcbiAgICBcIlwiXCJPbmUg"
    "bGluZSBwZXIgYWN0aW9uLCBzbyBhIGNoYW5nZSBtYWRlIGhlcmUgY2FuIGJlIGZvdW5kIGxhdGVyLlxuXG4gICAgYGNhbGxl"
    "cmAsIHdoZW4gZ2l2ZW4sIGlzIHRoZSBkaWN0IGBjYWxsZXJfb2ZgIGJ1aWxkcyBmcm9tIHRoZSByZXF1ZXN0IHRoYXQgbWFk"
    "ZSB0aGlzIHdyaXRlIC1cbiAgICBhZGRlZCBiZWNhdXNlIGFuIGFjY2VwdGVkIHdyaXRlIHVzZWQgdG8gbG9nIG9ubHkgYHdo"
    "YXQgdGFyZ2V0IC0+IHJlc3VsdGAsIG5vdGhpbmcgYWJvdXQgd2hlcmVcbiAgICBpdCBjYW1lIGZyb20sIHdoaWxlIGEgKnJl"
    "ZnVzZWQqIHdyaXRlIGFscmVhZHkgY2FycmllZCBgc2VsZi5jbGllbnRfYWRkcmVzc1swXWAuIE5ldmVyIGEgdG9rZW5cbiAg"
    "ICB2YWx1ZSwgb25seSBpdHMgYWRkcmVzcyBhbmQgd2hldGhlciB0aGUgcmVxdWVzdCBsb29rZWQgbGlrZSB0aGUgcGFuZWwn"
    "cyBvd24gcGFnZS5cbiAgICBcIlwiXCJcbiAgICBvcy5tYWtlZGlycyhTVEFURV9ESVIsIGV4aXN0X29rPVRydWUpXG4gICAg"
    "bGluZSA9IFwiJXMgJXMgJXMgLT4gJXNcIiAlICh0aW1lLnN0cmZ0aW1lKFwiJVktJW0tJWQgJUg6JU06JVNcIiksIHdoYXQs"
    "IHRhcmdldCxcbiAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgc3RyKHJlc3VsdClbOjIwMF0ucmVwbGFjZShcIlxc"
    "blwiLCBcIiBcIikpXG4gICAgaWYgY2FsbGVyOlxuICAgICAgICBsaW5lICs9IFwiIGNhbGxlcj0lcyBzaGFwZT0lc1wiICUg"
    "KGNhbGxlci5nZXQoXCJmcm9tXCIpIG9yIFwiP1wiLCBjYWxsZXIuZ2V0KFwic2hhcGVcIikgb3IgXCI/XCIpXG4gICAgICAg"
    "IHVhID0gY2FsbGVyLmdldChcInVhXCIpIG9yIFwiXCJcbiAgICAgICAgaWYgdWE6XG4gICAgICAgICAgICBsaW5lICs9ICcg"
    "dWE9XCIlc1wiJyAlIHVhLnJlcGxhY2UoXCJcXG5cIiwgXCIgXCIpLnJlcGxhY2UoJ1wiJywgXCInXCIpXG4gICAgd2l0aCBp"
    "by5vcGVuKEFDVElPTl9MT0csIFwiYVwiLCBlbmNvZGluZz1cInV0Zi04XCIpIGFzIGhhbmRsZTpcbiAgICAgICAgaGFuZGxl"
    "LndyaXRlKGxpbmUgKyBcIlxcblwiKVxuIiwgIm9sZF9yYW5nZSI6IFs0ODMyLCA0ODM3XSwgIm5ld19yYW5nZSI6IFs0ODMy"
    "LCA0ODY5XX0sIHsib2xkIjogIiAgICAgICAgIyBCZWZvcmUgdGhlIGJvZHkgaXMgcmVhZCBvciBhbnl0aGluZyBpcyBkZWNp"
    "ZGVkOiB0aGlzIGlzIHRoZSBvbmx5IGhhbmRsZXIgdGhhdCBjaGFuZ2VzXG4gICAgICAgICMgYW55dGhpbmcsIGFuZCBhbiB1"
    "bmF1dGhlbnRpY2F0ZWQgY2FsbGVyIGdldHMgYSBzZW50ZW5jZSByYXRoZXIgdGhhbiBhIDIwMC5cbiAgICAgICAgcmVmdXNl"
    "ZCA9IHdyaXRlX3JlZnVzZWQoc2VsZilcbiAgICAgICAgaWYgcmVmdXNlZDpcbiAgICAgICAgICAgIG5vdGVfYWN0aW9uKFwi"
    "cmVmdXNlZCB3cml0ZVwiLCBwYXJ0cy5wYXRoLCB7XCJmcm9tXCI6IHNlbGYuY2xpZW50X2FkZHJlc3NbMF19KVxuIiwgIm5l"
    "dyI6ICIgICAgICAgICMgQ2FwdHVyZWQgb25jZSwgYWhlYWQgb2YgdGhlIGRlY2lzaW9uIGl0IGhhcyBub3RoaW5nIHRvIGRv"
    "IHdpdGg6IHdoZXRoZXIgdGhpcyB3cml0ZSBpc1xuICAgICAgICAjIHJlZnVzZWQgb3IgYWNjZXB0ZWQsIHRoZSBsb2cgbGlu"
    "ZSBlaXRoZXIgcGF0aCB3cml0ZXMgZ2V0cyB0byBzYXkgd2hlcmUgaXQgY2FtZSBmcm9tLlxuICAgICAgICBjYWxsZXIgPSBj"
    "YWxsZXJfb2Yoc2VsZilcbiAgICAgICAgIyBCZWZvcmUgdGhlIGJvZHkgaXMgcmVhZCBvciBhbnl0aGluZyBpcyBkZWNpZGVk"
    "OiB0aGlzIGlzIHRoZSBvbmx5IGhhbmRsZXIgdGhhdCBjaGFuZ2VzXG4gICAgICAgICMgYW55dGhpbmcsIGFuZCBhbiB1bmF1"
    "dGhlbnRpY2F0ZWQgY2FsbGVyIGdldHMgYSBzZW50ZW5jZSByYXRoZXIgdGhhbiBhIDIwMC5cbiAgICAgICAgcmVmdXNlZCA9"
    "IHdyaXRlX3JlZnVzZWQoc2VsZilcbiAgICAgICAgaWYgcmVmdXNlZDpcbiAgICAgICAgICAgIG5vdGVfYWN0aW9uKFwicmVm"
    "dXNlZCB3cml0ZVwiLCBwYXJ0cy5wYXRoLCByZWZ1c2VkLCBjYWxsZXI9Y2FsbGVyKVxuIiwgIm9sZF9yYW5nZSI6IFs3OTAw"
    "LCA3OTA0XSwgIm5ld19yYW5nZSI6IFs3OTMyLCA3OTM5XX0sIHsib2xkIjogIiAgICAgICAgICAgICAgICBub3RlX2FjdGlv"
    "bihcImRlbW8gdXBcIiwgXCIlcyA8LSAlcyAoJXMpXCIgJSAobmFtZSwgc3ViZGlyLCBraW5kKSwgYW5zd2VyLmdldChcIm91"
    "dHB1dFwiKSBvciBhbnN3ZXIpXG4iLCAibmV3IjogIiAgICAgICAgICAgICAgICBub3RlX2FjdGlvbihcImRlbW8gdXBcIiwg"
    "XCIlcyA8LSAlcyAoJXMpXCIgJSAobmFtZSwgc3ViZGlyLCBraW5kKSwgYW5zd2VyLmdldChcIm91dHB1dFwiKSBvciBhbnN3"
    "ZXIsXG4gICAgICAgICAgICAgICAgICAgICAgICAgICAgY2FsbGVyPWNhbGxlcilcbiIsICJvbGRfcmFuZ2UiOiBbNzkzOCwg"
    "NzkzOF0sICJuZXdfcmFuZ2UiOiBbNzk3MywgNzk3NF19LCB7Im9sZCI6ICIgICAgICAgICAgICAgICAgbm90ZV9hY3Rpb24o"
    "XCJkZW1vIGRvd25cIiwgbmFtZSwgYW5zd2VyLmdldChcIm91dHB1dFwiKSBvciBhbnN3ZXIpXG4iLCAibmV3IjogIiAgICAg"
    "ICAgICAgICAgICBub3RlX2FjdGlvbihcImRlbW8gZG93blwiLCBuYW1lLCBhbnN3ZXIuZ2V0KFwib3V0cHV0XCIpIG9yIGFu"
    "c3dlciwgY2FsbGVyPWNhbGxlcilcbiIsICJvbGRfcmFuZ2UiOiBbNzk1OSwgNzk1OV0sICJuZXdfcmFuZ2UiOiBbNzk5NSwg"
    "Nzk5NV19LCB7Im9sZCI6ICIgICAgICAgICAgICBub3RlX2FjdGlvbihcInByb3ZpZGVyXCIsIHN0cihkYXRhLmdldChcInBy"
    "b3ZpZGVyXCIpKSwgYm9keSlcbiAgICAgICAgICAgIHJldHVybiBzZWxmLl9qc29uKGJvZHksIHN0YXR1cylcblxuICAgICAg"
    "ICBpZiBwYXJ0cy5wYXRoID09IFwiL2FwaS9kYXNoL21lc3NlbmdlclwiOlxuICAgICAgICAgICAgYm9keSwgc3RhdHVzID0g"
    "bWVzc2VuZ2VyX2FwcGx5KGRhdGEpXG4iLCAibmV3IjogIiAgICAgICAgICAgIG5vdGVfYWN0aW9uKFwicHJvdmlkZXJcIiwg"
    "c3RyKGRhdGEuZ2V0KFwicHJvdmlkZXJcIikpLCBib2R5LCBjYWxsZXI9Y2FsbGVyKVxuICAgICAgICAgICAgcmV0dXJuIHNl"
    "bGYuX2pzb24oYm9keSwgc3RhdHVzKVxuXG4gICAgICAgIGlmIHBhcnRzLnBhdGggPT0gXCIvYXBpL2Rhc2gvbWVzc2VuZ2Vy"
    "XCI6XG4gICAgICAgICAgICBib2R5LCBzdGF0dXMgPSBtZXNzZW5nZXJfYXBwbHkoZGF0YSwgY2FsbGVyPWNhbGxlcilcbiIs"
    "ICJvbGRfcmFuZ2UiOiBbNzk2OSwgNzk3M10sICJuZXdfcmFuZ2UiOiBbODAwNSwgODAwOV19LCB7Im9sZCI6ICIgICAgICAg"
    "ICAgICAgICAgbm90ZV9hY3Rpb24oXCJyaWcuY29uZlwiLCBcIixcIi5qb2luKHNvcnRlZChjaGFuZ2VkKSksIGNoYW5nZWQp"
    "XG4iLCAibmV3IjogIiAgICAgICAgICAgICAgICBub3RlX2FjdGlvbihcInJpZy5jb25mXCIsIFwiLFwiLmpvaW4oc29ydGVk"
    "KGNoYW5nZWQpKSwgY2hhbmdlZCwgY2FsbGVyPWNhbGxlcilcbiIsICJvbGRfcmFuZ2UiOiBbNzk3OSwgNzk3OV0sICJuZXdf"
    "cmFuZ2UiOiBbODAxNSwgODAxNV19LCB7Im9sZCI6ICIgICAgICAgICAgICAgICAgbm90ZV9hY3Rpb24oXCJzZXR0aW5nc1wi"
    "LCBcIixcIi5qb2luKHNvcnRlZChjaGFuZ2VkKSksIGNoYW5nZWQpXG4iLCAibmV3IjogIiAgICAgICAgICAgICAgICBub3Rl"
    "X2FjdGlvbihcInNldHRpbmdzXCIsIFwiLFwiLmpvaW4oc29ydGVkKGNoYW5nZWQpKSwgY2hhbmdlZCwgY2FsbGVyPWNhbGxl"
    "cilcbiIsICJvbGRfcmFuZ2UiOiBbNzk4NiwgNzk4Nl0sICJuZXdfcmFuZ2UiOiBbODAyMiwgODAyMl19LCB7Im9sZCI6ICIg"
    "ICAgICAgICAgICBub3RlX2FjdGlvbihcImRpc3BhdGNoXCIsIFwiJXMvJXNcIiAlIChwcm9qZWN0LCB0YXNrKSwgYm9keSlc"
    "biIsICJuZXciOiAiICAgICAgICAgICAgbm90ZV9hY3Rpb24oXCJkaXNwYXRjaFwiLCBcIiVzLyVzXCIgJSAocHJvamVjdCwg"
    "dGFzayksIGJvZHksIGNhbGxlcj1jYWxsZXIpXG4iLCAib2xkX3JhbmdlIjogWzc5OTgsIDc5OThdLCAibmV3X3JhbmdlIjog"
    "WzgwMzQsIDgwMzRdfSwgeyJvbGQiOiAiICAgICAgICAgICAgICAgICAgICAgICAgbm90ZV9hY3Rpb24oXCJyb29tIHJ1blwi"
    "LCBjaWQsIHJlc3BvbnNlLnN0YXR1cylcbiAgICAgICAgICAgICAgICAgICAgICAgIF9DQUNIRS5wb3AoXCJkYXNoX3Jvb21z"
    "XCIsIE5vbmUpXG4gICAgICAgICAgICAgICAgICAgICAgICByZXR1cm4gc2VsZi5fanNvbih7XCJva1wiOiBUcnVlLCBcInN0"
    "YXR1c1wiOiByZXNwb25zZS5zdGF0dXN9KVxuICAgICAgICAgICAgICAgIGV4Y2VwdCBFeGNlcHRpb24gYXMgZXJyb3I6ICAg"
    "ICAgICAgICAgICAgICAgICAgICAgICAgICAjIG5vcWE6IEJMRTAwMVxuICAgICAgICAgICAgICAgICAgICBub3RlX2FjdGlv"
    "bihcInJvb20gcnVuXCIsIGNpZCwgZXJyb3IpXG4iLCAibmV3IjogIiAgICAgICAgICAgICAgICAgICAgICAgIG5vdGVfYWN0"
    "aW9uKFwicm9vbSBydW5cIiwgY2lkLCByZXNwb25zZS5zdGF0dXMsIGNhbGxlcj1jYWxsZXIpXG4gICAgICAgICAgICAgICAg"
    "ICAgICAgICBfQ0FDSEUucG9wKFwiZGFzaF9yb29tc1wiLCBOb25lKVxuICAgICAgICAgICAgICAgICAgICAgICAgcmV0dXJu"
    "IHNlbGYuX2pzb24oe1wib2tcIjogVHJ1ZSwgXCJzdGF0dXNcIjogcmVzcG9uc2Uuc3RhdHVzfSlcbiAgICAgICAgICAgICAg"
    "ICBleGNlcHQgRXhjZXB0aW9uIGFzIGVycm9yOiAgICAgICAgICAgICAgICAgICAgICAgICAgICAgIyBub3FhOiBCTEUwMDFc"
    "biAgICAgICAgICAgICAgICAgICAgbm90ZV9hY3Rpb24oXCJyb29tIHJ1blwiLCBjaWQsIGVycm9yLCBjYWxsZXI9Y2FsbGVy"
    "KVxuIiwgIm9sZF9yYW5nZSI6IFs4MDMxLCA4MDM1XSwgIm5ld19yYW5nZSI6IFs4MDY3LCA4MDcxXX0sIHsib2xkIjogIiAg"
    "ICAgICAgICAgICAgICAgICAgICAgIG5vdGVfYWN0aW9uKFwicm9vbSBzdG9wXCIsIGNpZCwgcmVzcG9uc2Uuc3RhdHVzKVxu"
    "ICAgICAgICAgICAgICAgICAgICAgICAgX0NBQ0hFLnBvcChcImRhc2hfcm9vbXNcIiwgTm9uZSlcbiAgICAgICAgICAgICAg"
    "ICAgICAgICAgIHJldHVybiBzZWxmLl9qc29uKHtcIm9rXCI6IFRydWUsIFwic3RhdHVzXCI6IHJlc3BvbnNlLnN0YXR1c30p"
    "XG4gICAgICAgICAgICAgICAgZXhjZXB0IEV4Y2VwdGlvbiBhcyBlcnJvcjogICAgICAgICAgICAgICAgICAgICAgICAgICAg"
    "ICMgbm9xYTogQkxFMDAxXG4gICAgICAgICAgICAgICAgICAgIG5vdGVfYWN0aW9uKFwicm9vbSBzdG9wXCIsIGNpZCwgZXJy"
    "b3IpXG4iLCAibmV3IjogIiAgICAgICAgICAgICAgICAgICAgICAgIG5vdGVfYWN0aW9uKFwicm9vbSBzdG9wXCIsIGNpZCwg"
    "cmVzcG9uc2Uuc3RhdHVzLCBjYWxsZXI9Y2FsbGVyKVxuICAgICAgICAgICAgICAgICAgICAgICAgX0NBQ0hFLnBvcChcImRh"
    "c2hfcm9vbXNcIiwgTm9uZSlcbiAgICAgICAgICAgICAgICAgICAgICAgIHJldHVybiBzZWxmLl9qc29uKHtcIm9rXCI6IFRy"
    "dWUsIFwic3RhdHVzXCI6IHJlc3BvbnNlLnN0YXR1c30pXG4gICAgICAgICAgICAgICAgZXhjZXB0IEV4Y2VwdGlvbiBhcyBl"
    "cnJvcjogICAgICAgICAgICAgICAgICAgICAgICAgICAgICMgbm9xYTogQkxFMDAxXG4gICAgICAgICAgICAgICAgICAgIG5v"
    "dGVfYWN0aW9uKFwicm9vbSBzdG9wXCIsIGNpZCwgZXJyb3IsIGNhbGxlcj1jYWxsZXIpXG4iLCAib2xkX3JhbmdlIjogWzgw"
    "NDUsIDgwNDldLCAibmV3X3JhbmdlIjogWzgwODEsIDgwODVdfSwgeyJvbGQiOiAiICAgICAgICAgICAgICAgICAgICAgICAg"
    "bm90ZV9hY3Rpb24oXCJyb29tIGRlbGV0ZVwiLCBjaWQsIHJlc3BvbnNlLnN0YXR1cylcbiIsICJuZXciOiAiICAgICAgICAg"
    "ICAgICAgICAgICAgICAgbm90ZV9hY3Rpb24oXCJyb29tIGRlbGV0ZVwiLCBjaWQsIHJlc3BvbnNlLnN0YXR1cywgY2FsbGVy"
    "PWNhbGxlcilcbiIsICJvbGRfcmFuZ2UiOiBbODA1NiwgODA1Nl0sICJuZXdfcmFuZ2UiOiBbODA5MiwgODA5Ml19LCB7Im9s"
    "ZCI6ICIgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICBjaWRbOjhdLCBnb25lIG9yIHdoeSBvciBcIm5vbmUg"
    "Zm91bmRcIilcbiIsICJuZXciOiAiICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgY2lkWzo4XSwgZ29uZSBv"
    "ciB3aHkgb3IgXCJub25lIGZvdW5kXCIsIGNhbGxlcj1jYWxsZXIpXG4iLCAib2xkX3JhbmdlIjogWzgwNjcsIDgwNjddLCAi"
    "bmV3X3JhbmdlIjogWzgxMDMsIDgxMDNdfSwgeyJvbGQiOiAiICAgICAgICAgICAgICAgICAgICBub3RlX2FjdGlvbihcInJv"
    "b20gZGVsZXRlXCIsIGNpZCwgZXJyb3IpXG4iLCAibmV3IjogIiAgICAgICAgICAgICAgICAgICAgbm90ZV9hY3Rpb24oXCJy"
    "b29tIGRlbGV0ZVwiLCBjaWQsIGVycm9yLCBjYWxsZXI9Y2FsbGVyKVxuIiwgIm9sZF9yYW5nZSI6IFs4MDcyLCA4MDcyXSwg"
    "Im5ld19yYW5nZSI6IFs4MTA4LCA4MTA4XX0sIHsib2xkIjogIiAgICAgICAgICAgICAgICBub3RlX2FjdGlvbihcInJldmll"
    "d2VyIGFza2VkXCIsIGNpZFs6OF0sIGJyYW5jaClcbiIsICJuZXciOiAiICAgICAgICAgICAgICAgIG5vdGVfYWN0aW9uKFwi"
    "cmV2aWV3ZXIgYXNrZWRcIiwgY2lkWzo4XSwgYnJhbmNoLCBjYWxsZXI9Y2FsbGVyKVxuIiwgIm9sZF9yYW5nZSI6IFs4MTA1"
    "LCA4MTA1XSwgIm5ld19yYW5nZSI6IFs4MTQxLCA4MTQxXX1d"
)

PATCHES = json.loads(base64.b64decode("".join(_PATCHES_B64.split())).decode("utf-8"))

text = io.open(TARGET, encoding="utf-8", newline="\n").read()
before = text

MARKER = "def caller_of(handler):"
if MARKER not in text:
    for idx, p in enumerate(PATCHES):
        old, new = p["old"], p["new"]
        count = text.count(old)
        assert count == 1, ("patch %d (old lines %s) not unique in %s (count=%d) - the live file "
                            "has drifted from what this patch expects" % (idx, p["old_range"], TARGET, count))
        text = text.replace(old, new, 1)
    print("  accepted-write caller logging patched in (%d hunks)" % len(PATCHES))

if text == before:
    print("  already patched, nothing to do")
    sys.exit(0)

ast.parse(text)                                                    # never install something that will not run

backup = TARGET + ".bak-calleraddr"
if not os.path.exists(backup):
    shutil.copy2(TARGET, backup)
mode = os.stat(TARGET).st_mode & 0o777
fresh = TARGET + ".new"
with io.open(fresh, "w", encoding="utf-8", newline="\n") as handle:
    handle.write(text)
os.chmod(fresh, mode)
os.replace(fresh, TARGET)
print("  installed: %s (backup %s)" % (TARGET, backup))
