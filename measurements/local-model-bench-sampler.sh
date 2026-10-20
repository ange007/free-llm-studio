#!/bin/bash
# runs on serv1: one line every 10 s - epoch, PSI full avg10, some avg10, GTT used MB, max temp C per hwmon, MemAvailable MB, swap free MB
while :; do
  full=$(awk '/^full/{split($2,a,"=");print a[2]}' /proc/pressure/memory)
  some=$(awk '/^some/{split($2,a,"=");print a[2]}' /proc/pressure/memory)
  gtt=$(( $(cat /sys/class/drm/card0/device/mem_info_gtt_used) / 1048576 ))
  temps=""
  for h in /sys/class/hwmon/hwmon*; do
    n=$(cat $h/name 2>/dev/null); t=$(cat $h/temp1_input 2>/dev/null)
    [ -n "$t" ] && temps="$temps $n=$((t/1000))"
  done
  ma=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
  sf=$(awk '/SwapFree/{print int($2/1024)}' /proc/meminfo)
  echo "$(date +%s) full=$full some=$some gtt=${gtt}MB avail=${ma}MB swapfree=${sf}MB$temps"
  sleep 10
done
