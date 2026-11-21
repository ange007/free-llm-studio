"""Check the severity protocol after the switch to canonical English keys.

Both languages must parse, old records with Ukrainian severities must still be read, and the chat must still
show the Ukrainian words.
"""
import importlib.util

spec = importlib.util.spec_from_file_location("bridge", "/app/bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

english = """text before
```findings
blocker | app/X.php:10 | invented invoice line -> refuse
major | routes/api.php:12 | route with no test -> add one
minor | tests/ProbeTest.php:1 | name says nothing -> rename
```
VERDICT: changes needed
"""

ukrainian = """текст
```findings
блокер | app/X.php:10 | вигаданий рядок рахунка -> відмова
дрібне | tests/ProbeTest.php:1 | назва нічого не каже -> перейменувати
```
ВЕРДИКТ: треба правки
"""

for name, text in (("english", english), ("ukrainian", ukrainian)):
    found = bridge.parse_findings(text)
    print("%-9s parsed %d: %s" % (name, len(found), [f["severity"] for f in found]))

old_record = [{"severity": "дрібне", "where": "a.php:1", "what": "old record"},
              {"severity": "blocker", "where": "b.php:2", "what": "new record"}]
print("chat text:")
print(bridge.findings_text(old_record))
print("minor only:", [f["what"] for f in old_record if bridge.sev_key(f) == "minor"])
print("stripped:", repr(bridge.strip_machine_blocks(english)))
print("state block:", bridge.parse_state("```state\nverdict: accept\n```"))
