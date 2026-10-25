---
name: cross-project-work
description: >
  Editing code that several projects share: find every consumer from the generated map, one
  conversation or several, verify each consumer afterwards.
triggers: [спільний, спільного, спільне, перетин, перетинається, залежність, залежить, dependencies, dependents, consumers, використовує, використовується, хто ще, вплив, impact, monorepo, sibling, рефактор, breaking, components, foundation, пакет, package]
---

# Editing shared code: find the consumers first

Projects under `/workspace` are siblings, and several of them consume shared packages from
other sibling directories. A change inside a shared package changes **every consumer at
once** — so the first question is never "how do I change this", it is "who else uses it".

## STOP. Read the map before your first shell command

```
cat /workspace/free-llm-studio/shared-map.md
```

That is your first tool call on any question about shared code, dependencies or who uses what.
It is generated from the projects themselves and lists, for every package, every consumer —
direct and through wrappers — with the evidence for each. Reading it costs one call. Deriving
the same answer with `find`/`grep` has been measured at 25 calls and over a million tokens, and
it produced nothing the map does not already contain.

Do not rely on a map you remember from another conversation, and do not trust lists baked into
any skill: those go stale silently, which is worse than having none. The file is regenerated
daily and on every configuration apply; if you believe it is behind reality, run
`shared-map-gen` (host) or say so.

Explore by hand only when the map genuinely does not answer the question — and then say
explicitly what it was missing, so the generator gets fixed instead of quietly bypassed.

If the file is absent and cannot be regenerated, work these four signals yourself; no single
one is complete:

| signal | where |
|---|---|
| PHP path repositories and local requires | `<project>/composer.json` |
| pinned local packages | `<project>/package.json` — deps starting `file:` `link:` `workspace:` |
| build aliases | `vite.config.*`, `webpack.mix.js` — aliases resolving to `../<sibling>` |
| bare imports | grep a package's declared name across the other projects' source |

Aliases and bare imports matter most: a project can consume a shared package with nothing in
its manifest, and a package inside a shared directory can wrap another one, so a
manifest-only check reports one consumer where there are three.


## One conversation or several?

- **The change lands in shared code → ONE conversation.** You have to verify every consumer
  against the same change, and splitting invites the half-applied state: one consumer fixed,
  another left broken, nobody holding both halves. That has happened here.
- **Unrelated tasks in different projects → separate conversations.** Every model call
  re-sends the whole fixed prompt, so a task needing 30 calls pays it 30 times. Two focused
  conversations are cheaper and shorter than one carrying several projects for work that does
  not overlap.
- **Reading or comparing several projects → one conversation is fine.** Measured: 31 tool
  calls across four directories with no confusion between them.

If asked for two unrelated things in two projects in one conversation, say so and offer to
split. Never split a shared-code change.

## After changing shared code, know every consumer

A green result in one consumer proves nothing about the others, so every consumer is proven, once, by the rig.
Take the consumer list from the map. Then, by the tree you work in:

- **In a library tree (`components/*`, `libs/*`):** name the consumers in your outcome note and run nothing of
  theirs. The rig proves the change on them after you finish, and a call that names another project's `app=` is
  refused. Prove only the library itself, with its own `app=` and your `worktree=`.
- **In an application:** prove that application, and only it, with its own tools:

```
serverkit run_tests app=<this project>            # PHP/feature suites
serverkit run_phpunit app=<this project>          # when the change is PHP
serverkit run_npm_script app=<this project> script=build   # a frontend package must build per app
serverkit migration_status app=<this project>     # when migrations are involved
```

Frontend especially: shared frontend packages are pulled in through each app's own build config, so a build in
one app says nothing about another. Report per consumer: "A proven by the rig, B not yet" is useful, "tests
pass" is not. One not run is unknown, and unknown is not green: the merge gate holds it.

## Watch for

- **Per-app configuration is not shared.** Brand tokens, build config and env belong to the
  individual project even when the code they style or bundle is shared. A fix that belongs to
  one app's look goes in that app, not in the shared theme.
- **Reach is uneven.** One consumer may use a shared base class fifteen times and another
  once. Grep the other consumers before assuming a change is safe there.
- **Versions differ where they are not shared.** Check the other project's
  `composer.json`/`package.json` rather than assuming parity of framework or language version.
- **Never quote a file path, class or option you have not opened in this conversation.** A
  plausible-looking path is exactly what a model invents, and it has happened here. Use the
  map to reach the right directory, then read the file before describing its contents.
