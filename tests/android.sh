#!/bin/sh
# A pretend Android. Every command here has a link to this file, and does what the real one does with files in $FAKE.
say() { printf '%s\n' "$*" >>"$FAKE/calls"; }
lock_shows() {  # lock_shows true|false
  for f in window activity policy; do sed "s/\(howing[A-Za-z]*\)=[a-z]*/\1=$1/" "$FAKE/$f" >"$FAKE/$f.new"; mv "$FAKE/$f.new" "$FAKE/$f"; done
  rm -f "$FAKE/asks-for-code" "$FAKE/entered"
}
goes_off() {  # goes_off REASON: the screen goes off, and Android remembers when and why
  n=$(sed -n 's/.*mLastSleepTime=\([0-9]*\).*/\1/p' "$FAKE/power")
  printf '  mWakefulness=Asleep\n  mLastSleepTime=%d (0 ms ago)\n  mLastSleepReason=%s\n' $((n + 1000)) "$1" >"$FAKE/power.new"
  mv "$FAKE/power.new" "$FAKE/power"
}
side_button() {  # side_button WHEN: the user presses it in this moment, if the test said so
  [ "$(cat "$FAKE/side-button" 2>/dev/null)" = "$1" ] || return 1
  rm "$FAKE/side-button"
  goes_off power_button
  lock_shows true
}
unlock() {  # a lock without a code opens, but some phones only listen to one of the ways. A lock with a code asks for it
  [ ! -f "$FAKE/covered-note" ] || return 0
  grep -q ' showing=true' "$FAKE/policy" && [ "$(cat "$FAKE/opens-with" 2>/dev/null || echo dismiss)" = "$1" ] || return 0
  if [ -f "$FAKE/trusted" ] || grep -q ' secure=false' "$FAKE/policy"; then lock_shows false; else touch "$FAKE/asks-for-code"; fi
}
try_code() {
  [ -f "$FAKE/asks-for-code" ] || return 0
  if [ "$(cat "$FAKE/entered" 2>/dev/null)" = "$(cat "$FAKE/lock-code")" ]; then lock_shows false; else echo x >>"$FAKE/wrong"; rm -f "$FAKE/entered"; fi
}
screen() { sed "s/mWakefulness=.*/mWakefulness=$1/" "$FAKE/power" >"$FAKE/power.new"; mv "$FAKE/power.new" "$FAKE/power"; }
name=${0##*/}
case $name in
  sleep) case $1 in 90) exec /bin/sleep 3 ;; *) exec /bin/sleep 0.05 ;; esac ;;
  getprop) cat "$FAKE/prop/$1" 2>/dev/null || echo ;;
  dumpsys)
    case "$*" in
      'window displays') if [ -f "$FAKE/covered-note" ]; then sed 's/mCurrentFocus=.*/mCurrentFocus=Window{1a2b3c u0 ScreenOnProximitySensorGuide}/' "$FAKE/window"; else cat "$FAKE/window"; fi ;;
      'window policy') cat "$FAKE/policy" ;;
      'activity exit-info com.termux') cat "$FAKE/exits" 2>/dev/null ;;
      'activity activities') cat "$FAKE/activity" ;;
      power) cat "$FAKE/power" ;;
      battery) printf '  AC powered: true\n  level: 81\n' ;;
      lock_settings) printf 'User State:\n  User 0\n    CredentialType: %s\n    SeparateChallenge: false\n  User 10\n    CredentialType: NONE\n' "$(cat "$FAKE/lock-kind" 2>/dev/null || echo NONE)" ;;
      notification*) cat "$FAKE/notification" ;;
    esac ;;
  wm) case $1 in size) echo "Physical size: $(cat "$FAKE/size")" ;; dismiss-keyguard) say "wm $*"; side_button dismiss || unlock dismiss ;; esac ;;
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
      'keyevent 82')
        if grep -q mWakefulness=Awake "$FAKE/power"; then unlock menu
        elif [ "$(cat "$FAKE/covered" 2>/dev/null)" != always ]; then screen Awake; [ ! -f "$FAKE/covered" ] || touch "$FAKE/covered-note"; fi ;;
      'keyevent 24') rm -f "$FAKE/covered-note" ;;
      'keyevent 223') screen Asleep; [ ! -f "$FAKE/lock-code" ] || lock_shows true ;;
      'keyevent 66') try_code ;;
      'keyevent 67') rm -f "$FAKE/entered" ;;
      text*)
        if [ -f "$FAKE/loses-text" ]; then rm "$FAKE/loses-text"; set -- text "${2#?}"; fi      # the first letter was too early
        [ ! -f "$FAKE/asks-for-code" ] || printf %s "$2" | sed 's/%s/ /g' >>"$FAKE/entered"
        side_button text || :
        [ ! -f "$FAKE/confirms-itself" ] || [ "$(cat "$FAKE/entered")" != "$(cat "$FAKE/lock-code")" ] || lock_shows false ;;
      'keyevent 224')      # Xiaomi turns the screen off again when something covers the phone
        if [ -f "$FAKE/covered" ] && ! grep -q mWakefulness=Awake "$FAKE/power"; then goes_off application; else side_button wake || screen Awake; fi ;;
    esac ;;
  locksettings)
    say "locksettings $1 $2"      # here nobody sees the code
    if [ -f "$FAKE/says-nothing" ]; then echo 'Error while executing command: verify'; exit 255
    elif [ -f "$FAKE/throttled" ]; then echo 'Request throttled'; exit 255
    elif [ ! -f "$FAKE/lock-code" ]; then echo 'Old password provided but user has no password'; exit 255
    elif [ "$3" = "$(cat "$FAKE/lock-code")" ]; then echo 'Lock credential verified successfully'
    else echo "Old password '$3' didn't match"; echo x >>"$FAKE/wrong"; exit 255; fi ;;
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
