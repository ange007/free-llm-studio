# Default sync-ignore list (draft, 2026-10-25)

Compiled from the github/gitignore templates (sources at the end) plus framework caches, for project folders synchronised between the
owner's PCs, a cloud drive and the rig server. Input for docs/design/2026-10-25-project-sources-and-sync.md: the data file will be
`devtools-stacks/sync/ignore.default`, translated by the rig to MEGAcmd `.megaignore` and rclone `--filter-from`.

**A sync ignore list is not a .gitignore.** It drops only what is regenerable or worthless to copy (build output, dependency trees, tool
caches, reports, OS/editor junk). Secrets, local config, data, keys and lock files are carried (section 3): the server copy needs them.
`.git` is handled by the rig, not by this list. Syntax: gitignore; a leading `/` = relative to the project root (or, per ecosystem, to the
folder holding the detection file). Patterns were reconstructed from reads of the templates - verify against the raw files before shipping.

## 1. GLOBAL (safe for every project)

```gitignore
# OS: macOS
.DS_Store
.AppleDouble
.LSOverride
._*
.DocumentRevisions-V100/
.fseventsd/
.Spotlight-V100/
.TemporaryItems/
.Trashes/
.VolumeIcon.icns
.com.apple.timemachine.donotpresent
.apdisk
__MACOSX/
# OS: Windows
Thumbs.db
ehthumbs.db
ehthumbs_vista.db
[Dd]esktop.ini
$RECYCLE.BIN/
*.stackdump
# OS: Linux
.fuse_hidden*
.directory
.Trash-*
.nfs*
nohup.out
# sync clients / downloads (own knowledge)
.dropbox
.dropbox.attr
.dropbox.cache/
.tmp.driveupload/
.tmp.drivedownload/
.stversions/
~syncthing~*.tmp
.syncthing.*.tmp
.debris/
*.crdownload
*.part
# Vim
[._]*.s[a-v][a-z]
!*.svg
[._]*.sw[a-p]
[._]s[a-rt-v][a-z]
[._]ss[a-gi-z]
[._]sw[a-p]
Session.vim
Sessionx.vim
.netrwhist
*~
[._]*.un~
*.swp
*.swo
# Emacs
\#*\#
.\#*
*.~undo-tree~
# JetBrains per-machine state only
.idea/**/workspace.xml
.idea/**/tasks.xml
.idea/**/usage.statistics.xml
.idea/**/shelf/
.idea/**/dictionaries/
.idea/**/dataSources/
.idea/**/dataSources.ids
.idea/**/dataSources.local.xml
.idea/**/sqlDataSources.xml
.idea/**/dynamic.xml
.idea/**/uiDesigner.xml
.idea/**/contentModel.xml
.idea/**/aws.xml
.idea/**/mongoSettings.xml
.idea/caches/
.idea/httpRequests/
.idea/replstate.xml
.idea/sonarlint/
.idea/sonarlint.xml
.idea_modules/
*.iws
cmake-build-*/
atlassian-ide-plugin.xml
# Visual Studio / VS Code caches
.vs/
.vscode-test/
.vscode/.browse.c_cpp.db*
.vscode/ipch/
.history/
.vshistory/
*.vsix
*.sublime-workspace
.metadata/
# temp / backup / crash
*.tmp
*.temp
~$*
.~lock.*#
*.orig
*.rej
*.pid
*.pid.lock
hs_err_pid*
replay_pid*
*.hprof
.scratch/
/tmp/
/.tmp/
# logs
*.log
/logs/
npm-debug.log*
yarn-debug.log*
yarn-error.log*
pnpm-debug.log*
lerna-debug.log*
# dependency trees with tool-unique names
node_modules/
jspm_packages/
web_modules/
.pnpm-store/
.npm/
.yarn/install-state.gz
.yarn/build-state.yml
.yarn/unplugged/
.venv/
.pub-cache/
Pods/
.terraform/
.terragrunt-cache/
.vagrant/
vcpkg_installed/
.gradle/
.kotlin/
# build / tool caches with unique dot-names
.cache/
.parcel-cache/
.next/
.nuxt/
.svelte-kit/
.angular/
.turbo/
.vite/
.astro/
.expo/
.expo-shared/
.docusaurus/
.vitepress/cache/
.vitepress/dist/
.vuepress/dist/
.serverless/
.fusebox/
.dynamodb/
.firebase/
.vercel/
.netlify/
.wrangler/
.swc/
.nx/cache/
.nx/workspace-data/
.sass-cache/
.eslintcache
.stylelintcache
*.tsbuildinfo
.node_repl_history
.tern-port
.dart_tool/
.pio/
.pioenvs/
.piolibdeps/
.cxx/
.externalNativeBuild/
.buildx-cache/
__pycache__/
*.py[cod]
*$py.class
.mypy_cache/
.dmypy.json
.pyre/
.pytype/
.ruff_cache/
.pytest_cache/
.hypothesis/
.tox/
.nox/
.ipynb_checkpoints/
.phpunit.result.cache
.phpunit.cache/
.php-cs-fixer.cache
.ccls-cache/
.clangd/
# test / coverage / reports
/coverage/
.nyc_output/
htmlcov/
.coverage
.coverage.*
coverage.xml
*.lcov
lcov.info
*.coverprofile
test-results/
playwright-report/
blob-report/
playwright/.cache/
allure-results/
allure-report/
cypress/videos/
storybook-static/
BenchmarkDotNet.Artifacts/
TestResult.xml
*.trx
```

