# ---------------------------------------------------------------- messages
# This script has only one language. A _ in a message is a space where a line may not break.

COLS=$(stty size 2>/dev/null </dev/tty | cut -d' ' -f2)
[ "${COLS:-0}" -ge 24 ] 2>/dev/null || COLS=40

words() { printf %s "$1"; }
draw() { printf '\033[%sm%s\033[0m\n' "$1" "$2"; }      # draw COLOR LINE

wide() { local n; printf -v n %d "'$1"; [ "$n" -ge 11904 ]; }      # is this a Chinese character? Each takes two columns

may_break() {  # may_break CHARACTER NEXT: at a space. In Chinese between any two characters, but not before a comma or after an opening bracket
  case $2 in '' | ' ') return 0 ;; [，。、：；！？）”》_]) return 1 ;; esac
  case $1 in [（“《_]) return 1 ;; esac
  wide "$1" || wide "$2"
}

say() {  # say COLOR TEXT
  local color=$1 text=$2 line='' used=0 part='' size=0 gap='' c
  while [ -n "$text" ]; do
    c=${text:0:1}
    text=${text:1}
    if [ "$c" = ' ' ]; then gap=' '; continue; fi
    part=$part$c
    size=$((size + 1))
    ! wide "$c" || size=$((size + 1))
    may_break "$c" "${text:0:1}" || continue
    # The part is complete. Does it still fit in this line?
    if [ -n "$line" ] && [ $((used + ${#gap} + size)) -gt "$COLS" ]; then
      draw "$color" "$line"
      line=''
      used=0
    fi
    [ -n "$line" ] || gap=''
    line=$line$gap${part//_/ }
    used=$((used + ${#gap} + size))
    part=''
    size=0
    gap=''
  done
  draw "$color" "$line"
}
info()  { say 0 "$1"; }
step()  { echo; say '1;36' "$1"; }
good()  { say '1;32' "$1"; }
warn()  { say '1;33' "$1"; }
die()   { echo; say '1;31' "$1"; exit 1; }
ask()   { printf '\033[1m> \033[0m'; read -r REPLY </dev/tty || die "No answer came."; }
pause() { info "$1"; ask; }
yes_typed() { case $REPLY in y | Y | yes | Yes) ;; *) return 1 ;; esac; }
no_typed() { case $REPLY in n | N | no | No) ;; *) return 1 ;; esac; }
show_line() { printf '%s\n' "$1"; }      # a line that this script did not write

choose() {  # choose CURRENT TITLE OPTION...: a numbered menu. Enter takes the current one. The number goes to CHOICE
  local current=$1 n=0 option
  step "$2"
  shift 2
  for option; do
    n=$((n + 1))
    if [ $n = "$current" ]; then say 1 "$n. $option"; else info "$n. $option"; fi
  done
  while :; do
    ask
    CHOICE=${REPLY:-$current}
    case $CHOICE in [1-9]) [ "$CHOICE" -gt $n ] || return 0 ;; esac
    warn "Type a number from 1 to $n."
  done
}

