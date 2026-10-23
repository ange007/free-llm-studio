# shellcheck shell=bash
# sk-run-newapp.sh - `new-app` (and so `preview`, which becomes a new-app): builds, routes and publishes a stack
# (sourced by sk-run, never run alone). The argument checks stay in sk-run; this runs after them.
# Installed beside sk-validate.py as /usr/local/lib/sk-run-newapp.sh.

verb_new_app() {
  name="$app"; kind="${arg:-php}"
  case "$name" in
    [a-z][a-z0-9-]*) : ;;
    *) deny "bad app name '$name'" ;;
  esac
  [ ${#name} -le 21 ] || deny "app name too long"
  is_project_app "$name" && deny "'$name' is a managed application"
  [ -e "$STACKS/$name" ] && deny "stack '$name' already exists"

  # What the project says it wants, for whatever the caller did not say. The positional form still
  # wins outright, so every call that worked before this existed works the same; a project with no
  # declaration falls through to exactly the old defaults below.
  # A preview reads the project's declaration and serves the room's tree with it.
  if [ -n "$PREVIEW_SRC" ]; then decl="$PREVIEW_CANON"; else decl="$(declaring_project "$name")"; fi
  # First the project's own compose.demo.yaml - the room's tree's own when it carries one - with the tree
  # as the project directory. Only a call that names no kind and no subdirectory asks for it.
  demo_project=""; demo_file_dir=""
  if [ -z "$arg" ] && [ -z "$arg2" ] && [ -n "$decl" ]; then
    if [ -n "$PREVIEW_SRC" ] && [ -f "$PREVIEW_SRC/compose.demo.yaml" ]; then
      demo_project="$PREVIEW_SRC"; demo_file_dir="$PREVIEW_SRC"
    elif [ -f "$decl/compose.demo.yaml" ]; then
      demo_project="${PREVIEW_SRC:-$decl}"; demo_file_dir="$decl"
    fi
  fi
  if [ -n "$demo_project" ]; then
    kind=compose
    arg2="${demo_project#"$PROJECTS"/}"
    log "new-app $name: $demo_file_dir/compose.demo.yaml with project directory $demo_project"
  else
  [ -n "$PREVIEW_SRC" ] && [ -z "$(rig_decl_file "$decl" deploy)" ] &&
    deny "'$PREVIEW_PROJECT' declares no demo: write compose.demo.yaml in it (sk-run init-demo $PREVIEW_PROJECT drafts one), commit it, then preview"
  if [ -n "$decl" ]; then
    if [ -z "$arg" ]; then
      declared_kind="$(rig_deploy_field "$decl" kind)"
      [ -n "$declared_kind" ] && kind="$declared_kind"
    fi
    if [ -z "$arg2" ]; then
      declared_serve="$(rig_deploy_field "$decl" serve)"
      # Relative to the project, because that is where the file lives; `new-app`'s own argument is
      # relative to $PROJECTS, so the two are joined here and then checked exactly like any other.
      # A preview serves the same subdirectory of the room's tree.
      arg2="${PREVIEW_SRC:-$decl}"; arg2="${arg2#"$PROJECTS"/}"
      [ -n "$declared_serve" ] && arg2="$arg2/$declared_serve"
    fi
    log "new-app read $(rig_decl_file "$decl" deploy): kind=$kind subdir=${arg2:-.}"
  fi
  fi
  # A demo usually lives in a subdirectory of a project - a build output, a playground, a docs site. The
  # third argument names it, relative to the project root, and it is checked like every other path here.
  if [ -n "$arg2" ]; then
    case "$arg2" in
      *..*|/*) deny "subdirectory must be relative and must not contain .." ;;
      *[!a-zA-Z0-9._/@-]*) deny "bad characters in subdirectory" ;;
    esac
    src="$PROJECTS/$arg2"
  else
    src="$PROJECTS/$name"
  fi
  [ -d "$src" ] || deny "no directory $src"
  case "$kind" in php|static|compose) : ;; *) deny "kind must be php or static" ;; esac
  [ "$kind" = compose ] && [ -z "$demo_project" ] &&
    deny "kind compose comes from a project's compose.demo.yaml, not from an argument"

  mkdir -p "$STACKS/$name" || deny "cannot create stack dir"
  # A published port, because `<name>.now` only resolves where somebody added it by hand. The range is
  # small and deliberate; the first free one wins.
  demo_port=""
  # A stopped stack still owns its port - nothing listens on it, but its compose file publishes it, and
  # `.sk-port` beside every stack says which. Measured 2026-09-22: tr-probe took 8400 while pie-js-demo,
  # stopped by sk-mem's reclaim, still held it, and `up pie-js-demo` then failed with "Bind for
  # 0.0.0.0:8400 failed: port is already allocated".
  # Picked and recorded under one lock: the build below takes up to 1500 s, and a second `new-app` that picked
  # while this one was still building used to get the same number, because `.sk-port` was only written after
  # the route was added. A stack that is denied or removed takes its `.sk-port` (and so the reservation) with it.
  {
    flock -w 60 6 || deny "cannot take the port lock"
    taken_ports=" $(cat "$STACKS"/*/.sk-port 2>/dev/null | tr -s '[:space:]' ' ') "
    for candidate in $(seq 8400 8449); do
      case "$taken_ports" in *" $candidate "*) continue ;; esac
      if ! ss -ltn 2>/dev/null | grep -q ":$candidate "; then
        demo_port="$candidate"
        break
      fi
    done
    [ -n "$demo_port" ] || deny "no free port in 8400-8449"
    echo "$demo_port" > "$STACKS/$name/.sk-port.tmp" && mv -f "$STACKS/$name/.sk-port.tmp" "$STACKS/$name/.sk-port" ||
      deny "cannot record the port"
  } 6>/var/lock/sk-port.lock
  if [ "$kind" = compose ]; then
    # The project's compose.demo.yaml, checked, with the rig's override beside it (sk-demo.py). Its
    # build is compose's own and as heavy as any npm build, so it queues like one.
    heavy_guard -x
    # A project's own demo (not a preview of a room's tree, which is its working files by design) is built
    # from the committed base head, like every later rebuild (demo_make_context).
    ctx_env=""; ctx_head=""
    [ -z "$PREVIEW_SRC" ] && ctx_head="$(demo_base_head "$demo_project")"
    if [ -n "$ctx_head" ]; then
      demo_make_context "$name" "$demo_project" "$ctx_head" ||
        { rm -rf "$STACKS/$name"; deny "cannot make the build context from the committed head (the reason is above)"; }
      ctx_env="$STACKS/$name/context"
    fi
    SK_DEMO_CONTEXT="$ctx_env" python3 /usr/local/lib/sk-demo.py render "$name" "$demo_project" "$demo_port" "$demo_file_dir" 2>&1 ||
      { rm -rf "$STACKS/$name"; deny "$demo_file_dir/compose.demo.yaml was not accepted (the reason is above)"; }
  else
  if [ "$kind" = "php" ]; then
    # The demo runs on THE php image of the image table (rig-images.conf ROLE_PHP: php:8.3-cli plus composer, the applications'
    # extensions and GD with FreeType - a demo that draws text on an image dies with "Call to undefined function imagettftext"
    # on a plain php image, measured on poster-gen), by its stable name: the compose file names it once and cannot follow a hash.
    # Built here on first use.
    php_out="$(timeout 1000 python3 "$RIG_IMAGES_PY" ensure php --stable 2>&1)" ||
      deny "the php image of the image table could not be built: $(printf '%s' "$php_out" | tail -n 2 | tr '\n' ' ')"
    image="$(printf '%s\n' "$php_out" | tail -n 1)"
    command_line='command: php -S 0.0.0.0:80 -t /app'
    mount="$src:/app"
  else
    image="nginx:alpine"
    command_line=""
    mount="$src:/usr/share/nginx/html:ro"
  fi
  {
    echo "# Created by sk-run for the agent. Dev server: started on demand, no restart policy."
    echo "services:"
    echo "  app:"
    echo "    image: $image"
    echo "    working_dir: /app"
    [ -n "$command_line" ] && echo "    $command_line"
    echo "    ports:"
    echo "      - \"$demo_port:80\""
    echo "    volumes:"
    echo "      - $mount"
    echo "    labels:"
    echo "      traefik.enable: true"
    echo "      traefik.http.routers.$name.rule: Host(\"$name.$DEV_DOMAIN\")"
    echo "      traefik.http.routers.$name.entrypoints: web"
    echo "      traefik.http.services.$name.loadbalancer.server.port: 80"
    # a-demo-named-app-hijacks-the-live-apps-nginx: `proxy` is not declared here any more. Compose
    # always adds a service's own name as a network alias on every network it manages the attachment
    # for, and every one of these stacks names its routed service `app` - the same bare name kontrl's
    # and vicus's own nginx look up on that same shared network. Traefik never reads this alias anyway
    # (sk-traefik-route.py targets the container by its compose-assigned name, `$name-app-1`, which
    # stays unique on its own); `proxy` is joined below, after `up`, by a plain `docker network connect`
    # that carries no alias at all.
  } > "$STACKS/$name/docker-compose.yml"
  fi
  : > "$STACKS/$name/.sk-managed"
  [ -z "$PV_DISPOSABLE" ] || echo "$PV_DISPOSABLE" > "$STACKS/$name/$PV_TREE_MARK"
  # Beside the marker and before `docker compose up`: a call killed half-way must still leave a stack
  # that removes itself. `expire` (every minute, sk-serve-expire.timer) reads it.
  if [ -n "$SERVE_MINUTES" ]; then
    serve_until=$(( $(date +%s) + SERVE_MINUTES * 60 ))
    echo "$serve_until" > "$STACKS/$name/.sk-expires"
    log "new-app name=$name is temporary: ${SERVE_MINUTES} min, until $(date -u -d "@$serve_until" +%FT%TZ)"
  fi
  log "new-app name=$name kind=$kind src=$src"
  # A demo serves files from the synced share, where a file written by an agent lands as 0600 and nginx
  # answers 403 for it (measured: examples/editor.html, while index.html beside it was fine). This
  # normalises what it is about to serve - read for everyone, traverse on directories, no write bits, no
  # ownership change - inside the published directory only.
  # A compose demo does not serve the tree: its build reads it, as root, and its binds are read-only.
  if [ "$kind" != compose ] && [ -d "$src" ]; then
    unreadable=$(find "$src" -type f ! -perm -o+r 2>/dev/null | wc -l)
    find "$src" -type d ! -perm -o+rx -exec chmod o+rx {} + 2>/dev/null || true
    find "$src" -type f ! -perm -o+r -exec chmod o+r {} + 2>/dev/null || true
    [ "${unreadable:-0}" -gt 0 ] && log "new-app made $unreadable file(s) world-readable under $src"
  fi
  cd "$STACKS/$name" || deny "cannot enter stack dir"
  if [ "$kind" = compose ]; then
    # compose's own build, every time: the demo is the code in the tree, and the output stays in the image.
    timeout 1500 docker compose up -d --build 2>&1
    rc=$?
    if [ "$rc" -ne 0 ]; then
      echo "the demo did not build or start (exit $rc); the stack is removed again, nothing is left behind"
      # a-room-ends-with-a-card-the-owner-can-open-exit: remove_stack sets the global rc (compose down's
      # status), so the marker printed after it said 0 for a build that had failed.
      build_rc=$rc
      cd / && remove_stack "$name" >/dev/null 2>&1
      echo "---EXIT:$build_rc---"
      exit 0
    fi
    h="${ctx_head:-$(demo_base_head "$demo_project")}"; [ -n "$h" ] && echo "$h" > "$STACKS/$name/.sk-built-head"
  else
    timeout 300 docker compose up -d 2>&1
    rc=$?
  fi
  # a-demo-named-app-hijacks-the-live-apps-nginx: the routed service joins `proxy` here, by container
  # id, with no alias - never through compose's own `networks:`, which would hand it the bare service
  # name (almost always `app`) as a network-wide alias and make it answer for that name to every other
  # stack sharing this network, kontrl's and vicus's own web included (measured 2026-09-28/29: vicus-web
  # and kontrl-web resolved `app` to a poster-gen demo and a preview, both named `app` in their own
  # compose file, and served 502s for over an hour). The container is still reachable by its own
  # compose-assigned name (`$name-<service>-1`), which is what sk-traefik-route.py already targets.
  if [ "$rc" -eq 0 ]; then
    web_svc=app
    [ -f "$STACKS/$name/.sk-serve-service" ] && web_svc="$(cat "$STACKS/$name/.sk-serve-service")"
    web_cid="$(docker compose ps -q "$web_svc" 2>/dev/null)"
    [ -n "$web_cid" ] && docker network connect proxy "$web_cid" 2>/dev/null
  fi
  host_ip=$(hostname -I 2>/dev/null | awk "{print \$1}")
  # The $DEMO_DOMAIN name is published over mDNS, so it resolves on every machine here with no hosts
  # line at all. A single label under `.local` can collide - this host answers for its own hostname, and
  # Traefik may already route that name somewhere else - so it is claimed only when no route mentions it
  # and nothing on the network answers for it; otherwise the stack goes without, and says so.
  demo_host="${name%-demo}.$DEMO_DOMAIN"
  mdns_why=""
  if grep -qF "\`$demo_host\`" /opt/stacks/traefik/dynamic.yml 2>/dev/null; then
    mdns_why="$demo_host is already in a Traefik route"
  elif timeout 6 getent hosts "$demo_host" >/dev/null 2>&1; then
    mdns_why="$demo_host already answers on this network"
  fi
  # labels alone route nothing here: this Traefik has only the file provider. A compose demo names the
  # service and the port its route goes to; every other stack is `app` on 80.
  route_extra=""
  [ -f "$STACKS/$name/.sk-serve-port" ] &&
    route_extra="$(cat "$STACKS/$name/.sk-serve-port") $(cat "$STACKS/$name/.sk-serve-service")"
  if [ -z "$mdns_why" ]; then
    python3 /usr/local/lib/sk-traefik-route.py add "$name" $route_extra 2>&1
  else
    SK_ROUTE_NO_LOCAL=1 python3 /usr/local/lib/sk-traefik-route.py add "$name" $route_extra 2>&1
    log "new-app name=$name gets no mDNS name: $mdns_why"
  fi
  [ -z "$mdns_why" ] && cat > "/etc/systemd/system/avahi-publish-$name.service" <<UNIT
