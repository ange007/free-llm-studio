# -*- coding: utf-8 -*-
"""Make `--with-db` produce a gateway that starts, and never leave a dead one behind.

Measured on a clean container: `install.sh --with-db --unattended` created the database, wrote
`DATABASE_URL`, and then LiteLLM refused to boot at all -

    Exception: Unable to find Prisma binaries. Please run 'prisma generate' first.
    ERROR:    Application startup failed. Exiting.

and once that was fixed by hand, the next failure was one layer down:

    Authentication Error, The table `public.LiteLLM_VerificationToken` does not exist in the current database

So the database half needs two steps nobody had run: `prisma generate` (the client, whose generator binary
lives in the same bin directory and is not on PATH) and `prisma db push` (the schema). With both, on the
same container:

    readiness: 200 | key/list: 200
    workstation-key --name clean -> key printed, 17 models
    lane 200 | claude-sonnet-5 200 | plan-paid 403

Two more things this step now gets right, both learned the same way:

* **the proxy is restarted after the database is configured.** It was started before `DATABASE_URL` existed
  and never restarted, so the key step asked a proxy that had no database and got
  "Database not connected" - a confusing message for a step that had just created one.
* **a failure here disables the spend log rather than the gateway.** If the client cannot be generated or
  the schema cannot be pushed, `DATABASE_URL` is commented out and the proxy is restarted without it. A
  gateway with no spend log still answers both protocols and still routes; a gateway that will not boot
  answers nothing, and an installer must not leave that behind.
"""
import io

PATH = "/mnt/mega/free-llm/install.sh"
text = io.open(PATH, encoding="utf-8").read().replace("\r\n", "\n")

OLD = """        note "created, and DATABASE_URL written into $ETC/.env"
    fi
fi"""

NEW = """        note "created, and DATABASE_URL written into $ETC/.env"
    fi

    # LiteLLM talks to Postgres through Prisma, and Prisma needs two things done once per host: the client
    # generated, and the schema pushed. Neither happens on its own - measured on a clean container, the
    # proxy refused to boot with "Unable to find Prisma binaries", and after that with
    # "table public.LiteLLM_VerificationToken does not exist".
    #
    # The generator binary (`prisma-client-py`) sits in the same bin directory as the `prisma` CLI and is
    # not on PATH, which is why the PATH is set explicitly here.
    LITELLM_BIN="$(dirname "$(command -v litellm 2>/dev/null || echo /usr/local/bin/litellm)")"
    SCHEMA="$(find "$LITELLM_BIN/.." -name schema.prisma -path "*litellm/proxy*" 2>/dev/null | head -1)"
    if [ -n "$SCHEMA" ] && [ -x "$LITELLM_BIN/prisma" ]; then
        db_ok=1
        PATH="$LITELLM_BIN:$PATH" "$LITELLM_BIN/prisma" generate --schema "$SCHEMA" >/dev/null 2>&1 \\
            || db_ok=0
        if [ "$db_ok" = "1" ]; then
            set -a; . "$ETC/.env"; set +a
            PATH="$LITELLM_BIN:$PATH" "$LITELLM_BIN/prisma" db push --schema "$SCHEMA" \\
                --accept-data-loss --skip-generate >/dev/null 2>&1 || db_ok=0
        fi
        if [ "$db_ok" = "1" ]; then
            note "prisma client generated and the schema pushed"
        else
            # A gateway that will not boot is worse than one with no spend log: comment the URL out, say so,
            # and let the rest of the install produce something that answers.
            sed -i 's/^DATABASE_URL=/# DATABASE_URL disabled by install.sh (prisma setup failed): /' \\
                "$ETC/.env"
            WITH_DB=0
            note "[!!] prisma could not be set up; the spend log is off and the gateway will start without it"
            note "     the watchdogs that read history will say so; fix prisma and re-run with --with-db"
        fi
    else
        sed -i 's/^DATABASE_URL=/# DATABASE_URL disabled by install.sh (no prisma found): /' "$ETC/.env"
        WITH_DB=0
        note "[!!] no prisma CLI or schema found next to litellm; continuing without the spend log"
    fi
fi"""

if "prisma client generated and the schema pushed" in text:
    print("  the installer already sets prisma up")
else:
    assert OLD in text, "the spend-log step is not as expected"
    text = text.replace(OLD, NEW, 1)

# ---- and the key step asks a proxy that has been restarted since the database appeared
OLD_KEY = '''elif [ -x "$PREFIX/bin/workstation-key" ]; then
    "$PREFIX/bin/workstation-key" 2>&1 | sed 's/^/   /\''''
NEW_KEY = '''elif [ -x "$PREFIX/bin/workstation-key" ]; then
    # The proxy was started before the database existed on a first `--with-db` run, so it holds no Prisma
    # connection and every key call answers "Database not connected". One restart, then wait for it.
    systemctl restart litellm >/dev/null 2>&1 || true
    for _ in $(seq 1 40); do
        sleep 3
        [ "$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:4000/health/readiness)" = "200" ] \\
            && break
    done
    "$PREFIX/bin/workstation-key" 2>&1 | sed 's/^/   /\''''

if "so it holds no Prisma" in text:
    print("  the key step already restarts the proxy")
else:
    assert OLD_KEY in text, "the key step is not as expected"
    text = text.replace(OLD_KEY, NEW_KEY, 1)

io.open(PATH + ".bak-prisma", "w", encoding="utf-8").write(io.open(PATH, encoding="utf-8").read())
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  install.sh sets up prisma, restarts before asking for keys, and degrades instead of dying")
