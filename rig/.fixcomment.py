"""Restore the backticks the shell ate out of the policy comment.

Written as a file and run as a file: the same three names have now been swallowed twice by a quoted ssh
command, which is exactly the trap the `ws-steps` skill records.
"""
import io

PATH = "/etc/litellm/providers.yaml"
text = io.open(PATH, encoding="utf-8").read()

BAD = ("  # tier's quality floor is met by nothing free. The scarce models stay restricted to  by the\n"
       "  #  entries below, and  switches this back off at 85% of any purse window.")
GOOD = ("  # tier's quality floor is met by nothing free. The scarce models stay restricted to `plan-paid` by\n"
        "  # the `deny` entries below, and `opencode-usage` switches this back off at 85% of a purse window.")

assert BAD in text, "the mangled comment is not where expected"
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(BAD, GOOD))
print("comment repaired")
