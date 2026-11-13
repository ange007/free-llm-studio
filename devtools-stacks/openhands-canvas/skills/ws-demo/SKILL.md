---
name: ws-demo
description: How a project gets a demo - commit a compose.demo.yaml, draft it with init_demo, serve a branch with serve_for.
triggers:
- demo
- демо
- compose.demo.yaml
- serve_for
- init_demo
---

# ws-demo

1. A project declares its demo in `compose.demo.yaml` in its root: plain docker compose that runs anywhere with `docker compose -f compose.demo.yaml up -d --build`.
2. Use an image or a `build:` with a relative context, and an ordinary port publish such as `"${DEMO_PORT:-8080}:80"`.
3. No proxy labels, no absolute paths, no secrets in it. Write `${NAME}` for a secret.
4. `init_demo(project, worktree)` writes a draft from package.json or composer.json into your tree. It never overwrites an existing file.
5. Read the draft and fix what the manifests could not know: the directory the pages live in, a step after `build`.
6. Leave the file in your tree with the rest of your work; the rig commits it.
7. `serve_for(project, ref=<tree key>, minutes=60)` builds and serves your tree before anything is merged. Put the URL it prints in your report.
8. `serve_for("<project>-demo")` serves the project's own checkout.
9. The host adds its own port, route, network and read-only mounts. It refuses a file that reaches outside the project (a host path, `privileged`, a host namespace, a secret-looking literal) and says why. Fix the file, not the host.
10. `.freellm/deploy` (and the older `.rig/deploy`) still works for projects that have not moved, and serves the tree unbuilt.
11. Persistent ServerKit Docker apps stay under their project's control by default. To opt a demo or test app into automatic idle sleep/wake, commit an empty `.freellm/idle-managed` file (the older `.rig/idle-managed` marker is read during migration). Only apps ServerKit reports as served for that marked project are eligible; PHP development apps and unrelated ServerKit apps are left alone.
