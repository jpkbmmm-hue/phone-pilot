#!/bin/bash
# A pretend Termux: package tools, containers and Claude Code itself. Every command here has a link to this file.
say() { printf '%s\n' "$*" >>"$FAKE/calls"; }
name=${0##*/}
boxes=$FAKE/boxes
if [ $name = termux.sh ]; then      # the pretend Android starts Termux again: with a window, or for one program
  rm -f "$FAKE/termux-is-closed"
  export HOME=$PILOT_TERMUX/home PREFIX=$PILOT_TERMUX/usr PATH=$PILOT_TERMUX/usr/bin:/usr/bin:/bin TERMUX_VERSION=0.118.3
  unset PILOT_STATE PILOT_TERMUX
  case $1 in
    opens) for f in "$PREFIX"/etc/profile.d/*.sh; do sh -i "$f"; done ;;
    runs) "$2" ;;
  esac >>"$FAKE/windows" 2>&1 </dev/null
  exit
fi
case $name in
  pkg | dpkg-deb | df | proot-distro | adb) ;;
  *) say "$name $*" ;;
esac
case $name in
  pkg) say "pkg $*" ;;
  df) printf 'Filesystem 1024-blocks Used Available Capacity Mounted\nx 1 1 %s 1%% /\n' "$(cat "$FAKE/free" 2>/dev/null || echo 99999999)" ;;
  apt-get)
    case "$*" in
      'download scrcpy') : >scrcpy_5.2-1_aarch64.deb ;;
      *' install '*) for p in "${@##* }"; do [ ! -d "$FAKE/packages.d/$p" ] || cp -P "$FAKE/packages.d/$p"/* "$PREFIX/bin/"; done ;;
    esac ;;
  dpkg-deb)
    case $1 in
      -x) mkdir -p "$3$PREFIX/share/scrcpy"; echo server >"$3$PREFIX/share/scrcpy/scrcpy-server" ;;
      -f) echo 5.2-1 ;;
    esac ;;
  adb)
    say "adb $*"
    case "$1 ${3:-}" in 'pair 123456') echo "Successfully paired to $2" ;; pair*) echo 'Failed: Wrong password' ;; esac ;;
  pgrep | pkill)      # only what runs on this pretend phone, not on the computer that runs the tests
    a=("$@"); exec "/usr/bin/$name" "${a[@]:0:$#-1}" "$FAKE/boxes/.*${a[-1]}" ;;
  termux-job-scheduler)
    while [ $# -gt 0 ]; do case $1 in --job-id) id=$2 ;; --script) script=$2 ;; --cancel) script='' ;; --network) network=$2 ;; esac; shift; done
    # Before version 0.54.1, Termux:API fails when it has to show a job without a network, which it also does before it cancels one
    [ "${network-}" != none ] || { echo "$script" >"$FAKE/job.$id"; touch "$FAKE/job.$id.stays"; exit 1; }
    if [ -n "${script-}" ]; then echo "$script" >"$FAKE/job.$id"; elif [ ! -f "$FAKE/job.$id.stays" ]; then rm -f "$FAKE/job.$id"; fi ;;
  termux-wake-lock) echo 'PARTIAL_WAKE_LOCK termux:service-wakelock' >>"$FAKE/power" ;;
  termux-wake-unlock) sed -i /service-wakelock/d "$FAKE/power" ;;
  tmux)
    case "$*" in
      *has-session*) [ -f "$FAKE/tmux" ] ;;
      *new-session*) touch "$FAKE/tmux"; TMUX=/tmp/tmux-1/x,1,0 TMUX_PANE=%0 setsid -f sh -c "${@: -1}; rm -f '$FAKE/tmux'" >>"$FAKE/tmux.out" 2>&1 </dev/null; /bin/sleep 0.3 ;;
      *attach*) echo ATTACHED ;;
    esac ;;
  su)
    [ ! -f "$FAKE/no-root" ] || { echo 'Permission denied'; exit 1; }
    FAKE_USER=0 PATH=$FAKE/bin:/usr/bin:/bin exec sh -c "${2//\/data\/local\/tmp/$FAKE/tmp}" ;;
  proot-distro)
    case $1 in login) ;; *) say "proot-distro $*" ;; esac
    case $1 in
      list) ls "$boxes" 2>/dev/null ;;
      install)
        [ ! -f "$FAKE/no-internet" ] || exit 1
        mkdir -p "$boxes/$3/root" "$boxes/$3/usr/local/bin"; echo "$4" >"$boxes/$3/image"
        cp -P "$FAKE/boxbin"/* "$boxes/$3/usr/local/bin/" ;;        # so that a real apt-get is never reached
      remove) [ "$2" = --image ] || rm -rf "${boxes:?}/$2" ;;
      login)
        box=$boxes/$2; dir=/root; shift 2
        [ -d "$box" ] || { echo "container '$box' is not installed" >&2; exit 1; }
        unset LANG
        # Every path in the box is moved here, also in -e. One that is missed would run what this computer really has there.
        while [ "$1" != -- ]; do case $1 in --hostname) say "hostname $2" ;; -w) dir=$2 ;; -e) export "${2//\/usr\/local/$box/usr/local}" ;; esac; shift 2; done
        shift
        args=()
        for a; do a=${a//\/root/$box/root}; a=${a//\/etc\/hosts/$box/hosts}
          [ ! -f "$FAKE/meminfo" ] || a=${a//\/proc\/meminfo/$FAKE/meminfo}
          args+=("${a//\/usr\/local/$box/usr/local}"); done
        cd "${dir/\/root/$box/root}" || exit 1
        HOME=$box/root PATH=$box/usr/local/bin:$FAKE/boxbin:/usr/bin:/bin:$PREFIX/bin exec "${args[@]}" ;;
    esac ;;
  # ---- inside the Linux
  curl)
    case "$*" in
      */phone-pilot*.sh*) [ -f "$FAKE/newest.sh" ] && while [ $# -gt 0 ]; do [ "$1" != -o ] || cp "$FAKE/newest.sh" "$2"; shift; done ;;
      *install.sh*) [ ! -f "$FAKE/no-internet" ] && echo 'mkdir -p "$HOME/.local/bin" && ln -sf "$FAKE_TESTS/termux.sh" "$HOME/.local/bin/claude"' ;;
      *) [ ! -f "$FAKE/no-internet" ] ;;
    esac ;;
  sleep) exec /bin/sleep 0.1 ;;
  claude)
    case "$1 ${2:-}" in
      'auth status') [ -f "$HOME/.claude/signed-in" ] ;;
      'auth login') "$BROWSER" 'https://claude.ai/login?x=1'; echo yes >"$HOME/.claude/signed-in" ;;
      'auth logout') rm -f "$HOME/.claude/signed-in" ;;
      'remote-control '*)
        [ ! -f "$FAKE/claude-fails" ] || { echo 'Error: something'; exit 1; }
        trap 'echo CLAUDE STOPPED; kill $(jobs -p) 2>/dev/null; exit 0' INT TERM
        mkdir -p "$HOME/.claude/sessions"
        while read -r title status quiet; do    # the conversations that are open in it, and what it writes about them
          if [ "$title" = command ]; then timeout 100 /bin/sleep 100 & else /bin/sleep 100 & fi
          printf '{"pid":%s,"sessionId":"%s","procStart":"%s","status":"%s","statusUpdatedAt":%s000}' $! "$title" \
            "$(cut -d' ' -f22 /proc/$!/stat)" "$status" $(($(date +%s) - quiet)) >"$HOME/.claude/sessions/$!.json"
        done < <(cat "$FAKE/conversations" 2>/dev/null)
        computer=$HOME/.claude/projects/-root-phone/bridge-pointer.json
        mkdir -p "${computer%/*}"
        [ -f "$computer" ] || { echo new >>"$FAKE/computers"; wc -l <"$FAKE/computers" >"$computer"; }
        echo REMOTE CONTROL READY "$LANG" computer $(cat "$computer")
        while [ ! -f "$FAKE/no-internet" ]; do /bin/sleep 0.2; done
        rm "$computer"                          # it gives up, and forgets which computer it was in the app
        exit 1 ;;
      *) echo CHAT READY; read -r _ ;;
    esac ;;
esac
