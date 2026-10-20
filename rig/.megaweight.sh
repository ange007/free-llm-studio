#!/bin/bash
# What the cloud copy is actually made of, one level under each project.
#
# The question is where 19.7 GB sits and how much of it is rebuildable rubbish — dependency trees, build
# output, caches. `mega-du` answers per path, so this walks the top level of the heaviest projects and prints
# the subfolders in order, with a mark on the ones that are generated rather than written.
set -u

BIG="piaro vuexy piaro-online kontrl wp ohorona-online tj kontrl-toVite vicus components _vicus"
JUNK="node_modules vendor bower_components dist build .cache logs cache tmp temp"

for project in $BIG; do
  echo "=== /Domains/$project"
  for sub in $(mega-ls "/Domains/$project" 2>/dev/null); do
    size=$(mega-du "/Domains/$project/$sub" 2>/dev/null | head -1 | awk '{print $NF}')
    case "$size" in ''|*[!0-9]*) continue ;; esac
    [ "$size" -lt 5000000 ] && continue          # under 5 MB is noise for this question

    mark=""
    for junk in $JUNK; do
      [ "$sub" = "$junk" ] && mark="  <- rebuildable"
    done

    printf '  %7s MB  %s%s\n' "$((size / 1000000))" "$sub" "$mark"
  done
done
