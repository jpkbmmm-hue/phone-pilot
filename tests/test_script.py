"""Tests of the script itself: a pretend Termux, and a terminal that answers the questions like a person."""
import ast, codecs, contextlib, fcntl, json, os, re, select, shutil, signal, struct, subprocess, sys, tempfile, termios, time, unicodedata, unittest
from pathlib import Path
from unittest import mock

import fakes
sys.path.insert(0, str(fakes.SCRIPT.parent / "languages"))
import make

IN_TERMUX = ("pkg apt-get dpkg-deb df proot-distro adb pgrep pkill termux-wake-lock termux-wake-unlock termux-notification "
             "termux-job-scheduler curl tmux su").split()
IN_LINUX = "curl apt-get sleep".split()
LANGUAGES = ["en"] + sorted(p.stem for p in make.HERE.glob("*.txt"))      # those that have a script with nothing else in it. The Hebrew one has English too
VERSION = re.search("^VERSION=(.*)$", fakes.SCRIPT.read_text(encoding="utf-8"), re.M).group(1)


def visual(text):
    """The way the script writes Hebrew: backwards, with English words and numbers in their own order. Works in both directions."""
    if not re.search("[א-ת]", text):
        return text
    number = re.match(r"([1-9])\. ", text)
    text = text[3:] if number else text
    parts = re.findall(r"[A-Za-z0-9](?:[ ._:/@+%#=~-]*[A-Za-z0-9])*|.", text)
    return "".join(p if len(p) > 1 else p.translate(str.maketrans("()[]", ")(][")) for p in reversed(parts)) + (" ." + number.group(1) if number else "")