[Unit]
Description=Publish $demo_host via mDNS (demo stack, created by sk-run)
After=avahi-daemon.service
Requires=avahi-daemon.service

[Service]
ExecStart=/usr/bin/avahi-publish-address -R $demo_host ${host_ip:-127.0.0.1}
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
  if [ -z "$mdns_why" ]; then
    systemctl daemon-reload 2>/dev/null
    systemctl enable --now "avahi-publish-$name.service" 2>/dev/null
  fi
  # In the order they were measured to work from another machine: Traefik by name, the port, mDNS.
  echo "URL: http://$name.$DEV_DOMAIN   (through Traefik, wherever *.$DEV_DOMAIN resolves to this host)"
  echo "URL: http://${host_ip:-127.0.0.1}:$demo_port   (the published port, no name needed)"
  if [ -z "$mdns_why" ]; then
    echo "URL: http://$demo_host   (mDNS)"
  else
    echo "MDNS: none - $mdns_why"
  fi
  [ "$kind" = compose ] &&
    echo "DEMO: built by compose from $demo_file_dir/compose.demo.yaml, project directory $demo_project; every 'up' rebuilds it"
  [ -n "$SERVE_MINUTES" ] &&
    echo "EXPIRES: $(date -u -d "@$serve_until" +%FT%TZ) - in ${SERVE_MINUTES} min this stack, its route and its mDNS name are removed; nobody has to call remove-app"
  echo "---EXIT:$rc---"
  exit 0
}
