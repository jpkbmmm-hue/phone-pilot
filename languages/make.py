#!/usr/bin/env python3
"""Makes the scripts that have only one language, such as tapopus-ru.sh, from tapopus.sh.

    python3 languages/make.py            writes them
    python3 languages/make.py --check    only says whether they are up to date

tapopus.sh has every message in English and in Hebrew, so tapopus-he.sh is the same script, but it never looks at the
language of the phone. A file such as ru.txt has the same messages in another language: a line of English, exactly as it is in
tapopus.sh, and below it the translation. To add a language, copy ru.txt to the name of the new one, translate it, and run
this. It says which messages are missing, and which are not needed any more.
"""
import ast, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "tapopus.sh"
CALL = re.compile(r"""(?<![\w-])(?:info|step|good|warn|die|pause|(words)|choose \S+)(?: |\\\n)+(?=["'])""")
SPACE = re.compile(r"(?: |\\\n)+")
OTHER = "\u0590-\u05ff"      # Hebrew letters
OLD = "phone-pilot"      # the name until version 2.5, which gets its updates from files with this name. So every script is there twice


def strings(text, at):
    """The quoted texts one after the other from here on, as the shell reads them: [(where it starts, where it ends, the text)]."""
    found = []
    while text[at] in "'\"":
        quote, n, depth = text[at], at + 1, 0
        while text[n] != quote or depth:
            if text[n] == "\\" and quote == '"':
                n += 1
            elif text.startswith("$(", n):
                depth += 1
                n += 1
            elif text[n] in "()" and depth:
                depth += 1 if text[n] == "(" else -1
            n += 1
        found.append((at, n + 1, text[at + 1:n]))
        at = n + 1
        space = SPACE.match(text, at)
        if not space:
            break
        at = space.end()
    return found


def values(text):
    """What has to be the same in a translation: commands, names, and what the shell puts into the message, such as $n."""
    return sorted(re.sub(r"\W", "", v) for v in re.findall(
        r"\$\w+|\$\{[^}]*\}|\$\([^)]*\)|%[sd]|\\n|(?:tapopus|proot-distro)\w*|f-droid\.org|Termux:\w+|Trust_this_folder", text))


def messages(code):
    """Every message of the script: [(where it starts, where it ends, English, is it printed as it is?)]. The place is that of both languages."""
    start, end = code.index("<<'PHONE_PY'\n") + len("<<'PHONE_PY'\n"), code.index("\nPHONE_PY\n") + 1
    found = []
    for call in CALL.finditer(code):
        if start < call.start() < end:
            continue
        texts = strings(code, call.end())
        for english, hebrew in zip(texts[::2], texts[1::2]):
            if re.search("[%s]" % OTHER, hebrew[2]):
                found.append((english[0], hebrew[1], english[2], bool(call.group(1))))
    lines = [start]      # and now those in the Python part, which are written as _words("English", "Hebrew")
    for line in code[start:end].splitlines(True):
        lines.append(lines[-1] + len(line))

    def place(line, column):      # ast counts the bytes of a line, and not its letters
        begin = lines[line - 1]
        return begin + len(code[begin:lines[line]].encode()[:column].decode())

    for node in ast.walk(ast.parse(code[start:end])):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_words":
            a, b = place(node.args[0].lineno, node.args[0].col_offset), place(node.args[0].end_lineno, node.args[0].end_col_offset)
            found.append((place(node.lineno, node.col_offset), place(node.end_lineno, node.end_col_offset), code[a + 1:b - 1], True))
    return sorted(found)