## 2. PER-ECOSYSTEM (applied only in a folder holding the detection file)

| Ecosystem | Detection | Patterns |
|---|---|---|
| Node | `package.json` | `/dist/` (only with `scripts.build`), `/out-tsc/`, `.output/` (with `nuxt.config.*`), `bower_components/`, `.pnp.*`+`.yarn/cache/` (unless Yarn zero-install), `.rpt2_cache/`, `.webpack/`, `.rollup.cache/`, `cypress/screenshots/`, `*.tgz`; Next.js `/out/` with `next.config.*`; Electron `/dist/` `/release/` (never `build/`) |
| Python | `pyproject.toml` `setup.py` `setup.cfg` `requirements*.txt` `Pipfile` `pyvenv.cfg` | `venv/` `ENV/` `env.bak/` `venv.bak/` `/build/` `/dist/` `.eggs/` `*.egg-info/` `*.egg` `develop-eggs/` `wheels/` `share/python-wheels/` `.installed.cfg` `pip-log.txt` `pip-delete-this-directory.txt` `nosetests.xml` `*.cover` `*.py.cover` `cover/` `cython_debug/` `.pdm-build/` `.pdm-python` `.pixi/*` `!.pixi/config.toml` `__pypackages__/` `celerybeat-schedule*` `celerybeat.pid` `.scrapy` `.webassets-cache` `.pybuilder/` `.spyderproject` `.spyproject` `.ropeproject` `.abstra/` `__marimo__/` `docs/_build/` |
| PHP / Composer | `composer.json` | `/vendor/` `composer.phar` `.php_cs.cache` `.phpstan.cache` `.phpcs-cache` |
| Laravel | `artisan` + `composer.json` | `/public/build/` `/public/hot` `/public/storage` (the link, not the data) `/storage/pail/` `/storage/framework/{cache,sessions,views,testing}/` `/bootstrap/cache/*.php` |
| Symfony | `symfony.lock` or `bin/console` | `/var/cache/` `/var/log/` `/var/sessions/` `/app/cache/` `/app/logs/` `/app/spool/` `/app/bootstrap.php.cache` `/var/bootstrap.php.cache` `/web/bundles/` `/public/bundles/` `/.web-server-pid` |
| Go | `go.mod` `go.work` | `*.test` `*.exe~` `coverage.out` `profile.cov` (never `vendor/`, `go.sum`, `go.work`) |
| Wails | `wails.json` | `/build/bin/` `/frontend/dist/` `/frontend/node_modules/` |
| Rust | `Cargo.toml` | `target/` `**/*.rs.bk` `rustc-ice-*.txt` `**/mutants.out*/` `*.pdb`; Tauri: `src-tauri/target/` `WixTools/` |
| Java / Gradle / Maven / Kotlin | `pom.xml` `build.gradle*` `settings.gradle*` | `target/` (Maven) `build/` + `!**/src/**/build/` (Gradle only) `*.class` `gradle-app.setting` `.gradletasknamecache` `.mvn/timing.properties` `pom.xml.{tag,releaseBackup,versionsBackup,next}` `release.properties` `dependency-reduced-pom.xml` `*.ctxt` `.mtj.tmp/` (keep `gradle-wrapper.jar`) |
| Android | `AndroidManifest.xml` `app/build.gradle*` | `captures/` `output-metadata.json` `*.ap_` `*.dex` `local.properties` (per-machine `sdk.dir`) `*.iml` |
| Flutter / Dart | `pubspec.yaml` | `.dart_tool/` `.packages` `.pub/` `.pub-preload-cache/` `/build/` `android/build/` `android/app/build/` `android/.gradle/` `android/captures/` `**/GeneratedPluginRegistrant.*` `**/generated_plugin_registrant.*` `**/generated_plugins.cmake` `ios/Pods/` `ios/.symlinks/` `ios/Flutter/ephemeral/` `ios/Flutter/Generated.xcconfig` `ios/Flutter/flutter_export_environment.sh` `ios/Flutter/{flutter_assets/,.last_build_id,App.framework,Flutter.framework,Flutter.podspec,app.flx,app.zip}` `ios/ServiceDefinitions.json` `{macos,linux,windows}/flutter/ephemeral/` `.flutter-plugins*` `.fvm/flutter_sdk` `doc/api/` `.buildlog/` `app.*.symbols` `app.*.map.json` `coverage/` `**/xcuserdata/` `**/DerivedData/` (never `lib/`) |
| Swift / Xcode / ObjC | `*.xcodeproj` `Package.swift` `Podfile` | `xcuserdata/` `DerivedData/` `.build/` `.swiftpm/` `Carthage/Build/` `Carthage/Checkouts/` `*.hmap` `*.dSYM` `*.dSYM.zip` `*.xcuserstate` `*.xccheckout` `*.xcscmblueprint` `*.moved-aside` `*.mode1v3` `*.mode2v3` `*.pbxuser` `*.perspectivev3` (+ `!default.*`) `timeline.xctimeline` `playground.xcworkspace` `fastlane/{report.xml,Preview.html,screenshots/**/*.png,test_output}` |
| .NET / VS | `*.sln` `*.csproj` `*.fsproj` `*.vbproj` `*.vcxproj` | `[Bb]in/` `[Oo]bj/` `[Dd]ebug/` `[Dd]ebugPublic/` `[Rr]elease/` `[Rr]eleases/` `x64/` `x86/` `[Ww][Ii][Nn]32/` `[Aa][Rr][Mm]/` `[Aa][Rr][Mm]64/` `bld/` `[Ll]og/` `[Ll]ogs/` `artifacts/` `.artifacts/` `publish/` `PublishScripts/` `project.lock.json` `project.fragment.lock.json` `*.rsuser` `*.suo` `*.user` `*.userosscache` `*.sln.docstates` `*.userprefs` `mono_crash.*` `[Tt]est[Rr]esult*/` `[Bb]uild[Ll]og.*` `*.VisualState.xml` `nunit-*.xml` `*.received.*` `*.nupkg` `*.snupkg` `*.nuget.props` `*.nuget.targets` `*.pdb` `*.ilk` `*.idb` `*.iobj` `*.ipdb` `*.pch` `*.obj` `*.tlog` `*.binlog` `*.pidb` `*.svclog` `*.scc` `*.vspscc` `*.vssscc` `*.pgc` `*.pgd` `*.rsp` `!Directory.Build.rsp` `*.sbr` `*.tlb` `*.tli` `*.tlh` `*.opendb` `*.VC.db` `*.VC.VC.opendb` `*.aps` `*.ncb` `*.sdf` `*.opensdf` `*.cachefile` `ipch/` `Generated\ Files/` `_ReSharper*/` `*.[Rr]e[Ss]harper` `*.DotSettings.user` `_TeamCity*` `*.dotCover` `.axoCover/*` `coverage*.{json,xml,info}` `*.coverage` `*.coveragexml` `_NCrunch_*` `.NCrunch_*` `nCrunchTemp_*` `*.mm.*` `AutoTest.Net/` `*.psess` `*.vsp` `*.vspx` `*.sap` `$tf/` `FakesAssemblies/` `.ntvs_analysis.dat` `_UpgradeReport_Files/` `UpgradeLog*.{XML,htm}` `.ionide/` `.fake/` `.mfractor/` `.cr/personal` `**/.paket/paket.exe` `MigrationBackup/` `.aws-sam`; old NuGet only: `/packages/` `!/packages/build/` |
| C / C++ / CMake / Qt / Make | `CMakeLists.txt` `Makefile` `meson.build` `configure.ac` `*.pro` | `CMakeCache.txt` `CMakeFiles/` `cmake_install.cmake` `CTestTestfile.cmake` `CMakeScripts/` `_deps/` `install_manifest.txt` `compile_commands.json` `CMakeUserPresets.json` `CMakeLists.txt.user*` `Testing/Temporary/` `build-*/` `/build/` `/out/` `*.o` `*.obj` `*.slo` `*.lo` `*.lai` `*.la` `*.a` `*.gch` `*.pch` `*.ko` `*.elf` `*.ilk` `*.exp` `*.idb` `*.su` `*.dwo` `*.dSYM/` `*.so.*` `.tmp_versions/` `modules.order` `Module.symvers` `Mkfile.old`; Qt: `*.pro.user*` `*.qbs.user*` `/.qmake.cache` `/.qmake.stash` `*.moc` `moc_*.cpp` `moc_*.h` `qrc_*.cpp` `ui_*.h` `*.qmlc` `*.jsc` `*.qm` `*.prl` `*.autosave` `*creator.user*` `*_qmlcache.qrc` `*_plugin_import.cpp` `object_script.*.{Release,Debug}` `target_wrapper.*` |
| Unity | `ProjectSettings/ProjectVersion.txt` + `Assets/` | `/[Ll]ibrary/` `/[Tt]emp/` `/[Oo]bj/` `/[Bb]uild/` `/[Bb]uilds/` `/[Ll]ogs/` `/[Uu]ser[Ss]ettings/` `/[Mm]emoryCaptures/` `/[Rr]ecordings/` `/UIElementsSchema/` `/[Aa]ssets/[Ss]ceneDependencyCache*` `/[Aa]ssets/Plugins/Editor/JetBrains*` `/ServerData` `/[Aa]ssets/StreamingAssets/aa*` `/[Aa]ssets/AddressableAssetsData/link.xml*` `/[Aa]ssets/Addressables_Temp*` `/[Aa]ssets/AddressableAssetsData/*/*.bin*` `ExportedObj/` `.consulo/` `*.csproj` `*.unityproj` `*.sln` `*.slnx` `*.suo` `*.user` `*.userprefs` `*.pidb` `*.booproj` `*.svd` `*.pdb` `*.mdb` `*.opendb` `*.VC.db` `*.blend1` `*.blend1.meta` `sysinfo.txt` `mono_crash.*` `crashlytics-build.properties` `InitTestScene*.unity*` (never `*.meta`) |
| Unreal | `*.uproject` | `Binaries/` `Intermediate/` `Saved/` `DerivedDataCache/` `Plugins/**/Binaries/` `Plugins/**/Intermediate/` `*_BuiltData.uasset` `*.sln` `*.xcodeproj` `*.xcworkspace` `.vsconfig` |
| Godot | `project.godot` | `.godot/` `.import/` `.mono/` `*.translation` `data_*/` `mono_crash.*.json` `~*.dll` |
| Delphi | `*.dpr` `*.dproj` `*.dpk` `*.groupproj` | `__history/` `__recovery/` `*.~*` `*.dcu` `*.dcp` `*.bpl` `*.bpi` `*.drc` `*.rsm` `*.tds` `*.dsk` `*.dsv` `*.identcache` `*.projdata` `*.tvsconfig` `*.stat` `*.local` (skip if `.env.local`-style files exist) `Win32/` `Win64/` `OSX32/` `OSX64/` `Android/` `Android64/` `iOSDevice64/` `iOSSimulator/` `Linux64/` (confirm output folders in the `.dproj`) |
| Lazarus / FreePascal | `*.lpi` `*.lpr` `*.lpk` | `lib/*-*/` (not `lib/`) `backup/` `*.ppu` `*.compiled` `*.lrs` `*.lrt` `*.rsj` `*.lps` `*.or` `*.dbg` `*.o` `*.a` (never `*.rst`) |
| Arduino | `*.ino` `sketch.yaml` `arduino-cli.yaml` | `/build/` `*.elf` `*.eep` `*.lst` `*.o` `*.a` (not `*.hex`) |
| PlatformIO | `platformio.ini` | `.pio/` `.pioenvs/` `.piolibdeps/` `.vscode/.browse.c_cpp.db*` `.vscode/c_cpp_properties.json` `.vscode/launch.json` (generated) |
| ESP-IDF | `sdkconfig` / `idf_component.yml` + `CMakeLists.txt` | `/build/` `sdkconfig.old` `managed_components/` (keep `sdkconfig`) |
| Atmel Studio | `*.atsln` `*.cproj` | `[Dd]ebug/` `[Rr]elease/` `*.o` `*.d` `*.eep` `*.elf` `*.map` `*.srec` `*.atsuo` |
| Ruby / Rails | `Gemfile` | `/.bundle/` (or `.bundle/cache/` if `.bundle/config` holds credentials) `/vendor/bundle` `/log/` `/tmp/` `/pkg/` `/coverage/` `.byebug_history` `.yardoc/` `/_yardoc/` `/rdoc/` `/public/assets/` `/public/packs/` `*.rbc` |
| Elixir | `mix.exs` | `/_build/` `/deps/` `/cover/` `.elixir_ls/` `erl_crash.dump` |
| Terraform | `*.tf` | `.terraform.tfstate.lock.info` `crash.log` `crash.*.log` |

