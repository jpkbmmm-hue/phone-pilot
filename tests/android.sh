#!/bin/sh
# A pretend Android. Every command here has a link to this file, and does what the real one does with files in $FAKE.
say() { printf '%s\n' "$*" >>"$FAKE/calls"; }
unlock() {  # a lock without a code opens, but some phones only listen to one of the ways
  grep -q ' secure=false' "$FAKE/policy" && [ "$(cat "$FAKE/opens-with" 2>/dev/null || echo dismiss)" = "$1" ] || return 0
  for f in window activity policy; do sed 's/\(howing[A-Za-z]*\)=true/\1=false/' "$FAKE/$f" >"$FAKE/$f.new"; mv "$FAKE/$f.new" "$FAKE/$f"; done
}
screen() { sed "s/mWakefulness=.*/mWakefulness=$1/" "$FAKE/power" >"$FAKE/power.new"; mv "$FAKE/power.new" "$FAKE/power"; }
name=${0##*/}
case $name in
  sleep) case $1 in 90) exec /bin/sleep 3 ;; *) exec /bin/sleep 0.05 ;; esac ;;
  getprop) cat "$FAKE/prop/$1" 2>/dev/null || echo ;;
  dumpsys)
    case "$*" in
      'window displays') cat "$FAKE/window" ;;
      'window policy') cat "$FAKE/policy" ;;
      'activity exit-info com.termux') cat "$FAKE/exits" 2>/dev/null ;;
      'activity activities') cat "$FAKE/activity" ;;
      power) cat "$FAKE/power" ;;
      battery) printf '  AC powered: true\n  level: 81\n' ;;
      notification*) cat "$FAKE/notification" ;;
    esac ;;
  wm) case $1 in size) echo "Physical size: $(cat "$FAKE/size")" ;; dismiss-keyguard) say "wm $*"; unlock dismiss ;; esac ;;
  id) echo "${FAKE_USER:-2000}" ;;      # 0 through "su", whoever runs the tests on this computer
  pidof) [ ! -f "$FAKE/termux-is-closed" ] && echo 4242 ;;
  settings)
    file="$FAKE/setting/$2.$3"
    case $1 in
      get) cat "$file" 2>/dev/null || echo null ;;
      put) say "settings $*"; echo "$4" >"$file" ;;
      delete) say "settings $*"; rm -f "$file" ;;
    esac ;;
  input)
    say "input $*"
    [ ! -f "$FAKE/no-taps" ] || { echo 'java.lang.SecurityException: Injecting input events requires the caller to have the INJECT_EVENTS permission.' >&2; exit 255; }
    case "$1 $2" in
      swipe*) unlock swipe; [ ! -f "$FAKE/next.xml" ] || mv "$FAKE/next.xml" "$FAKE/ui.xml" ;;
      'keyevent 82') unlock menu ;;
      'keyevent 223') screen Asleep ;;
      'keyevent 224') screen Awake ;;
    esac ;;
  uiautomator)
    [ ! -f "$FAKE/moving" ] || { echo 'ERROR: could not get idle state.' >&2; exit 0; }
    cp "$FAKE/ui.xml" "$2"; echo "UI hierchary dumped to: $2" ;;
  screencap) if [ -n "${2:-}" ]; then cp "$FAKE/screen.png" "$2"; else cat "$FAKE/screen.png"; fi ;;
  am)
    say "am $*"
    case "$*" in *no.such.app* | *"$(cat "$FAKE/no-page" 2>/dev/null || echo no.such.app)"*) echo 'Error: Activity not started, unable to resolve Intent' >&2 ;; *) echo 'Starting: Intent' ;; esac
    case "$*" in *com.termux/.app.TermuxActivity*) [ ! -f "$FAKE/termux-is-closed" ] || env --default-signal "$FAKE_TESTS/termux.sh" opens ;; esac ;;
  svc) say "svc $*"; [ "svc $*" != "$(cat "$FAKE/internet-ends" 2>/dev/null)" ] || touch "$FAKE/no-internet"; [ "${2:-}" != enable ] || rm -f "$FAKE/no-internet" ;;
  pm)
    say "pm $*"
    case $1 in
      install) head -c "$4" >"$FAKE/installed.apk"; echo Success ;;
      list) cat "$FAKE/packages" ;;
    esac ;;
  content) cat "$FAKE/contacts" ;;
  device_config) say "device_config $*" ;;
  app_process) shift 2; exec python3 "$FAKE_TESTS/scrcpy.py" "$@" ;;
  cmd)
    case "$*" in
      *resolve-activity*LAUNCHER*) for app; do :; done; case $app in no.*) echo 'No activity found' ;; *) echo "$app/.Main" ;; esac ;;
      *resolve-activity*) echo 'com.android.chrome/.Main' ;;
      *get-role-holders*) echo 'com.android.chrome' ;;
      'deviceidle whitelist') cat "$FAKE/whitelist" ;;
      'deviceidle whitelist +'*) say "cmd $*"; echo "user,${3#+},10001" >>"$FAKE/whitelist" ;;
      'deviceidle whitelist -'*) say "cmd $*"; grep -v "${3#-}" "$FAKE/whitelist" >"$FAKE/whitelist.new"; mv "$FAKE/whitelist.new" "$FAKE/whitelist" ;;
      media_session*--get) echo '[V] will get volume'; echo '[V] volume is 5 in range [0..15]' ;;
      'appops get '*) cat "$FAKE/appop.$3" 2>/dev/null || echo 'No operations.' ;;
      'appops set '*) say "cmd $*"; echo "MIUIOP($4): $5; time=+1s ago" >"$FAKE/appop.$3" ;;
      'jobscheduler run -f com.termux.api '*) say "cmd $*"; [ -f "$FAKE/job.$5" ] || exit 1
        env --default-signal "$FAKE_TESTS/termux.sh" runs "$(cat "$FAKE/job.$5")" ;;      # an app does not get the signals of the guard
      *) say "cmd $*" ;;
    esac ;;
esac
