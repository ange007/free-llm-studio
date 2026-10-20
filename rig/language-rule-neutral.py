"""Make the language rule mirror the user instead of naming one language.

The suffix opened with "Everything the user reads is Ukrainian — your thoughts included". That is right
for this rig and wrong for anyone else's: whoever installs this speaks their own language, and a rule
that names ours makes the agent answer them in a language they may not read.

The skill `00-defaults.md` already had the general form — "Answer in the language you were addressed in
… If the deployment sets a default language, it is stated in the system message suffix". So the two
texts disagreed, and the suffix is the higher authority. Same failure shape as the `model-tiering`
contradiction: the agent picks one version or the other and it looks like model instability.

Now the suffix states the *mechanism* (mirror the request; a deployment default only when the request
gives no signal) and takes the default from `DEFAULT_LANG` in `/etc/rig.conf`. Unset means "mirror only".

The measured part is kept, because it is about a channel rather than a language: `thought` and the
`finish` message are what actually leak — 18 of 300 thoughts were in the wrong language while questions
were 4 of 4.
"""
import pathlib
import re
import subprocess

SUFFIX = pathlib.Path('/etc/openhands/system-suffix.md')
RIGCONF = pathlib.Path('/etc/rig.conf')

lang = ''
if RIGCONF.exists():
    match = re.search(r'^DEFAULT_LANG=(.*)$', RIGCONF.read_text(encoding='utf-8'), re.M)
    if match:
        lang = match.group(1).strip().strip('"').strip("'")

if not lang:
    lang = 'uk'
    body = RIGCONF.read_text(encoding='utf-8') if RIGCONF.exists() else ''
    if 'DEFAULT_LANG' not in body:
        RIGCONF.write_text(
            body.rstrip('\n')
            + '\n\n# Мова відповіді, коли в самому запиті сигналу немає (порожнє = лише дзеркалити\n'
              '# мову користувача). Код, логи й цитати це не змінює.\n'
              'DEFAULT_LANG=uk\n',
            encoding='utf-8',
        )
        print('rig.conf: додано DEFAULT_LANG=uk')

OLD_HEAD = '## Everything the user reads is Ukrainian — your thoughts included'

NEW_SECTION = f"""## Answer in the language of the request — thoughts and the finish message included

Mirror the language the person writes in. When the request gives no signal, this deployment's default is
**{lang}** (`DEFAULT_LANG` in `/etc/rig.conf`; leave it empty to mirror only).

The `thought` you attach to every action is forwarded into the user's chat exactly as written, so it is a
message to them, not private reasoning. Measured across three conversations: 18 of 300 thoughts came out
in the intended language while the questions were 4 of 4 — so the thought channel is the one that fails.
Write each thought in one line: what you are doing and why.

The same holds for the `message` you pass to `finish`: that text is the answer the user reads, and half
of them arrived in the wrong language. Files and code keep their own conventions — a `PLAN.md` or a
commit message in English is fine. Quoted errors, logs, paths and commands stay verbatim."""

text = SUFFIX.read_text(encoding='utf-8')

if OLD_HEAD not in text:
    raise SystemExit('the language section is not where it was — read the suffix before editing')

start = text.index(OLD_HEAD)
end = text.index('## Search with `rg`', start)

SUFFIX.write_text(text[:start] + NEW_SECTION + '\n\n' + text[end:], encoding='utf-8')
print('system-suffix.md: правило мови більше не називає одну мову')

result = subprocess.run(['oh-suffix-patch.py'], capture_output=True, text=True)
print('oh-suffix-patch.py:', (result.stdout or result.stderr).strip()[:200] or 'без виводу')