## 3. NEVER-IGNORE (a .gitignore drops them; a sync must carry them)

| Patterns | Why |
|---|---|
| `.env`, `.env.*`, `*.env`, `.envrc`, `.dev.vars` | local config and secrets the server copy needs |
| `auth.json`, `.npmrc`, `.pypirc`, `.netrc`, `.cargo/credentials.toml`, `.streamlit/secrets.toml`, `config/master.key`, `config/secrets/*/*.private.*`, `export_credentials.cfg` | registry / framework / engine credentials |
| `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.snk`, `*.publishsettings`, `storage/*.key`, `key.properties`, `*.jks`, `*.keystore` | signing and TLS keys - a lost Android keystore means no more app updates |
| `google-services.json`, `GoogleService-Info.plist`, `http-client.private.env.json` | build-needed client config / tokens |
| `*.sqlite`, `*.sqlite3`, `*.db`, `*.mdf`, `*.ldf`, `*.ndf`, `*.rdb`, `*.aof` | local data, not regenerable |
| `storage/app/`, `public/uploads/`, `web/uploads/`, real `public/storage` | user uploads |
| `instance/`, `local_settings.py`, `parameters.yml`, `parameters.ini` | local config with DB URLs and secrets |
| `*.tfstate*`, `*.tfvars*`, `override.tf`, `.terraformrc`, `terraform.rc` | state and variables |
| `*.meta` (Unity), `*.xcodeproj`, `*.xcworkspace` (outside Unity/Unreal) | real project files |
| `.vscode/{settings,tasks,launch,extensions}.json`, `*.code-snippets`, `*.code-workspace`, `.idea` shared parts | shared editor config |
| all lock files (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `composer.lock`, `Cargo.lock`, `pubspec.lock`, `go.sum`, `poetry.lock`, `uv.lock`, `Pipfile.lock`, `Gemfile.lock`, `Package.resolved`, `Podfile.lock`, `packages.lock.json`, `gradle.lockfile`, `.terraform.lock.hcl`) | both sides must install the same versions |
| `gradle-wrapper.jar`, `gradle-wrapper.properties`, `.mvn/wrapper/*` | the build needs them |
| `Homestead.*`, `docker-compose.override.yml`, `.dockerignore`, `go.work*`, `.python-version`, `.nvmrc`, `.tool-versions` | dev environment / toolchain choice |
| `.megaignore`, `.gitignore`, `.gitattributes`, `.claude/`, `CLAUDE.md`, `AGENTS.md`, `.cursor/rules` | sync/git config and agent instructions |
| archives, executables, libraries (`*.zip`, `*.7z`, `*.jar`, `*.msi`, `*.exe`, `*.dll`, `*.so`...), `*.apk`, `*.aab`, `*.ipa`, `*.hex`, Unreal `SourceArt` | may be vendored, deliverables or real art |

