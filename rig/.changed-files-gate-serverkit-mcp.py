#!/usr/bin/env python3
"""serverkit-mcp: lint_code/autofix_code tools, beside validate_code (rig-bridge-2026-09-29).

Whole-file patch (rig-change skill note: many small, non-contiguous hunks - the anchor here is the
entire previous file, checked by md5, not a list of short strings). Idempotent: a second run sees the
live md5 already equal the new content's own and says so. `ast.parse` before writing.

Run on 109 (docker image build context - rebuild the image) as root: python3 this.py [/opt/stacks/serverkit-mcp/server.py]
"""
import base64
import gzip
import hashlib
import os
import sys
import tempfile


PATH = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/serverkit-mcp/server.py"
BAK = PATH + ".bak-changed-files-gate-serverkit-mcp"
OLD_MD5 = "065e92a9f418e1e1c785b04c2ae868f2"
NEW_MD5 = "5de657cd6e6b95e8c75085ef554ab2aa"
NEW_B64 = (
    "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"
    "taDRQPK33yyVljrr1CO+TqDS0Oiet/ZJpb0qtAfsX9to1vWQ5K8z6NQh78SYu1732ro+//6ZVeuwr4Woa1hqaib+Oym288Xp"
    "KcirtSWqWXvTp9cWk1C5rmxHLU0128c7Lsfg2WlPDSOajCVPp8zx/d7hs4NnXx0NNMjWFmE5VFbdyIij5HqOFQphwby6toFm"
    "DnzrJTR9FGtBiqD1y59/+Z8Af/3pl//95U9//c+//scvf/nlv/Htz7/8RXtxkGHqcTo3TyHWQHkSDfjs0tY6cnBEvWW9h20x"
    "7Wqh5MKohoEbbTbDviXxjUjXmYtNSfdFmYEnb8cGt+MAfBFj6DiBKdIYLYJkhDGAE1bQ+Fp+wfESecQ2sNCe3kD/UFnGmKPX"
    "00rFTVjnWrY5eBa8+Hrv4b7NIQrK2xu8qY5eyfLzQo5m2ftoZVWR4mvORrBkxmYce3EA1L3LdVT3Ciy0CUd4RWa3HToWTmle"
    "tIUa8Vb0lKvd0+zW3EAFWDHDBBOiXCltlbgHzwsT2MCbRcXuceurfbmj5AXvKsHdcCEyI5OgEROwu7ttbzDsVGzxUorCM5c+"
    "0RvnwBLwroAhOaCCG0Hg4BmRNfRl9SCCaXWVEC4R1Bt67JSTRZ4EvaLqJRdcsZT5YPD5F598UgGP/Jxjht1z5Fn4ViQ42JVb"
    "POBUyyUqP/QZPxz3IlW3TtWqJUTFnVKP5KTkLe81u1vIEu6ylfvpA3wM2jvQj3qeVdzM50/r26fsxSfSr4W9DflBfpC6HraF"
    "Xoi+RBBuqHwZ/mxvSJFhzGUlEATTB2cDFznqjSs3ngWOGOeZpuT9OZC26T2IAnp7mSSyb8kmX2KPh/YXXe7n+j7KPv7OV0Me"
    "wJnZ5jPHVMJNznH8Wa+qsT/qlTZd9xQj3RPqk7Y8lk9i/lud+rpUu6oyn9hrYTv/4uCl3Ei3DOPq8us+jwa3O53jwd3PPvvk"
    "7gm67USjVQczqxOZHb+dskUytLRbUuexF2sq1MxSght7cgujgN9sqLxwtlYcMh5S3lUK93k8r2gTYh5rfPPWW97rKK67iC9O"
    "Z8X5Ap3aLVnIFkp+f/T82Y+p40e6JPj8I8uZ3hWeu5/u7HTWzwKLwtwVqNcJaD9Jh6n9vNZPetp4U4nMmI9v4N/G6LNsbR3y"
    "TUuGNh/qs+OTJqTCZR/B08U8J2uhDh5poKNnLoWv8OyqK2ZpXCQOUiEjibpysHI4hidwzpAW/LD7GPeBm8tw1pYDOQ2kKej2"
    "2wmPkG7AmPceUabv4NPF8dWuvZWIIbmiE3ay+di/utMFY9aib13PTt7pldrUeXrU3szi9Oh9qrgHG3nusuPp9Z+NTJlL170V"
    "63Vl1q6SDJ6362cZRB6pq+W+S0WKet2WG+0z66d3q0PG9jRv/VLl2zdufdyAsfeLevvvF7p5hCBtgoFjxxobd2WBzjVI8RGC"
    "Q7gkn8BlxZvIVd4WbDGjgrsb0JiYlloMSeTeqbIQaykCgGpp1PPPeMrl9/W19RJYRfU5OOnitX0kJuHN9PW9vcPqoCzvDq0v"
    "1tTiYW70XocvM15wl7v0SlW2dSUveSH2G0HdFXFEsO03aX1r75DgRlrWY2hswxV/nJNXtR0PXxzuPz74QTrDK8hbFzxeugvD"
    "GaKnfNW+6Mg+QfPGjAdIdYS2VbEJq9zwv0sQN4WtWtqF45q3jLujkK6ZdmERYerYMS3nnY2Sjre1K1TQv8sl3OlOeyBujO2e"
    "s6f2VJJ01neUG8EYJg623GEmm91CLxxDZIQOJucW4driFoxtdOCw9Q4943AxxVHdlg0O5TnYle0riHVXwTdfKjVdc3HXOkBo"
    "2SpKF5ZVjSupaApeZUCPVdFh5IBvVbdit9o52sPAdnIWRKrUpw7TNsISBysKV3UPol4iYs8P01O0d4t4t/RrHK1OsZx6ry/6"
    "UOS5EzRAW1gqn/Ne/IBab4zNrVrXFPbNzKqMrc0MlfO8aDxrJyx9e1k64HRDwPyYjuY6h9XdeQ0mY/igAiL8JTdVyk3B1ZWW"
    "Z7iwR1xUr4NM4AAhxP9DknSWEFcQMAnJGHfyvmOrlARMHhQbA5iMl6tIIsargIe219OSj6AyOc9memMPupD0vDiNR07XtZ2c"
    "IfP43B7KUNpMsCM551pd4rXMyAEoDR+4FpD6RuUwqTLYuLyBNyEA8HmCYnfj4LC9YWxK1CC+gSe50BSZ3OpZIMoEJNzZyKad"
    "8LO0t+BQby75A4rv2jaIY9YDuNoilS5IuzMP+hB9IubcQThlB5CD0GpC2YanBgVS4OUsR5+MNISZmO0Sfd6jXF173q16L4qu"
    "rRMjYsvXQCQ38UgcJVdD1OpAg/IG02pKb9EuTIZybME4bEUzoJpazENfhwuWgbqp62bSV0eeJh3p9ZmqWzIFqlIw0nTi2hxl"
    "RVxc4e5DddaBtKn1oqBkGdobGqfVlU5XyGcP/18B9dK7yv2U1SHldKgnIiiRFN3Gsy1eLC5P6LP7v/TdD1tD5ok2j6l+8f5/"
    "AzrCxNyxHkS0utlO4Ia065ulYe7lV2g7MfWSnMSv/j0X1rx5IcjGCY+Z9a3GnjR8GB/QCnIfUrlpbUEdW3SFQeHJdK35pY7j"
    "xdfWJ65KDmv7ueUe7P3iGyBv0LmC9sZgXqB+3yf0Gpm2LqEqh64jCvNy10MCMhxKgDoc8lqC4dAGqWQy3qmEpqa0oE3aReMm"
    "rPeMVrTH3AX/Vw4Qnt0W/rc5/I/BFscxibF+NRuvBYZqpQoYyFUY8lmTTeoBivPXuDothJ/4abc+JBvOKdPi9kE7pdKslEg3"
    "2NpiYoAkA1MgZt3ojAlenBOmffz1ORjfnzU0OZIYkuuUOlv/D238FyTHagAA"
)