- **Never commit in any of the repositories without explicit approval** — see
  `[[safe-code-changes]]`. A shared change spans repositories, which makes an unapproved
  commit that much worse.

## Which projects and packages this is about

This rule is about **two applications**: `kontrl` and `vicus`. What they share lives in five packages:

* PHP — `libs/php-foundation` (in both composer files as `kontrl/foundation`, a path repository);
* frontend — `libs/@foundation/app-kernel`, `app-widgets`, `base-state`, `theme-core` (aliases in
  kontrl's `vite.config.ts` and vicus's `vite.config.js`).

`components/*` is a different story: those are public or internal libraries with consumers of their own, and
this rule does not apply to them. There is no third application yet; when one appears, this section has to be
rewritten rather than stretched over it.

### The reverse direction: the proof goes up

The dependency goes down, **the verification goes up**. An edit in `libs/php-foundation` or
`libs/@foundation/*` is not proven by the package's own run: that only says the package still builds. Only the
applications that use it can say that nothing broke.

So a shared change counts as done when **both** applications are green, and the rig is what shows it: after
the room that edited the package finishes, the gate runs the applications that import it. The room itself runs
no application's suite. One red means the edit is not ready, even if the package is green; one not run is
"unknown", and the unknown is not green.

The bridge's gate already knows this: it measures every application the task names and demands green from all
of them. So if you touch shared code, **both** projects must be in the task's record — otherwise one is
checked while the other is the one that breaks.

### The direction of dependency is downwards only, and that is measured

The map (`shared-map.md`, generated daily) shows: kontrl and vicus consume all five packages;
**no foundation package consumes an application**. Confirmed by search as well: in `php-foundation` the
mentions of kontrl and vicus appear only in comments — and those say precisely that a project's class is
deliberately **not** mentioned.

The model to follow is `php-foundation/src/Blog/Models/Blog.php`: where the projects genuinely differ
(`LanguagesEnum` has `en/uk` in kontrl and `en/ru/ua` in vicus, the category classes differ), the shared code
takes the difference **as a parameter or as configuration** rather than reaching upwards for it. If there is
no such path for your thing, it is not ready to become shared.

If you do find a call to `App\...` or an import from a project directory inside foundation, that is a defect,
not a model to follow: report it separately, with the file and the line.

## Where new code goes: four checks

The question "is this base or project code?" cannot be settled by eye: at the moment of writing, everything
looks generic. Hence four checks, and **all four** have to pass — otherwise the code stays in the project. The
default is the project: lifting a thing into `libs/php-foundation` (or `libs/@foundation`) later is cheap, while
pulling somebody else's concept out of a shared package is expensive, because every consumer must be verified.

1. **A name with no project nouns.** If the thing cannot be named without mentioning a project concept
   (`Tariff`, `Company`, `WorkOrder`, `Passport` specifics), it is project logic. Fine: `LocalizedJsonField`,
   `MoneyFormatter`, `IdempotentWebhook`, `CsvStreamWriter`. Not fine:
   `TariffOrderStatus`, `CompanyLimits`.
2. **Dependencies downwards only.** Foundation does not import a project's models, enums, config, facades or
   migrations. If moving it means dragging "just a little" from kontrl or vicus in there, the thing is not
   base — or it still needs splitting.
3. **A second consumer exists today.** Not "it will be needed later", but: there is a second place using it
   now, or a person explicitly asked for a shared implementation. One consumer — leave it in the project. You
   move it out when the second appears, and you move it out together with that caller.
4. **It is testable without the project.** If a test needs the project's migrations, seeders or fixtures, this
   is not foundation's shape. A base thing is verified by its own test inside the package.

### When all four have passed

* read `shared-map.md` and name **every** existing consumer of the package — in the report, as a number;
* put the implementation in the package **together with a test in the package**;
* move both places onto it in one go; leaving one project on the old copy is exactly the divergence the rule
  exists to prevent;
* in the report, say what became shared and which consumers were verified by a run.

### The antipattern this rule cancels

Copying a working class from kontrl into vicus "so as not to break the shared code". Two copies diverge at the
first edit, and after that every bug is fixed twice — or, more often, once. If you do copy, say so plainly in
the report as a deliberate decision with a reason, not silently.

### If the checks contradict each other

Say so to the person in one line: what pulls it into the project, what into the package, and which of the two
costs you choose. The rule exists to make the decision visible, not to have it guessed.