## 4. AMBIGUOUS (never global; where each went)

`build/` (Electron icons, Wails installers, Unreal config) -> per ecosystem only; `dist/` -> Node/Python/Electron; `out/` -> Next.js, C/C++;
`bin/` (Go/Symfony/Ruby scripts) -> .NET only; `obj/` -> .NET, Unity; `lib/` (Dart/Flutter source!) -> never (Lazarus `lib/*-*/` only);
`packages/` (monorepos, SwiftPM) -> old NuGet root only; `vendor/` (committed in Go) -> PHP root only, Ruby `/vendor/bundle`;
`target/` -> Rust, Maven; `Library/` -> Unity; `tmp/` -> root only; `temp/` -> never; `logs/` -> root only, `*.log` global;
`coverage/` -> root only; `env/` -> never; `tags`, `*.bak`, `*.sync-conflict-*`, `*.lock`, `*.d`, `*.mod`, `*.cmd`, `*.hex`, `*.map`,
`*.out`, `*.js`, `*.rst`, `*.cfg`, `*.spec`, `*.mo`, `*.pot`, `*.lnk`, `Testing/`, `Makefile` -> never; `local.properties` -> Android/
Flutter only (carry it if it holds secrets); `Pods/` -> global (regenerable by `pod install`).

## 5. Sources

Read: `https://raw.githubusercontent.com/github/gitignore/main/` - Node, Dart, Go, Laravel, Symfony, Composer, Python, Java, Gradle, Maven,
Kotlin, Android, Swift, Objective-C, Rust, C, C++, CMake, VisualStudio, Unity, UnrealEngine, Delphi, Flutter, Terraform, Dotnet, Godot, Ruby,
Nextjs, Angular, Qt; Global/{JetBrains, VisualStudioCode, Vim, Emacs, macOS, Windows, Linux, Lazarus, PlatformIO, Archives, Backup, Xcode};
community/{JavaScript/Expo, Tauri, embedded/esp-idf, embedded/AtmelStudio}. Own knowledge (no template): sync-client junk, `.scratch/`,
Arduino, Wails, Elixir, Rails paths, Laravel `storage/framework` + `bootstrap/cache`, Symfony `/public/bundles/`, Delphi platform folders,
Lazarus `lib/*-*/`, `.fvm/flutter_sdk`, `.swiftpm/`, several tool caches, and the NEVER-IGNORE rows for agent files.