def main():
    with open(PATH, encoding="utf-8", newline="") as fh:
        live = fh.read()
    live_md5 = hashlib.md5(live.encode("utf-8")).hexdigest()
    if live_md5 == NEW_MD5:
        print("already installed, nothing to do (md5 %s)" % live_md5[:8])
        return
    if live_md5 != OLD_MD5:
        sys.exit("live %s md5 %s matches neither the known pre-change (%s) nor post-change (%s) "
                 "content - someone else owns this difference, stopping" % (PATH, live_md5[:8],
                                                                            OLD_MD5[:8], NEW_MD5[:8]))
    new_text = gzip.decompress(base64.b64decode("".join(NEW_B64.split()))).decode("utf-8")
    if hashlib.md5(new_text.encode("utf-8")).hexdigest() != NEW_MD5:
        sys.exit("embedded payload does not match its own recorded md5 - corrupt script")
    import ast
    ast.parse(new_text)

    if not os.path.exists(BAK):
        with open(BAK, "w", encoding="utf-8", newline="") as out:
            out.write(live)
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".%s." % os.path.basename(PATH))
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(new_text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)

    with open(PATH, encoding="utf-8", newline="") as fh:
        check = fh.read()
    got = hashlib.md5(check.encode("utf-8")).hexdigest()
    if got != NEW_MD5:
        sys.exit("post-install md5 mismatch: got %s, want %s" % (got[:8], NEW_MD5[:8]))
    print("installed, md5 %s -> %s" % (live_md5[:8], got[:8]))


if __name__ == "__main__":
    main()