def translations(language):
    """{English: translation} from the file of this language, and what the file says about the language itself."""
    texts, about = {}, {}
    lines = [l for l in (HERE / (language + ".txt")).read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    while lines and re.match(r"(name|yes|no) = ", lines[0]):
        name, value = lines.pop(0).split(" = ", 1)
        about[name] = value
    for english, other in zip(lines[::2], lines[1::2]):
        if english in texts:
            sys.exit("%s.txt has this twice: %s" % (language, english))
        texts[english] = other
    if len(lines) % 2:
        sys.exit("%s.txt: the last message has no translation" % language)
    return texts, about


def replace(code, old, new):
    if code.count(old) != 1:
        sys.exit("tapopus.sh has changed, and this is not in it once: " + old)
    return code.replace(old, new)


def own_name(code, language, about):
    """What every script says about itself, and where it gets its updates."""
    name = "tapopus-%s.sh" % language
    code = replace(code, "#   bash tapopus.sh          the first run", "#   bash %-20s the first run" % name)
    code = replace(code, "\nset -u\nVERSION=", "\n# The messages are in %s. This file is made by languages/make.py from tapopus.sh, so changes belong there.\n\nset -u\nVERSION=" % about)
    return name, replace(code, "/main/tapopus.sh\n", "/main/%s\n" % name)


def make_hebrew():
    """tapopus.sh, which here shows the Hebrew messages on every phone."""
    code = SOURCE.read_text(encoding="utf-8")
    code = replace(code, """, and the language of the phone decides which one shows.
# PILOT_LANGUAGE=en or he decides it by hand. A _ is a space where a line may not break.
# The scripts for one language, such as tapopus-ru.sh, are made from this file by languages/make.py. They have
# languages/messages.sh in the place of this part.
""", """. This script always shows the Hebrew one.
# A _ is a space where a line may not break.
""")
    code = replace(code, """TONGUE=$(getprop persist.sys.locale 2>/dev/null)
case ${PILOT_LANGUAGE:-${TONGUE:-$(getprop ro.product.locale 2>/dev/null)}} in he* | iw*) TONGUE=he ;; *) TONGUE=en ;; esac
""", "TONGUE=he\n")
    code = replace(code, """    \"\"\"What the phone itself shows to the user, in the phone's language.\"\"\"
    return hebrew if re.match("he|iw", _prop("persist.sys.locale") or _prop("ro.product.locale")) else english
""", """    \"\"\"What the phone itself shows to the user.\"\"\"
    return hebrew
""")
    return own_name(code, "he", "Hebrew")


def make(language):
    """The whole script in this language."""
    if language == "he":
        return make_hebrew()
    code = re.sub(r"^ *\[ \$TONGUE != he \] \|\|.*\n", "", SOURCE.read_text(encoding="utf-8"), flags=re.M)      # these lines are only about Hebrew
    texts, about = translations(language) if language != "en" else (None, {"name": "English"})
    section = (HERE / "messages.sh").read_text(encoding="utf-8")
    wrong, used = [], set()

    def translate(english, as_it_is=False):
        if texts is None:
            return english
        used.add(english)
        other = texts.get(english)
        if other is None:
            wrong.append("no translation: " + english)
            return english
        if values(other) != values(english):
            wrong.append("other names or values than in English: " + other)
        if as_it_is and "_" in other:
            wrong.append("this one is not for the terminal, so a _ would show: " + other)
        return other

    # From the end to the start, so that the places before it stay right
    begin, end = code.index("# ---------------------------------------------------------------- messages\n"), code.index("# ---------------------------------------------------------------- what is remembered\n")
    for a, b, english, as_it_is in reversed(messages(code)):
        if not begin <= a < end:
            code = code[:a] + '"%s"' % translate(english, as_it_is) + code[b:]
    for a, b, english in reversed([s for call in CALL.finditer(section) for s in strings(section, call.end())]):
        if not re.fullmatch(r"\$\S+( \$\S+)*", english):
            section = section[:a] + '"%s"' % translate(english) + section[b:]
    for kind in ("yes", "no"):
        if kind in about:
            words = "y | Y | yes | Yes" if kind == "yes" else "n | N | no | No"
            section = replace(section, "in %s)" % words, "in %s)" % " | ".join(words.split(" | ") + about[kind].split()))
    code = code[:begin] + section + code[end:]

    name, code = own_name(code, language, about["name"])
    code = re.sub(r"\ndef _words\(.*?\n\n\n", "\n", code, flags=re.S)
    if texts is not None:
        wrong += ["not needed any more: " + t for t in texts if t not in used]
    for n, line in enumerate(code.splitlines(), 1):
        if re.search("[%s]|TONGUE|_words" % OTHER, line):
            wrong.append("line %d is still for two languages: %s" % (n, line.strip()))
    if wrong:
        sys.exit("%s:\n  %s" % (language, "\n  ".join(wrong)))
    return name, code


if __name__ == "__main__":
    old = []
    scripts = [(SOURCE.name, SOURCE.read_text(encoding="utf-8"))] + [make(l) for l in ["en", "he"] + sorted(p.stem for p in HERE.glob("*.txt"))]
    for name, code in scripts + [(name.replace("tapopus", OLD), code) for name, code in scripts]:
        path = HERE.parent / name
        if path.exists() and path.read_text(encoding="utf-8") == code:
            continue
        old.append(name)
        if "--check" not in sys.argv:
            path.write_text(code, encoding="utf-8")
            print("wrote " + name)
    if "--check" in sys.argv and old:
        sys.exit("not up to date: %s. Run: python3 languages/make.py" % ", ".join(old))