class Terminal:
    """One window of Termux. It is very wide, so that no line of text is cut in the middle."""

    def __init__(self, env, *command):
        self.text, self.seen, self.code = "", 0, None
        self.letters = codecs.getincrementaldecoder("utf-8")(errors="replace")      # a letter can come in two parts
        self.fd, other = os.openpty()
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 1000, 0, 0))
        self.program = subprocess.Popen(["setsid", "--ctty", "/bin/bash", *command], cwd=env["HOME"], env=env, stdin=other, stdout=other, stderr=other)
        os.close(other)

    def _read(self, wait):
        if select.select([self.fd], [], [], wait)[0]:
            try:
                self.text += self.letters.decode(os.read(self.fd, 65536))
            except OSError:         # the program ended
                self.code = self.program.wait()
        elif self.program.poll() is not None:       # it ended, and one that proot stopped for good still has the window (see nothing_left)
            self.code = self.program.returncode

    def expect(self, *words, seconds=60):
        """Wait until one of these shows. Hebrew is written backwards on this screen."""
        words = [visual(w) for w in words]
        end = time.time() + seconds
        while time.time() < end:
            places = [(self.text.find(w, self.seen), len(w)) for w in words]
            places = [p for p in places if p[0] >= 0]
            if places:
                self.seen = sum(min(places))
                return self
            if self.code is not None:
                break
            self._read(0.2)
        raise AssertionError("%r did not show. The screen:\n%s" % (words, self.readable()))

    def answer(self, text=""):
        self.expect("> ")
        os.write(self.fd, text.encode() + b"\n")
        return self

    def secret(self, text=""):
        """An answer that must not show. A person cannot type before the script has turned the echo off, but a test can."""
        self.expect("> ")
        for _ in range(250):
            if not termios.tcgetattr(self.fd)[3] & termios.ECHO:
                break
            time.sleep(0.02)
        os.write(self.fd, text.encode() + b"\n")
        return self

    def press(self, key):
        os.write(self.fd, key)

    def end(self, seconds=60):
        """Wait until the program ends, and return its exit code."""
        end = time.time() + seconds
        while self.code is None and time.time() < end:
            self._read(0.2)
        assert self.code is not None, "it did not end. The screen:\n" + self.readable()
        os.close(self.fd)
        return self.code

    def readable(self):
        lines = [re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", l).strip() for l in self.text[-60000:].splitlines()]
        return "\n".join(visual(l) for l in lines if l)

    def shows(self, words):
        return visual(words) in self.text


def state(pid):
    """What a program is doing, as one letter: "S" sleeps, "R" runs, "t" is stopped by the program that watches it."""
    try:
        return Path("/proc/%d/stat" % pid).read_text().rsplit(")", 1)[1].split()[0]
    except OSError:
        return ""


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.android = a = fakes.Phone(self.dir.name + "/phone")
        self.addCleanup(a.close)
        self.home, self.bin = a.termux / "home", a.termux / "usr/bin"
        for name in ("boxes", "boxbin", "packages.d"):
            (a.fake / name).mkdir()
        for name in IN_LINUX:
            (a.fake / "boxbin" / name).symlink_to(fakes.TESTS / "termux.sh")
        for name in IN_TERMUX:
            (self.bin / name).unlink(missing_ok=True)
            (self.bin / name).symlink_to(fakes.TESTS / "termux.sh")
        for name in ("getprop", "am", "pm"):
            (self.bin / name).symlink_to(fakes.TESTS / "android.sh")
        for name in ("bash", "sh", "tar"):
            (self.bin / name).symlink_to("/bin/" + name)
        (self.bin / "pillow").touch()
        (self.bin / "python3").write_text('#!/bin/sh\nexec %s -B %s/in_test.py "$@"\n' % (sys.executable, fakes.TESTS))
        (self.bin / "python3").chmod(0o755)
        self.ports()
        self.env = dict(a.env, PREFIX=str(a.termux / "usr"), TERMUX_VERSION="0.118.3", PATH="%s:/usr/bin:/bin" % self.bin)
        del self.env["PILOT_TERMUX"], self.env["PILOT_STATE"]
        self.addCleanup(self.nothing_left)
        self.windows = []

    def programs(self):
        """Everything that runs on this pretend phone: [(number, command)]."""
        found = []
        for p in Path("/proc").glob("[0-9]*"):
            with contextlib.suppress(OSError):
                if self.dir.name.encode() in (p / "environ").read_bytes() and int(p.name) != os.getpid():
                    found.append((int(p.name), (p / "cmdline").read_bytes().decode(errors="replace").replace("\0", " ")[:3000]))
        return found

    def nothing_left(self):
        """Every program that the script started must be gone by now. On a phone the tests run in proot, and that sometimes never lets
        a program go on when the one that started it was killed. Such a program does not count: "t" means that proot has stopped it."""
        failed = any(w.code is None for w in self.windows)
        left = []
        for _ in range(1 if failed else 30):
            left = self.programs()
            if not left:
                return
            time.sleep(0.2)
        looks = [{pid for pid, _ in left if state(pid) == "t" and not time.sleep(0.02)} for _ in range(5)]      # working ones are "t" for a moment
        for pid, _ in left:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
        left = [(pid, line) for pid, line in left if pid not in set.intersection(*looks)]
        if left and not failed:
            self.fail("still running: %s" % [(pid, line[:200]) for pid, line in left])

    def ports(self):
        self.android.write("ports", " ".join(str(p) for p in (self.android.wifi_port if self.android.wireless else 0, self.android.fixed) if p))

    def run_script(self, *args, script=None):
        self.windows.append(Terminal(self.env, str(script or fakes.SCRIPT), *args))
        return self.windows[-1]

    def installed(self, box="tapopus", settings=True, **answers):
        """As if everything was set up before."""
        s = self.android.state
        for name in ("termux-ready", "paired"):
            (s / name).touch()
        if settings:
            self.android.choose(**dict(dict(CONTROL="ask", BANKS="blocked", LINK="wifi", BOOT="no", LINUX="debian"), **answers))
        root = self.android.fake / "boxes" / box / "root"
        (root / ".local/bin").mkdir(parents=True)
        (root / ".local/bin/claude").symlink_to(fakes.TESTS / "termux.sh")
        (root / ".claude").mkdir()
        (root / ".claude/signed-in").write_text("yes\n")
        (root / ".claude.json").write_text("{}")
        self.android.attach()
        return root

    def answers(self):
        return dict(line.split("=", 1) for line in (self.android.state / "settings").read_text().split())

    def file(self, box, path):
        return (self.android.fake / "boxes" / box / path).read_text(encoding="utf-8")

    def wait_for(self, name, words):
        for _ in range(250):
            if words in self.android.read(name):
                return
            time.sleep(0.1)
        self.fail("%s has no %r: %s" % (name, words, self.android.read(name)))

    def kill(self, restart=False):
        """As when the phone closes Termux: everything that runs in it ends at once. What runs on the phone itself goes on, unless
        the phone starts again."""
        def session(pid):
            with contextlib.suppress(OSError):
                return os.getsid(pid)

        for _ in range(3):
            programs = self.programs()
            guards = {session(pid) for pid, line in programs if "tapopus-guard" in line}      # and what they run, such as "sleep"
            for pid, line in programs:
                if restart or session(pid) not in guards:
                    with contextlib.suppress(OSError):
                        os.kill(pid, signal.SIGKILL)
        if not restart:
            self.android.write("termux-is-closed", "")
        (self.android.fake / "tmux").unlink(missing_ok=True)
        for w in self.windows:
            if w.code is None:
                w.end()

    def service_is_gone(self):
        self.assertFalse((self.android.state / "service").exists())
        self.assertFalse((self.android.state / "pid").exists())


class First(Case):
    """The first run, from an empty Termux to a conversation."""

    def test_everything_by_default(self):
        a = self.android
        missing = []
        for package, name in (("android-tools", "adb"), ("proot-distro", "proot-distro"), ("python-pillow", "pillow"), ("tmux", "tmux")):
            if not shutil.which(name, path="/usr/bin:/bin"):      # what this computer has itself is never missing: GitHub's has tmux
                missing.append(package)
                (a.fake / "packages.d" / package).mkdir()
                (self.bin / name).rename(a.fake / "packages.d" / package / name)
        for name in ("scrcpy-server", "scrcpy-version"):
            (a.state / name).unlink()
        t = self.run_script()
        t.expect("כמה שליטה").answer()
        t.expect("נעול עם קוד").answer()
        t.expect("מתי הטלפון").answer()
        t.expect("אחרי שהטלפון נדלק").answer().expect("Termux:API")
        t.expect("על איזה לינוקס").answer()
        t.expect("שלב 1 מתוך 5").expect("Termux מוכן")
        t.expect("שלב 2 מתוך 5").expect("אפשרויות המפתחים").answer()
        t.expect("קוד התאמה").answer("12").expect("צריך בדיוק 6 ספרות")
        t.answer("000000").expect("החיבור לא הצליח")
        t.answer("12 34-56").expect("הטלפון מחובר")
        t.expect("שלב 3 מתוך 5").expect("Claude Code מותקן")
        t.expect("שלב 4 מתוך 5").answer().expect("החשבון מחובר")
        t.expect("שלב 5 מתוך 5").expect("REMOTE CONTROL READY C.UTF-8")
        self.assertIn("phone _open_url https://claude.ai/login?x=1\n", a.read("phone-calls"))        # the pretend phone, not the one that runs the tests
        self.assertEqual(self.answers(), dict(CONTROL="ask", BANKS="blocked", APPS="", UNLOCK="no", LINK="wifi", BOOT="no", LINUX="debian", MOVE_FROM=""))
        calls = a.calls()
        for words in ("pkg update -y", "full-upgrade",
                      "install %s x11-repo" % " ".join(missing).replace("python-pillow", "python python-pillow"),
                      "proot-distro install --name tapopus debian:trixie-slim", "install -y --no-install-recommends ca-certificates",
                      "claude auth login --claudeai", "-d https://claude.ai/login?x=1 -p com.android.chrome", "termux-wake-lock",
                      "cmd deviceidle whitelist +com.termux", "settings put global settings_enable_monitor_phantom_procs false",
                      "claude remote-control --name Galaxy Test --spawn same-dir --capacity 1000 --permission-mode default"):
            self.assertIn(words, calls)
        self.assertEqual((a.state / "scrcpy-version").read_text(), "5.2\n")
        self.assertIn("adb pair 127.0.0.1:%d 123456" % a.wifi_port, calls)
        text = self.file("tapopus", "root/phone/CLAUDE.md")
        self.assertIn("the user gets an approval request", text)
        self.assertIn("Always ask first", text)
        self.assertNotIn("full control", text)
        self.assertNotIn("Root", text)
        self.assertNotIn("--again", text)
        self.assertNotIn("automatic check", text)
        self.assertIn("## The user decides\n", text)
        self.assertIn("Bash(phone start *)", self.file("tapopus", "root/.claude/settings.json"))
        self.assertTrue(os.access(self.bin / "tapopus", os.X_OK))
        self.assertFalse((self.home / ".termux/boot/tapopus").exists())
        # The phone command works from inside the Linux
        inside = Terminal(self.env, str(self.bin / "proot-distro"), "login", "tapopus", "--", "phone", "status")
        inside.expect("the user approves every task").end()
        t.press(b"\x03")
        t.expect("CLAUDE STOPPED").expect("החיבור כבוי")
        self.assertEqual(t.end(), 0)
        self.assertEqual(a.setting("global.adb_wifi_enabled"), "0")
        self.assertIn("termux-wake-unlock", a.calls())
        self.service_is_gone()

    def test_not_a_suitable_phone(self):
        self.android.prop("ro.build.version.sdk", "29")
        self.assertEqual(self.run_script().expect("צריך אנדרואיד 11").end(), 1)
        self.android.prop("ro.build.version.sdk", "35")
        self.android.write("free", "1000000")
        self.assertEqual(self.run_script().expect("אין מספיק מקום").end(), 1)
        self.env["TERMUX_VERSION"] = "googleplay.2026.02"
        self.assertEqual(self.run_script().expect("Google Play").end(), 1)

    def test_missing_security_update(self):
        self.installed()
        self.android.prop("ro.build.version.security_patch", "2026-04-05")
        t = self.run_script()
        self.assertEqual(t.expect("חסר עדכון האבטחה").answer("n").expect("נעצר").end(), 1)
        t = self.run_script()
        t.expect("חסר עדכון האבטחה").answer("y").expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()

    def test_no_internet(self):
        self.installed()
        os.rename(self.android.fake / "boxes/tapopus", self.android.fake / "gone")
        self.android.write("no-internet", "")
        t = self.run_script()
        self.assertEqual(t.expect("ההורדה של").expect("החיבור לטלפון עדיין דולק").end(), 1)
        self.service_is_gone()


class Linux(unittest.TestCase):
    def test_termux_programs_do_not_count(self):
        """Termux's own programs are in the PATH of every Linux too. What Claude needs is still installed there."""
        text = re.search(r"^PREPARE='\n(.*?)'\n", fakes.SCRIPT.read_text(encoding="utf-8"), re.S | re.M).group(1)
        with tempfile.TemporaryDirectory() as d:
            linux, termux = Path(d, "linux"), Path(d, "termux")
            for folder, names in ((linux, ["bash"]), (termux, ["bash", "curl", "python3", "pkg"])):
                folder.mkdir()
                for name in names:
                    (folder / name).symlink_to("/bin/true")
            (linux / "apt-get").write_text('#!/bin/sh\necho "$*" >>%s/calls\n' % d)
            (linux / "apt-get").chmod(0o755)
            theirs = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
            self.assertEqual(text.count(theirs), 1)
            subprocess.run(["/bin/sh", "-c", text.replace(theirs, str(linux))], env={"PATH": "%s:%s" % (linux, termux)},
                           stdout=subprocess.DEVNULL, timeout=20)
            self.assertIn("install -y --no-install-recommends ca-certificates curl python3\n", Path(d, "calls").read_text())


class Choices(Case):
    def test_full_control_always_connected_and_another_linux(self):
        """Someone who used the first version of this script, and now chooses everything."""
        a = self.android
        old = self.installed(settings=False)
        (old / "phone").mkdir()
        (old / "phone/notes.txt").write_text("my notes")
        a.write("packages", a.read("packages") + "package:com.termux.boot\npackage:com.termux.api\n")
        t = self.run_script()
        t.expect("כמה שליטה").answer("7").expect("מספר בין 1").answer("2")
        t.expect("חשוב לדעת").answer("y")
        t.expect("בנק, תשלומים").answer("1")
        t.expect("נעול עם קוד").answer("3")
        t.expect("מתי הטלפון").answer("2").expect("מחשב זר")
        t.expect("אחרי שהטלפון נדלק").answer("2")
        t.expect("על איזה לינוקס").answer("2").expect("התשובות נשמרו")
        t.expect("עובר לחיבור קבוע").expect("גם בסלולר")
        t.expect("מעביר לכאן את החשבון").expect("למחוק אותו").answer()
        t.expect("החשבון כבר מחובר").expect("REMOTE CONTROL READY")
        self.assertFalse(t.shows("Termux:Boot עוד לא") or t.shows("Termux:API"))     # both are there
        self.assertEqual(self.answers(), dict(CONTROL="full", BANKS="blocked", APPS="", UNLOCK="always", LINK="always", BOOT="yes", LINUX="ubuntu", MOVE_FROM=""))
        calls = a.calls()
        self.assertIn("proot-distro install --name tapopus-ubuntu ubuntu:24.04", calls)
        self.assertIn("--permission-mode auto", calls)
        self.assertNotIn("full-upgrade", calls)             # Termux was ready, so nothing there changes
        self.assertEqual(self.file("tapopus-ubuntu", "root/phone/notes.txt"), "my notes")
        self.assertTrue(old.exists())
        text = self.file("tapopus-ubuntu", "root/phone/CLAUDE.md")
        self.assertIn("The user chose full control", text)
        self.assertIn("What still needs a clear yes", text)
        self.assertIn("## The user decides\n", text)
        self.assertIn("automatic check", text)
        self.assertIn("\n@approvals.md\n", text)
        self.assertEqual(self.file("tapopus-ubuntu", "root/phone/approvals.md"), "Nothing yet.\n")
        self.assertEqual(json.loads(self.file("tapopus-ubuntu", "root/.claude/settings.json"))["permissions"]["ask"], [])
        boot = self.home / ".termux/boot/tapopus"
        self.assertIn("tapopus boot", boot.read_text())
        self.assertTrue(os.access(boot, os.X_OK))
        port = a.fixed
        self.assertTrue(20000 <= port < 30000)
        t.press(b"\x03")
        t.expect("החיבור הקבוע לטלפון נשאר פתוח").end()
        self.assertEqual(a.fixed, port)
        self.service_is_gone()
        # The phone is on mobile data now, and it starts again without a question
        a.wireless = False
        a.devices.clear()
        a.write("no-wifi", "")
        self.ports()
        t = self.run_script(script=self.bin / "tapopus")
        t.expect("כבר מחובר").expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        # "stop" can close the port too
        t = self.run_script("stop")
        self.assertEqual(t.expect("לסגור גם את החיבור הקבוע").answer("y").expect("והחיבור כבוי").end(), 0)
        self.assertEqual((a.setting("global.adb_enabled"), a.setting("global.adb_wifi_enabled")), ("0", "0"))

    def test_a_port_that_someone_else_opened(self):
        a = self.android
        self.installed(LINK="always")
        a.write("setting/global.adb_enabled", "1")
        port = fakes.free_port()
        a.tcpip(port)
        self.ports()
        t = self.run_script()
        t.expect("כבר מחובר").expect("REMOTE CONTROL READY").press(b"\x03")
        t.expect("פורט קבוע של ADB (%d)" % port).end()
        self.assertFalse(t.shows("עובר לחיבור קבוע"))
        t = self.run_script("stop")                         # it asks nothing, and says that the port stays
        self.assertEqual(t.expect("הסקריפט הזה לא פתח אותו").end(), 0)
        self.assertEqual(a.fixed, port)
        self.assertEqual(a.setting("global.adb_enabled"), "1")

    def test_changed_my_mind_about_full_control(self):
        self.installed(settings=False)
        t = self.run_script()
        t.expect("כמה שליטה").answer("2").expect("חשוב לדעת").answer("n").expect("נשארים עם אישור").expect("נעול עם קוד").answer()
        t.expect("מתי הטלפון").answer().expect("אחרי שהטלפון נדלק").answer("2").expect("עוד לא מותקנת")
        t.expect("על איזה לינוקס").answer("7").expect("almalinux:10").answer("; rm -rf /").expect("לא נראה כמו").answer("almalinux:10")
        t.expect("למחוק אותו").answer("y").expect("REMOTE CONTROL READY")
        self.assertEqual(self.answers()["CONTROL"], "ask")
        self.assertIn("proot-distro install --name tapopus-almalinux-10 almalinux:10", self.android.calls())
        self.assertEqual([p.name for p in (self.android.fake / "boxes").iterdir()], ["tapopus-almalinux-10"])
        t.press(b"\x03")
        t.end()

    def test_a_phone_without_adb_approval(self):
        self.installed(settings=False)
        self.android.prop("ro.adb.secure", "0")
        t = self.run_script()
        t.expect("כמה שליטה").answer().expect("נעול עם קוד").answer().expect("מתי הטלפון").answer("2").expect("מסוכן להשאיר בו פורט פתוח")
        t.expect("אחרי שהטלפון נדלק").answer().expect("על איזה לינוקס").answer().expect("REMOTE CONTROL READY")
        self.assertEqual(self.answers()["LINK"], "wifi")
        self.assertIsNone(self.android.fixed)
        t.press(b"\x03")
        t.end()


class Root(Case):
    def setUp(self):
        super().setUp()
        self.android.write("packages", "package:com.topjohnwu.magisk\npackage:com.termux\n")

    def test_root(self):
        a = self.android
        self.installed(settings=False)
        a.wireless = False
        a.devices.clear()
        a.write("no-root", "")
        t = self.run_script()
        t.expect("בטלפון הזה יש רוט").answer().expect("כמה שליטה").answer("2").answer("y").expect("בנק, תשלומים").answer("2")
        t.expect("נעול עם קוד").answer().expect("אחרי שהטלפון נדלק").answer().expect("על איזה לינוקס").answer()
        t.expect("אין הרשאת רוט").expect("Superuser")
        (a.fake / "no-root").unlink()
        t.answer().expect("יש הרשאת רוט").expect("REMOTE CONTROL READY")
        self.assertFalse(t.shows("מתי הטלפון"))
        self.assertEqual(self.answers(), dict(CONTROL="full", BANKS="open", APPS="", UNLOCK="no", LINK="root", BOOT="no", LINUX="debian", MOVE_FROM=""))
        self.assertIn('`phone root "command"`', self.file("tapopus", "root/phone/CLAUDE.md"))
        inside = Terminal(self.env, str(self.bin / "proot-distro"), "login", "tapopus", "--", "phone", "root", "echo I am $(id -u)")
        inside.expect("I am 0").end()
        calls = a.calls()
        self.assertIn("settings put global settings_enable_monitor_phantom_procs false", calls)
        self.assertNotIn("adb pair", calls)
        t.press(b"\x03")
        t.expect("החיבור כבוי").end()
        self.service_is_gone()
        self.assertEqual(a.setting("global.adb_wifi_enabled"), "1")         # not ours, so nobody touched it

    def test_root_is_refused(self):
        self.installed(settings=False)
        self.android.write("no-root", "")
        t = self.run_script()
        t.expect("בטלפון הזה יש רוט").answer()
        for words in ("כמה שליטה", "נעול עם קוד", "אחרי שהטלפון נדלק", "על איזה לינוקס"):
            t.expect(words).answer()
        t.expect("אין הרשאת רוט").answer("n").expect("הטלפון כבר מחובר").expect("REMOTE CONTROL READY")
        self.assertEqual(self.answers()["LINK"], "wifi")
        t.press(b"\x03")
        t.end()


class Unlock(Case):
    """The user lets Claude open a lock that has a code."""

    def setUp(self):
        super().setUp()
        self.android.lock("2580")
        self.root = self.installed()

    def code(self):
        """The code that phone.py has, as Claude would use it."""
        return subprocess.run([sys.executable, "-c", "import phone; print(phone._code())"], cwd=self.android.state, env=dict(self.env, PILOT_STATE=str(self.android.state)),
                              capture_output=True, text=True).stdout.strip()

    def test_the_command(self):
        self.assertEqual(self.run_script("unlock").expect("עוד לא הותקן כלום").end(), 1)
        self.android.state.joinpath("phone.py").write_text("print('unknown command')\n")       # after an update that was not started yet
        self.assertEqual(self.run_script("unlock").expect("קודם מפעילים את הגרסה החדשה").end(), 1)
        self.assertNotIn("UNLOCK", self.answers())
        t = self.run_script()
        t.expect("REMOTE CONTROL READY")
        self.assertFalse(t.shows("הקוד של הנעילה"))                  # nobody asked for that
        s = self.run_script("unlock")
        s.expect("נעול עם קוד").answer("2").expect("הקוד של הנעילה").secret("1234").expect("זה לא הקוד של הנעילה")
        s.secret("2580").expect("הקוד נכון").expect("פעם אחת ביד").expect("אחרי שהוא מבקש אישור").end()
        self.assertNotRegex(s.text, "2580|1234")                    # what is typed does not show
        self.assertEqual((self.answers()["UNLOCK"], self.code()), ("ask", "2580"))
        # Claude is running all the time, and can use it right away
        inside = Terminal(self.env, str(self.bin / "proot-distro"), "login", "tapopus", "--", "phone", "start", "--unlock", "x")
        inside.expect("Started").end()
        self.assertFalse(self.android.locked())
        s = self.run_script("unlock")
        s.expect("נעול עם קוד").answer("3").expect("Enter לבד משאיר").secret().expect("פותח את הנעילה בלי לבקש אישור").end()
        self.assertEqual((self.answers()["UNLOCK"], self.code()), ("always", "2580"))
        self.run_script("unlock").expect("נעול עם קוד").answer("1").expect("לא פותח נעילה עם קוד").end()
        self.assertEqual((self.answers()["UNLOCK"], self.code()), ("no", ""))
        t.press(b"\x03")
        t.end()

    def test_while_claude_does_not_run(self):
        self.android.choose(CONTROL="ask", BANKS="blocked", LINK="wifi", BOOT="no", LINUX="debian", UNLOCK="always")
        t = self.run_script()                                       # it was chosen, but the code is not known yet, or not right any more
        t.expect("הקוד של הנעילה").secret("2580").expect("הקוד נכון").expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        self.assertEqual(self.code(), "2580")
        self.android.write("setting/global.adb_wifi_enabled", "1")
        self.android.attach()
        t = self.run_script()
        t.expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        self.assertFalse(t.shows("הקוד של הנעילה"))
        s = self.run_script("unlock")                               # the phone is not connected now
        s.expect("נעול עם קוד").answer().expect("הקוד של הנעילה").secret("3333").expect("בפעם הראשונה").end()
        self.assertEqual(self.code(), "3333")
        self.service_is_gone()

    def test_no_code_after_all(self):
        s = self.run_script()
        s.expect("REMOTE CONTROL READY").press(b"\x03")
        s.end()
        self.android.write("setting/global.adb_wifi_enabled", "1")
        self.android.attach()
        s = self.run_script("unlock").expect("נעול עם קוד").answer("3")
        for _ in range(3):
            s.secret("1111").expect("זה לא הקוד")
        s.expect("לא נשמר קוד").expect("לא פותח נעילה עם קוד").end()
        self.assertEqual((self.answers()["UNLOCK"], self.code()), ("no", ""))
        self.assertEqual(self.android.read("wrong"), "x\n" * 3)
        self.android.write("throttled", "")
        self.run_script("unlock").expect("נעול עם קוד").answer("2").secret("2580").expect("יותר מדי קודים שגויים").end()
        self.assertEqual(self.code(), "")
        for name in ("throttled", "lock-code", "lock-kind"):
            (self.android.fake / name).unlink()
        self.run_script("unlock").expect("נעול עם קוד").answer("2").expect("אין עכשיו קוד").end()

    def test_new_answers(self):
        """Answering all the questions again keeps what the user allowed in the chat, and asks for a code that is missing."""
        self.android.choose(CONTROL="ask", BANKS="blocked", APPS="com.paypal.android.p2pmobile", LINK="wifi", BOOT="no", LINUX="debian")
        (self.root / "phone").mkdir()
        (self.root / "phone/approvals.md").write_text("- 2026-12-28: write to Dana without asking\n")
        t = self.run_script()
        t.expect("REMOTE CONTROL READY")
        s = self.run_script("settings")
        s.expect("כמה שליטה").answer().expect("נעול עם קוד").answer("2")
        for words in ("מתי הטלפון", "אחרי שהטלפון נדלק", "על איזה לינוקס"):
            s.expect(words).answer()
        s.expect("הקוד של הנעילה").secret("2580").expect("הקוד נכון").expect("להפעיל אותו מחדש").answer().end()
        self.assertEqual(self.answers()["APPS"], "com.paypal.android.p2pmobile")
        self.assertEqual((self.answers()["UNLOCK"], self.code()), ("ask", "2580"))
        self.assertEqual(self.file("tapopus", "root/phone/approvals.md"), "- 2026-12-28: write to Dana without asking\n")
        t.press(b"\x03")
        t.end()


class Running(Case):
    def test_second_window(self):
        self.installed()
        first = self.run_script().expect("REMOTE CONTROL READY")
        self.assertEqual(self.run_script().expect("כבר פועל בחלון אחר").end(), 0)
        chat = self.run_script("chat").expect("להמשך מקישים").answer().expect("CHAT READY")
        self.assertIn("claude --permission-mode default", self.android.calls())
        chat.press(b"\n")
        chat.end()
        # New answers, and a restart from here
        t = self.run_script("settings")
        t.expect("כמה שליטה").answer("2").answer("y").expect("בנק, תשלומים").answer()
        for words in ("נעול עם קוד", "מתי הטלפון", "אחרי שהטלפון נדלק", "על איזה לינוקס"):
            t.expect(words).answer()
        t.expect("להפעיל אותו מחדש").answer("y").expect("עוצר את Claude").expect("REMOTE CONTROL READY")
        self.assertEqual(first.expect("CLAUDE STOPPED").end(), 0)
        self.assertIn("--permission-mode auto", self.android.calls())
        # And "stop" from another window
        self.assertEqual(self.run_script("stop").expect("והחיבור כבוי").end(), 0)
        self.assertEqual(t.expect("CLAUDE STOPPED").end(), 0)
        self.service_is_gone()

    def test_the_window_closes(self):
        self.installed(LINK="always")
        t = self.run_script().expect("REMOTE CONTROL READY")
        os.close(t.fd)                                      # everything that ran in it must end, and nothing_left checks that
        t.code = t.program.wait(25)
        self.android.write("calls", "")
        t = self.run_script()                               # and it can start again
        t.expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()

    def test_only_the_window_is_gone(self):
        """Claude itself still runs, so a second one must not start next to it, and "stop" must find it."""
        self.installed(LINK="always")
        t = Terminal(self.env, "-c", 'bash "$0"; echo BACK IN THE SHELL; read -r _', str(fakes.SCRIPT)).expect("REMOTE CONTROL READY")
        self.windows.append(t)
        os.kill(int((self.android.state / "pid").read_text().split()[0]), signal.SIGKILL)
        t.expect("BACK IN THE SHELL")
        self.assertEqual(self.run_script("again").end(), 0)
        self.assertEqual(self.run_script().expect("החלון שהפעיל אותו נסגר").end(), 1)
        self.assertNotIn("new-session", self.android.calls())
        self.assertEqual(self.run_script("stop").expect("עוצר את Claude").expect("לסגור גם").answer().expect("Claude נעצר").end(), 0)
        self.assertFalse((self.android.state / "running").exists())
        self.assertFalse((self.android.state / "service").exists())
        t.press(b"\n")
        t.end()

    def test_two_look_at_the_same_time(self):
        """Another window that looks whether Claude runs has its name in the command too, and must not be taken for Claude."""
        self.installed()
        words = re.search(r"^claude_runs\(\) { pgrep -f '(.+?)'", fakes.SCRIPT.read_text(encoding="utf-8"), re.M).group(1)
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(100)", "pgrep", "-f", "%s/boxes/.*%s" % (self.android.fake, words)], env=self.env)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        t = self.run_script().expect("REMOTE CONTROL READY")
        t.press(b"\x03")
        t.end()

    def test_the_linux_is_cut_off(self):
        """Android ends programs one by one when memory is short, and then only this script is left."""
        self.installed()
        t = self.run_script().expect("REMOTE CONTROL READY")
        for pid, line in self.programs():
            if "bridge-pointer" in line or "remote-control" in line:
                with contextlib.suppress(OSError):
                    os.kill(pid, signal.SIGKILL)
        t.expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        self.assertIn("Claude's Linux was cut off, with code 137", (self.android.state / "log.txt").read_text())

    def test_claude_ends(self):
        self.installed()
        t = self.run_script().expect("REMOTE CONTROL READY C.UTF-8 computer 1")
        self.assertIn("hostname Galaxy-Test\n", self.android.calls())
        self.wait_for("boxes/tapopus/hosts", "127.0.0.1 Galaxy-Test\n")
        self.wait_for("boxes/tapopus/root/.claude/projects/-root-phone/bridge-pointer.json.kept", "1")
        self.android.write("no-internet", "")               # Claude gives up when there is no internet
        t.expect("אין אינטרנט")
        (self.android.fake / "no-internet").unlink()
        t.expect("REMOTE CONTROL READY C.UTF-8 computer 1")     # and starts again by itself, as the same computer
        t.press(b"\x03")
        t.end()
        self.android.write("claude-fails", "")
        self.android.write("setting/global.adb_wifi_enabled", "1")          # the script turned it off, and the user turns it on
        (self.android.state / "name").unlink()
        self.android.write("setting/global.device_name", "null")            # an old Android without a name
        t = self.run_script().expect("ובוחרים בשיחה \"Test Phone\"").expect("Error: something").expect("כמה פעמים ברצף")
        self.assertEqual(t.text.count("Error: something"), 4)
        t.end()
        self.assertIn("hostname Test-Phone\n", self.android.calls())
        self.assertEqual(self.android.read("boxes/tapopus/hosts"), "127.0.0.1 Galaxy-Test\n127.0.0.1 Test-Phone\n")

    def test_many_conversations(self):
        """When more are open than the memory can carry, those that nobody uses are closed, the oldest first."""
        a, root = self.android, self.installed()
        a.write("conversations", "command idle 20000\ntimer idle 20000\nworking busy 20000\nfirst idle 9000\nthird idle 5000\nsecond idle 8000\nnew idle 3000\n")
        a.write("meminfo", "MemTotal:        2000000 kB\nMemFree: 1 kB\n")       # enough for five
        talks = root / ".claude/projects/-root-phone"
        talks.mkdir(parents=True)
        (talks / "timer.jsonl").write_text('{"content":[{"type":"tool_use","id":"toolu_1","name":"CronCreate","input":{}}]}\n')
        (talks / "first.jsonl").write_text('{"tools":[{"name":"CronCreate"}]}\n')     # only the name of the tool
        t = self.run_script().expect("REMOTE CONTROL READY")
        self.assertIn("--capacity 1000 ", a.calls())

        def still_open(*expected):
            for n in range(150):
                now = set()
                for s in map(json.loads, (p.read_text() for p in (root / ".claude/sessions").iterdir())):
                    with contextlib.suppress(OSError):
                        if Path("/proc/%d/stat" % s["pid"]).read_text().rsplit(")", 1)[1].split()[0] != "Z":
                            now.add(s["sessionId"])
                if now == set(expected) and n > 40:         # and it stays like this
                    return
                time.sleep(0.1)
            self.fail("open: %s" % now)

        still_open("command", "timer", "working", "third", "new")
        a.write("meminfo", "MemTotal:        400000 kB\n")
        still_open("command", "timer", "working", "new")
        t.press(b"\x03")
        t.end()

    def test_after_the_phone_restarts(self):
        a = self.android
        a.write("packages", a.read("packages") + "package:com.termux.api\n")
        self.installed(LINK="always", BOOT="yes")
        t = self.run_script()                               # puts the script and the boot file in their places
        t.expect("גם בסלולר").expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        a.prop("service.adb.tcp.port", "0")                 # the phone restarts, and the port is gone
        a.fixed, a.wireless = None, False
        a.devices.clear()
        self.ports()
        a.calls()
        boot = Terminal(self.env, str(self.home / ".termux/boot/tapopus"))
        self.assertEqual(boot.end(), 0)
        self.wait_for("tmux.out", "REMOTE CONTROL READY")
        calls = a.calls()
        self.assertIn("--name Galaxy Test", calls)          # the name is remembered, because the phone is not connected now
        self.assertIn("termux-notification --id tapopus", calls)
        self.assertIn("termux-wake-lock", calls)
        self.assertEqual(self.run_script().expect("כבר פועל ברקע").answer().expect("ATTACHED").end(), 0)
        self.assertEqual(Terminal(self.env, str(self.home / ".termux/boot/tapopus")).end(), 0)       # a second time does nothing
        self.assertNotIn("new-session", a.calls())
        a.write("setting/global.adb_wifi_enabled", "1")     # the user turns wireless debugging on
        a.wireless = True
        self.ports()
        self.assertEqual(self.run_script("stop").expect("והחיבור כבוי").end(), 0)
        self.wait_for("tmux.out", "CLAUDE STOPPED")
        self.service_is_gone()

    def test_wake_lock_of_another_program(self):
        self.installed()
        self.android.write("power", self.android.read("power") + "  PARTIAL_WAKE_LOCK termux:service-wakelock\n")
        t = self.run_script().expect("REMOTE CONTROL READY")
        t.press(b"\x03")
        t.end()
        self.assertNotIn("termux-wake", self.android.calls())
        # And one that asks for it when the phone starts
        self.android.sleep(1000)
        self.android.write("setting/global.adb_wifi_enabled", "1")
        (self.home / ".termux/boot").mkdir(parents=True)
        (self.home / ".termux/boot/bots").write_text("termux-wake-lock\nnode bot.js\n")
        t = self.run_script().expect("REMOTE CONTROL READY")
        t.press(b"\x03")
        t.end()
        calls = self.android.calls()
        self.assertIn("termux-wake-lock", calls)
        self.assertNotIn("termux-wake-unlock", calls)


class ComingBack(Case):
    """The phone closes Termux, and Claude with it."""

    def setUp(self):
        super().setUp()
        self.android.write("quick-keeper", "")
        self.installed(LINK="always")

    def guard(self):
        return any("tapopus-guard" in line for _, line in self.programs())

    def running(self):
        return (self.android.state / "running").exists()

    def start(self, *args):
        t = self.run_script(*args).expect("REMOTE CONTROL READY")
        for _ in range(100):
            if self.guard():
                return t
            time.sleep(0.1)
        self.fail("there is no guard")

    def stop(self):
        self.assertEqual(self.run_script("stop").expect("לסגור גם").answer().expect("Claude נעצר").end(), 0)
        self.assertFalse(self.running())
        self.service_is_gone()
        for _ in range(50):
            if not self.guard():
                return
            time.sleep(0.1)
        self.fail("the guard is still there")

    def test_quietly_through_termux_api(self):
        a = self.android
        a.write("packages", a.read("packages") + "package:com.termux.api\n")
        more = a.state / "on-return.sh"
        more.write_text('#!/bin/sh\necho "MORE STARTED $PREFIX ${TMUX-in no tmux}" >>"$FAKE/calls"\n')
        more.chmod(0o755)
        self.start()
        self.assertIn("--job-id 2702 --script %s/again.sh --period-ms 900000 --persisted true" % a.state, a.calls())
        self.assertTrue(self.running())
        a.exits((time.strftime("%Y-%m-%d 23:59:59.000"), "OneKeyClean", "com.termux", 125, "13 (OTHER KILLS BY SYSTEM)"))
        self.kill()
        self.wait_for("tmux.out", "REMOTE CONTROL READY C.UTF-8 computer 1")        # by itself, and as the same computer
        calls = a.calls()
        self.assertIn("cmd jobscheduler run -f com.termux.api 2702", calls)
        self.assertNotIn("am start -n com.termux", calls)                           # nothing opened on the screen
        self.assertIn("MORE STARTED %s in no tmux\n" % self.env["PREFIX"], calls)
        self.assertIn("הטלפון סגר את Termux בשעה 23:59. Claude הופעל שוב לבד", calls)
        self.assertRegex((a.state / "log.txt").read_text(), "(?s)SYSTEM tapopus {0} starts Claude\n.*SYSTEM tapopus {0} starts Claude in the background, "
                         "because the phone closed Termux\n.*SYSTEM the phone closed Termux at .*OneKeyClean\n".format(VERSION))
        for _ in range(100):
            if self.guard():
                break
            time.sleep(0.1)
        self.stop()
        self.assertIn("termux-job-scheduler --job-id 2702 --cancel", a.calls())
        self.assertFalse((a.fake / "job.2702").exists())
        self.kill()
        self.assertEqual(Terminal(self.env, str(a.state / "again.sh")).end(), 0)    # it was stopped, so it stays like that
        self.assertNotIn("new-session", a.calls())
        (a.fake / "termux-is-closed").unlink()

    def test_with_a_window(self):
        self.start()
        self.kill()
        self.wait_for("windows", visual("Claude נקטע, ועכשיו הוא מופעל שוב ברקע"))
        self.wait_for("tmux.out", "REMOTE CONTROL READY")
        self.assertIn("am start -n com.termux/.app.TermuxActivity", self.android.calls())
        self.assertNotIn("termux-job-scheduler", self.android.calls())
        self.assertEqual(Terminal(self.env, "-i", str(self.bin.parent / "etc/profile.d/tapopus.sh")).end(), 0)     # one more window does nothing
        self.assertNotIn("new-session", self.android.calls())
        self.stop()

    def test_a_window_that_closes_is_not_a_closed_termux(self):
        """First the window goes, and then everything else. Only when nothing else goes, the user closed it."""
        t = self.start()
        os.close(t.fd)
        t.code = -1
        time.sleep(0.5)
        self.kill()
        t.program.wait(10)
        self.assertTrue(self.running())
        self.wait_for("tmux.out", "REMOTE CONTROL READY")
        self.stop()
        t = self.start()
        os.close(t.fd)
        t.code = t.program.wait(25)
        self.assertFalse(self.running())

    def test_after_a_restart_of_the_phone(self):
        self.start()
        self.kill(restart=True)
        (self.android.state / "running").write_text("another-start-of-the-phone\n")
        self.android.calls()
        self.assertEqual(self.run_script("again").end(), 0)
        self.assertNotIn("new-session", self.android.calls())                       # the user did not want that
        self.android.choose(CONTROL="ask", BANKS="blocked", LINK="always", BOOT="yes", LINUX="debian")
        self.assertEqual(self.run_script("again").expect("מופעל שוב ברקע").end(), 0)
        self.wait_for("tmux.out", "REMOTE CONTROL READY")
        self.assertNotIn("because the phone closed Termux", (self.android.state / "log.txt").read_text())
        self.stop()

    def test_again_and_again(self):
        a = self.android
        a.write("packages", a.read("packages") + "package:com.termux.api\n")
        self.start()
        self.kill(restart=True)
        now = int(time.time())
        (a.state / "returns").write_text("".join("%d\n" % (now - 3000 + n) for n in range(6)))
        a.calls()
        self.assertEqual(self.run_script("again").expect("בתוך שעה").end(), 1)
        self.assertIn("termux-notification --id tapopus --title Claude נעצר", a.calls())
        self.assertFalse(self.running())
        self.assertEqual(self.run_script("again").end(), 0)

    def test_stop_before_it_came_back(self):
        self.start()
        self.kill()
        (self.bin.parent / "etc/profile.d/tapopus.sh").write_text("")           # so that it does not come back during this test
        self.stop()
        self.assertNotIn("new-session", self.android.calls())
        (self.android.fake / "termux-is-closed").unlink(missing_ok=True)


class Xiaomi(Case):
    def setUp(self):
        super().setUp()
        a = self.android
        self.installed(BOOT="yes")
        a.prop("ro.miui.ui.version.name", "V816")
        a.write("packages", a.read("packages") + "package:com.termux.api\npackage:com.termux.boot\n")
        self.autostart("ignore; rejectTime=+2d2h39m31s570ms ago", "com.termux", "com.termux.boot")
        self.autostart("allow", "com.termux.api")

    def autostart(self, mode, *apps):
        """The switches in Xiaomi's list of apps."""
        for app in apps:
            self.android.write("appop." + app, "MIUIOP(10008): %s\n" % mode)

    def test_autostart_and_the_cleaning_button(self):
        a = self.android
        boot = a.termux / "home/.termux/boot"
        boot.mkdir(parents=True)
        (boot / "start-sshd").write_text("sshd\n")
        t = self.run_script().expect("start-sshd").expect("מדליקים את Termux, Termux:Boot").answer().expect("מקישים שוב Enter")
        self.assertIn("am start -f 0x10008000 -a miui.intent.action.OP_AUTO_START", a.calls())
        self.autostart("allow", "com.termux", "com.termux.boot")                    # now the user turns it on
        t.answer().expect("כפתור הניקוי").answer().expect("REMOTE CONTROL READY")
        self.assertTrue(t.shows("נעילת יישומים"))
        self.assertFalse(t.shows("tapopus start-sshd"))                         # our own file is no news
        t.press(b"\x03")
        t.end()
        self.assertFalse(t.shows("לא נותן ל-Termux לעלות לבד"))
        a.write("setting/system.locked_apps", '[{"u":0,"pkgs":["com.termux"]}]')
        a.write("setting/global.adb_wifi_enabled", "1")
        t = self.run_script("check")
        t.end()
        self.assertFalse(t.shows("כפתור הניקוי") or t.shows("לעלות לבד"))
        a.write("setting/system.locked_apps", '[{"u":0,"pkgs":["com.termux.other"]}]')
        self.assertTrue(self.run_script("check").expect("כפתור הניקוי").end() == 0)
        self.assertEqual(self.run_script("uninstall").answer("y").expect("הוסר").end(), 0)
        self.assertNotIn("appops set", a.calls())                                   # all of this is up to the user

    def test_autostart_that_an_older_version_turned_on(self):
        """2.2 and 2.3 did it with a command, and that is gone after the phone was turned off and on."""
        a = self.android
        a.write("setting/system.locked_apps", '[{"u":0,"pkgs":["com.termux"]}]')
        older = a.state / "our-autostart"
        older.write_text("com.termux\ncom.termux.boot\n")
        self.autostart("allow", "com.termux", "com.termux.boot")
        t = self.run_script().expect("מדליקים את Termux, Termux:Boot").answer().expect("מקישים שוב Enter")
        self.assertIn("ignore", a.read("appop.com.termux"))                         # or nobody could see what the user did
        self.assertIn("ignore", a.read("appop.com.termux.boot"))
        self.autostart("allow", "com.termux", "com.termux.boot")
        t.answer().expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        self.assertFalse(t.shows("לא נותן ל-Termux לעלות לבד") or older.exists())
        a.write("setting/global.adb_wifi_enabled", "1")
        older.write_text("com.termux\n")                                            # and when it was not started since the update
        self.assertEqual(self.run_script("check").expect("לא נותן ל-Termux לעלות לבד").end(), 0)
        self.assertEqual(self.run_script("uninstall").answer("y").expect("הוסר").end(), 0)
        self.assertIn("ignore", a.read("appop.com.termux"))
        self.assertIn("allow", a.read("appop.com.termux.boot"))

    def test_autostart_that_stays_off(self):
        a = self.android
        t = self.run_script().expect("מדליקים את Termux, Termux:Boot").answer().expect("מקישים שוב Enter").answer()
        t.expect("לא נותן ל-Termux לעלות לבד").expect("כפתור הניקוי").answer().expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        self.assertIn("OP_AUTO_START", a.calls())
        a.write("setting/global.adb_wifi_enabled", "1")
        t = self.run_script().expect("לא נותן ל-Termux לעלות לבד").expect("כפתור הניקוי").expect("REMOTE CONTROL READY")       # from now on without a stop
        t.press(b"\x03")
        t.end()
        self.assertNotIn("OP_AUTO_START", a.calls())

    def test_a_phone_without_that_list(self):
        a = self.android
        (a.state / "told-autostart").write_text("Termux, Termux:Boot\n")
        self.autostart("allow", "com.termux")                                       # so there is something new to ask
        a.write("no-page", "OP_AUTO_START")
        t = self.run_script().expect("מדליקים את Termux:Boot").answer().expect("לא נותן ל-Termux לעלות לבד").expect("כפתור הניקוי")
        t.answer().expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()


def in_hebrew():
    """{English: Hebrew}, as tapopus.sh has them."""
    code, texts = fakes.SCRIPT.read_text(encoding="utf-8"), {}
    for a, b, english, _ in make.messages(code):
        if code.startswith("_words(", a):
            texts[english] = ast.parse(code[a:b], mode="eval").body.args[1].value
        else:
            texts[english] = make.strings(code, a)[1][2]
    return texts


class Languages(Case):
    """The whole way once more, in every other language."""

    def whole_way(self, language, script, yes="y", no="n"):
        a = self.android
        texts = {} if language == "en" else in_hebrew() if language == "he" else make.translations(language)[0]
        keys = list(texts) or [m[2] for m in make.messages(fakes.SCRIPT.read_text(encoding="utf-8"))]

        def say(start):
            """What the script shows here for the message that starts like this in English, as far as it has no value in it."""
            english = {k for k in keys if k.startswith(start)}
            self.assertEqual(len(english), 1, start)
            english = english.pop()
            return re.split(r"\$|%s", texts.get(english, english))[0].replace("_", " ").replace('\\"', '"').strip()

        a.lock("2580")
        t = self.run_script(script=script)
        t.expect(say("How much control should")).answer("2").expect(say("Know this before you agree")).answer(yes)
        t.expect(say("And bank, payment")).answer().expect(say("If the phone is locked with a code")).answer("2")
        t.expect(say("When should the phone be connected")).answer("2")
        t.expect(say("Start Claude automatically")).answer("2").expect(say("The app Termux:Boot is not installed")).expect(say("Recommended, but not needed"))
        t.expect(say("Which Linux should Claude")).answer("9").expect(say("Type a number from 1 to")).answer()
        t.expect(say("Step 1 of 5")).expect(say("Termux is ready")).expect(say("Step 2 of 5: your approval")).expect(say("First open the developer options")).answer()
        t.expect(say("1. Put Termux and the page")).answer("123456").expect(say("The phone is connected.")).expect(say("From now on the connection also stays"))
        t.expect(say("The code of the lock")).expect(say("Claude opens the lock with the code")).secret("1111").expect(say("This is not the code"))
        t.secret("2580").expect(say("The code is right")).expect(say("After the phone was turned off"))
        t.expect(say("Claude Code is installed")).answer().expect(say("The account is connected.")).expect(say("Step 5 of 5")).expect("REMOTE CONTROL READY")
        Terminal(self.env, str(self.bin / "proot-distro"), "login", "tapopus", "--", "phone", "done").end()
        self.assertIn("notification post -S bigtext -t Claude tapopus " + say("Done"), a.calls())
        t.press(b"\x03")
        t.expect(say("The lasting connection to the phone stays open")).end()
        # From now on it is the command that was installed
        a.write("newest.sh", script.read_text(encoding="utf-8"))
        name = texts.get("typing in every language", "typing in every language")
        for args, words, answer in ((["check"], say("OK: $name") + " " * (language != "zh") + name, None), (["help"], say("tapopus_settings - answer"), None),
                                    (["log"], "SYSTEM tapopus %s starts Claude" % VERSION, None), (["update"], say("This is the newest version"), None),
                                    (["uninstall"], say("Cancelled"), no),
                                    (["stop"], say("Claude stopped, and the connection is off"), yes), (["uninstall"], say("Removed."), yes)):
            if args == ["uninstall"]:
                a.write("setting/global.adb_wifi_enabled", "1")
            self.windows.append(Terminal(self.env, str(self.bin / "tapopus"), *args))
            if answer:
                self.windows[-1].answer(answer)
            self.windows[-1].expect(words).end()
        self.assertIn("/main/%s\n" % script.name, a.calls())        # an update stays in the same language
        for t in self.windows:
            if language != "he":
                self.assertNotRegex(t.text, "[א-ת]")
            for english, other in texts.items():
                english = re.split(r"\$|%s", english)[0].replace("_", " ")
                if english not in other.replace("_", " ") and len(english) > 8:
                    self.assertNotIn(english, t.text)

    def test_english(self):
        self.android.prop("persist.sys.locale", "en-US")
        self.whole_way("en", fakes.SCRIPT)

    # The scripts for one language do not look at the language of the phone
    def test_script_in_hebrew(self):
        self.android.prop("persist.sys.locale", "en-US")
        self.whole_way("he", fakes.SCRIPT.parent / "tapopus-he.sh", yes="כן", no="לא")

    # From here on the phone is in Hebrew
    def test_script_in_english(self):
        self.whole_way("en", fakes.SCRIPT.parent / "tapopus-en.sh")

    def test_script_in_chinese(self):
        self.whole_way("zh", fakes.SCRIPT.parent / "tapopus-zh.sh", yes="是", no="不")

    def test_script_in_russian(self):
        # н is on the y key of a Russian keyboard, but there it is short for "no"
        self.whole_way("ru", fakes.SCRIPT.parent / "tapopus-ru.sh", yes="да", no="н")


class Translations(unittest.TestCase):
    def test_every_message_has_both(self):
        """In English and then in Hebrew. A message for one language only shows in both."""
        code = re.sub(r"<<'PHONE_PY'\n.*?\nPHONE_PY\n", "", fakes.SCRIPT.read_text(encoding="utf-8"), flags=re.S)
        code = code[code.index("# ---------------------------------------------------------------- what is remembered\n"):]
        count = 0
        for call in make.CALL.finditer(code):
            texts = [text for _, _, text in make.strings(code, call.end())]
            if texts == ["tapopus $VERSION"] or "getprop ro.product.manufacturer" in texts[0]:
                continue
            self.assertEqual(len(texts) % 2, 0, texts)
            for english, hebrew in zip(texts[::2], texts[1::2]):
                count += 1
                self.assertNotRegex(english, "[א-ת]")
                self.assertRegex(hebrew, "[א-ת]")
                if english:         # and says the same things
                    self.assertEqual(make.values(english), make.values(hebrew), english)
        self.assertGreater(count, 180)

    def test_scripts_are_up_to_date(self):
        self.assertIn("ru", LANGUAGES)
        for language in LANGUAGES + ["he"]:
            name, code = make.make(language)
            path = fakes.SCRIPT.parent / name
            self.assertEqual(path.read_text(encoding="utf-8"), code, "run: python3 languages/make.py")
            subprocess.run(["bash", "-n", str(path)], check=True, timeout=60)
            python = re.search(r"<<'PHONE_PY'\n(.*?\n)PHONE_PY\n", code, re.S).group(1)
            self.assertEqual("_words" in python, language == "he")
            self.assertNotIn("persist.sys.locale" if language == "he" else "TONGUE", code)
            ast.parse(python)
            self.assertIn("\nVERSION=%s\nSOURCE=https://raw.githubusercontent.com/jpkbmmm-hue/tapopus/main/%s\n" % (VERSION, name), code)
        for path in fakes.SCRIPT.parent.glob("tapopus*.sh"):        # version 2.5 looks for its updates under the old name
            self.assertEqual(path.read_bytes(), path.with_name(path.name.replace("tapopus", "phone-pilot")).read_bytes(), "run: python3 languages/make.py")

    def test_what_is_wrong(self):
        """The program that makes the scripts finds a translation that is missing, not needed any more, or without its values."""
        text = (make.HERE / "ru.txt").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(make, "HERE", Path(d)):
            shutil.copy(fakes.SCRIPT.parent / "languages/messages.sh", d)
            for old, new, words in (("Termux is ready.\n", "Termux was ready.\n", "no translation: Termux is ready."),
                                    ("Termux is ready.\n", "Termux was ready.\n", "not needed any more: Termux was ready."),
                                    ("от 1 до $n", "от 1 до 7", "other names or values than in English: Введите число от 1 до 7."),
                                    ("Запустить: tapopus\n", "Запустить: phone\n", "other names or values than in English: Запустить: phone"),
                                    ("Claude ждёт подключения", "Claude_ждёт подключения", "a _ would show")):
                self.assertEqual(text.count(old), 1, old)
                Path(d, "ru.txt").write_text(text.replace(old, new), encoding="utf-8")
                with self.assertRaises(SystemExit) as wrong:
                    make.make("ru")
                self.assertIn(words, str(wrong.exception.code))

    def test_lines(self):
        """No line is wider than the window, and none starts with a comma. A Chinese character takes two columns."""
        for language in LANGUAGES:
            code = (fakes.SCRIPT.parent / ("tapopus-%s.sh" % language)).read_text(encoding="utf-8")
            part = code[code.index("# ---------------------------------------------------------------- messages\n"):
                        code.index("# ---------------------------------------------------------------- what is remembered\n")]
            texts = make.translations(language)[0].values() if language != "en" else [m[2] for m in make.messages(fakes.SCRIPT.read_text(encoding="utf-8"))]
            texts = [re.sub(r"\$\{[^}]*\}|\$\(.*?\)|\$\w+", "123", t.replace('\\"', '"').replace("\\n", " ")) for t in texts]
            for columns in (32, 44, 71):
                p = subprocess.run(["bash", "-c", part + "\nCOLS=$1; shift; for text; do info \"$text\"; done", "x", str(columns), *texts], env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"},
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, encoding="utf-8", timeout=100)
                lines = re.sub(r"\x1b\[\d+m", "", p.stdout).splitlines()
                self.assertGreater(len(lines), 200)
                self.assertEqual("".join(lines).replace(" ", ""), "".join(texts).replace("_", "").replace(" ", ""))
                for line in lines:
                    self.assertLessEqual(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line), columns, line)
                    self.assertNotRegex(line, "^[，。、：；！？）”》 ]|[（“《 ]$")

    def test_yes_and_no(self):
        for language, yes, no, neither in (("en", "y Y yes Yes", "n N no No", "x да"), ("ru", "y Yes да Да ДА д Д", "n No нет Нет НЕТ н Н", "x т"),
                                           ("zh", "y Yes 是 好 ｙ", "n No 否 不 ｎ", "x 5")):
            code = (fakes.SCRIPT.parent / ("tapopus-%s.sh" % language)).read_text(encoding="utf-8")
            test = "\n".join(re.findall(r"^(?:yes|no)_typed\(\) .*$", code, re.M)) + '\nfor REPLY; do yes_typed && echo yes || { no_typed && echo no; } || echo neither; done'
            words = [(w, answer) for answer, some in (("yes", yes), ("no", no), ("neither", neither)) for w in some.split() + [""] * (answer == "neither")]
            p = subprocess.run(["bash", "-c", test, "x", *(w for w, _ in words)], stdout=subprocess.PIPE, text=True, env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"}, timeout=20)
            self.assertEqual(p.stdout.split(), [answer for _, answer in words], language)

    def test_pages(self):
        """Every page tells how to install the script of its own language, and leads to all other scripts and pages."""
        folder = fakes.SCRIPT.parent
        pages = sorted(p.name for p in folder.glob("README*.md"))
        self.assertGreater(len(pages), 1)
        for page in pages:
            text = (folder / page).read_text(encoding="utf-8")
            line = re.search(r"^curl -fsSLO https://raw.githubusercontent.com/jpkbmmm-hue/tapopus/main/(\S+) && bash (\S+)$", text, re.M)
            self.assertEqual(line.group(1), line.group(2))
            self.assertEqual(line.group(1), "tapopus-%s.sh" % (page.split(".")[1] if page != "README.md" else "en"))
            self.assertEqual(set(re.findall(r"\]\((tapopus[\w.-]*)\)", text)), {"tapopus-%s.sh" % language for language in LANGUAGES + ["he"]}, page)
            self.assertIn("](https://github.com/jpkbmmm-hue/tapopus/releases/latest)", text)
            self.assertTrue((folder / line.group(1)).exists(), page)
            self.assertEqual(sorted(set(re.findall(r"\]\((README\S*\.md)\)", text)) | {page}), pages, page)

    def test_website(self):
        """Every page of the website tells how to install the script of its own language, leads to the others, and has all its files."""
        folder = fakes.SCRIPT.parent / "docs"
        p = subprocess.run([sys.executable, str(folder.parent / "languages/website.py"), "--check"], stdout=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        names = {language: "index.html" if language == "en" else language + ".html" for language in LANGUAGES + ["he"]}
        for language, page in names.items():
            text = (folder / page).read_text(encoding="utf-8")
            self.assertIn('<html lang="%s"' % language, text)
            self.assertEqual(set(re.findall(r"tapopus-(\w+)\.sh", text)), {language}, page)
            self.assertEqual(set(re.findall(r'<a href="[^"]*" lang="(\w+)"', text)), set(names), page)
            for file in re.findall(r'(?:src|href|poster)="(?!https?:|#|\./")([^"]+)"', text):
                self.assertTrue((folder / file).exists(), "%s: %s" % (page, file))


class Newer(Case):
    def from_an_old_name(self, name):
        a = self.android
        self.installed(box=name + "-ubuntu", BOOT="yes", LINUX="ubuntu")
        old = self.home / ("." + name)
        a.state.rename(old)
        a.state = old
        (self.bin / name).write_text("#!/bin/bash\necho the old one\n")
        (self.home / ".termux/boot").mkdir(parents=True)
        (self.home / ".termux/boot" / name).write_text(name + " boot\n")
        t = self.run_script().expect("הכול כבר מותקן").expect("REMOTE CONTROL READY")
        self.assertFalse((self.home / ".tapopus").exists())
        self.assertEqual([p.name for p in (a.fake / "boxes").iterdir()], [name + "-ubuntu"])
        inside = Terminal(self.env, str(self.bin / "proot-distro"), "login", name + "-ubuntu", "--", "phone", "status")
        inside.expect("the user approves every task").end()
        self.assertIn("tapopus boot", (self.home / ".termux/boot" / name).read_text())
        for command in (name, "tapopus"):
            self.assertEqual(self.run_script(script=self.bin / command).expect("כבר פועל בחלון אחר").end(), 0)
        t.press(b"\x03")
        t.end()
        a.write("setting/global.adb_wifi_enabled", "1")
        self.assertEqual(self.run_script("uninstall").answer("y").expect("הוסר").end(), 0)
        for path in (old, self.bin / name, self.bin / "tapopus", self.home / ".termux/boot" / name, self.bin.parent / "etc/profile.d" / (name + ".sh")):
            self.assertFalse(path.exists(), path)

    def test_from_claude_phone(self):
        """Until version 2.1 all of it was called claude-phone. Nothing that was made then gets lost."""
        self.from_an_old_name("claude-phone")

    def test_from_phone_pilot(self):
        """And until version 2.5 it was called phone-pilot."""
        self.from_an_old_name("phone-pilot")

    def test_updated_by_an_old_version(self):
        """The update of version 2.5 saves this script as the command phone-pilot. From there it takes its new name by itself, also when
        the phone starts it and nobody types anything. On this phone the folder is even older."""
        a, prefix = self.android, self.env["PREFIX"]
        self.installed(box="claude-phone", BOOT="yes")
        old = self.home / ".claude-phone"
        a.state.rename(old)
        a.state = old
        command, boot = self.bin / "phone-pilot", self.home / ".termux/boot/claude-phone"
        command.write_text("#!%s/bin/bash\n" % prefix + fakes.SCRIPT.read_text(encoding="utf-8").split("\n", 1)[1], encoding="utf-8")
        (self.bin / "claude-phone").write_text('#!%s/bin/sh\nexec %s/bin/phone-pilot "$@"\n' % (prefix, prefix))
        boot.parent.mkdir(parents=True)
        boot.write_text("#!%s/bin/sh\nexec %s/bin/phone-pilot boot\n" % (prefix, prefix))
        for path in (command, self.bin / "claude-phone", boot):
            path.chmod(0o755)
        self.assertEqual(Terminal(self.env, str(boot)).end(), 0)
        self.wait_for("tmux.out", "REMOTE CONTROL READY")
        self.assertIn("\nVERSION=%s\n" % VERSION, (self.bin / "tapopus").read_text(encoding="utf-8"))
        for name in ("phone-pilot", "claude-phone"):
            self.assertEqual((self.bin / name).read_text(), '#!%s/bin/sh\nexec %s/bin/tapopus "$@"\n' % (prefix, prefix))
        self.assertEqual(self.run_script("stop", script=command).expect("והחיבור כבוי").end(), 0)
        self.wait_for("tmux.out", "CLAUDE STOPPED")
        self.service_is_gone()

    def test_commands_of_others(self):
        """A command with one of the old names that is not ours stays as it is."""
        self.installed()
        other = self.bin / "phone-pilot"
        other.write_text("#!/usr/bin/env python3\nprint('another program')\n")
        t = self.run_script().expect("REMOTE CONTROL READY")
        t.press(b"\x03")
        t.end()
        self.android.write("setting/global.adb_wifi_enabled", "1")
        self.assertEqual(self.run_script("uninstall").answer("y").expect("הוסר").end(), 0)
        self.assertIn("another program", other.read_text())
        self.assertFalse((self.bin / "claude-phone").exists())

    def test_another_language(self):
        """The same installation goes on in the language of the script that ran last."""
        self.installed()
        for script, words, help in ((fakes.SCRIPT, "הכול כבר מותקן", "לעצור הכול"), (fakes.SCRIPT.parent / "tapopus-ru.sh", "Всё уже установлено.", "всё остановить")):
            self.android.write("setting/global.adb_wifi_enabled", "1")          # it is off after each stop
            t = self.run_script(script=script).expect(words).expect("REMOTE CONTROL READY")
            t.press(b"\x03")
            t.end()
            self.assertEqual(self.run_script("help", script=self.bin / "tapopus").expect(help).end(), 0)
        self.assertEqual([p.name for p in (self.android.fake / "boxes").iterdir()], ["tapopus"])

    def test_update(self):
        a, script = self.android, fakes.SCRIPT.read_text(encoding="utf-8")
        command = self.bin / "tapopus"
        shutil.copy(fakes.SCRIPT, command)

        def update(text, words, code):
            a.write("newest.sh", text)
            self.assertEqual(self.run_script("update", script=command).expect(words).end(), code)
            self.assertFalse((a.state / "update.sh").exists() and code == 0)

        update(script, "זו הגרסה החדשה ביותר: " + VERSION, 0)
        update(script.replace("VERSION=" + VERSION, "VERSION=2.1"), "זו הגרסה החדשה ביותר: " + VERSION, 0)
        update(script.replace("VERSION=" + VERSION, "VERSION=2.10")[:-200], "שום דבר לא השתנה", 1)      # only a part of it arrived
        update("<html>404</html>\n", "שום דבר לא השתנה", 1)
        (a.fake / "newest.sh").unlink()
        self.assertEqual(self.run_script("update", script=command).expect("שום דבר לא השתנה").end(), 1)
        self.assertIn("VERSION=%s\n" % VERSION, command.read_text())
        update(script.replace("VERSION=" + VERSION, "VERSION=2.10"), "גרסה 2.10 הותקנה", 0)
        self.assertIn("VERSION=2.10\n", command.read_text())
        self.assertTrue(os.access(command, os.X_OK))
        self.assertEqual(command.read_text().splitlines()[0], "#!%s/bin/bash" % self.env["PREFIX"])


class Rest(Case):
    def test_help_and_log(self):
        self.assertEqual(self.run_script("help").expect("tapopus settings").expect("tapopus uninstall").end(), 0)
        self.assertEqual(self.run_script("log").expect("עוד אין מה להראות").end(), 1)
        (self.android.state / "log.txt").write_text("2026-12-26 10:00:00 START לפתוח וואטסאפ\n2026-12-26 10:00:01 SHELL settings get screen_off_timeout\n")
        self.assertEqual(self.run_script("log").expect("2026-12-26 10:00:00 START").expect("SHELL settings get screen_off_timeout").end(), 0)

    def test_check(self):
        self.assertEqual(self.run_script("check").expect("עוד לא הותקן").end(), 1)
        self.installed()
        t = self.run_script()
        t.expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        self.android.write("setting/global.adb_wifi_enabled", "1")
        t = self.run_script("check").expect("Test Phone")
        self.assertEqual(t.expect("tapopus").end(), 0)
        for name in ("חיבור לטלפון", "לחיצות על המסך", "קריאת המסך", "צילום מסך", "הקלדה בעברית", "עבודה ברקע"):
            self.assertTrue(t.shows("תקין: " + name), name)
        self.assertFalse(t.shows("לא תקין: "))
        self.service_is_gone()

    def test_uninstall(self):
        a = self.android
        self.installed()
        t = self.run_script()
        t.expect("REMOTE CONTROL READY").press(b"\x03")
        t.end()
        self.assertEqual(a.setting("global.settings_enable_monitor_phantom_procs"), "false")
        self.assertIn("com.termux", a.read("whitelist"))
        (a.fake / "boxes/my-own").mkdir()
        a.write("setting/global.adb_wifi_enabled", "1")
        self.assertEqual(self.run_script("uninstall").answer("n").expect("בוטל").end(), 1)
        t = self.run_script("uninstall").answer("y").expect("הוסר")
        self.assertEqual(t.end(), 0)
        self.assertEqual([p.name for p in (a.fake / "boxes").iterdir()], ["my-own"])
        self.assertEqual(a.setting("global.settings_enable_monitor_phantom_procs"), "")
        self.assertNotIn("com.termux", a.read("whitelist"))
        self.assertEqual(a.setting("global.adb_wifi_enabled"), "0")
        for path in (a.state, self.bin / "phone", self.bin / "tapopus"):
            self.assertFalse(path.exists(), path)
        self.assertEqual(list((a.fake / "tmp").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
