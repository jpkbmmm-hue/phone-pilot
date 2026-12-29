"""Tests of the "phone" command, on a pretend phone. Run them all with: python3 tests/run.py"""
import contextlib, importlib.util, io, json, os, re, stat, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

import fakes
from fakes import node

ASK = dict(CONTROL="ask", BANKS="blocked", LINK="wifi", BOOT="no", LINUX="debian")
FULL = dict(ASK, CONTROL="full")


class Case(unittest.TestCase):
    answers = ASK
    connected = True

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.android = fakes.Phone(self.dir.name + "/phone")
        self.addCleanup(self.android.close)
        self.android.choose(**self.answers)
        if self.connected:
            self.android.attach()
        env = mock.patch.dict(os.environ, self.android.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.work = Path(self.dir.name) / "work"
        self.work.mkdir()
        before = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(os.chdir, before)
        spec = importlib.util.spec_from_file_location("phone", fakes.phone_py(self.android.state))
        self.phone = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.phone)
        # Never look at the ports of the computer that runs the tests
        self.phone.open_ports = lambda: iter([p for p in (self.android.wifi_port, self.android.fixed) if p])
        self.phone.on_wifi = lambda: True
        self.phone._online = lambda: not (self.android.fake / "no-internet").exists()

    def run_phone(self, *args):
        """Returns (exit code, output, errors)."""
        out, err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(sys, "argv", ["phone", *args]):
            try:
                self.phone.main()
            except SystemExit as e:
                code = e.code or 0
        texts = []
        for f in (out, err):
            f.flush()
            texts.append(f.buffer.getvalue().decode(errors="replace"))
        return (code, *texts)

    def ok(self, *args):
        code, out, err = self.run_phone(*args)
        self.assertEqual(code, 0, "%s: %s%s" % (args, out, err))
        return out

    def fails(self, words, *args):
        code, out, err = self.run_phone(*args)
        self.assertNotEqual(code, 0, "%s should fail, and said: %s" % (args, out))
        self.assertIn(words, out + err)
        return out

    def talk(self, name):
        """What follows comes from this conversation."""
        os.environ["CLAUDE_CODE_SESSION_ID"] = name

    def quick(self, factor=20):
        """The waiting inside a command takes less time."""
        real = time.sleep
        patch = mock.patch.object(self.phone.time, "sleep", lambda seconds: real(seconds / factor))
        patch.start()
        self.addCleanup(patch.stop)

    @contextlib.contextmanager
    def keeper(self):
        """The part that looks after the connection. It looks all the time, and not every 30 seconds."""
        real, over = time.sleep, threading.Event()

        def sleep(seconds):
            if seconds == 30 and over.is_set():
                sys.exit()          # ends only this thread
            real(0.05 if seconds == 30 else seconds)
        with mock.patch.object(self.phone.time, "sleep", sleep):
            thread = threading.Thread(target=self.phone._keep, daemon=True)
            thread.start()
            try:
                yield
            finally:
                over.set()
                thread.join(60)

    def state(self, name):
        try:
            return (self.android.state / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def calls(self):
        return self.android.calls()


class Tasks(Case):
    def test_status(self):
        out = self.ok("status")
        for words in ("connected: yes, only while the phone is on Wi-Fi", "the user approves every task", "Test Phone, Android 15",
                      "battery: 81%, charging", "front app: com.example", "locked or off: no", "started: no"):
            self.assertIn(words, out)

    def test_nothing_works_before_start(self):
        for args in (["look"], ["tap", "1", "2"], ["type", "x"], ["open", "Waze"], ["shell", "id"], ["notifications"], ["pull", "/x"],
                     ["set", "wifi", "on"], ["termux", "id"], ["close", "Waze"], ["clipboard"], ["install", "a.apk"], ["zoom", "in"]):
            with self.subTest(args):
                self.fails("NOT STARTED", *args)
        self.assertEqual(self.calls(), "")

    def test_start_and_done(self):
        self.fails("say what you will do", "start")
        out = self.ok("start", "לשלוח הודעה")
        self.assertIn("for 20 minutes", out)
        calls = self.calls()
        self.assertNotIn("input keyevent", calls)       # the screen is on already
        self.assertIn("notification post", calls)
        self.assertIn("לשלוח הודעה", calls)
        self.assertEqual(self.android.setting("system.screen_off_timeout"), "600000")
        self.assertIn("started: yes, for 20 more minutes", self.ok("status"))
        self.ok("done", "נשלח")
        calls = self.calls()
        self.assertIn("נשלח", calls)
        self.assertIn("com.anthropic.claude/.Main", calls)
        self.assertEqual(self.android.setting("system.screen_off_timeout"), "30000")
        self.fails("NOT STARTED", "look")
        self.assertRegex(self.state("log.txt"), "APPROVED לשלוח הודעה\n.*DONE נשלח")

    def test_approval_ends(self):
        self.ok("start", "x")
        task = json.loads(self.state("task"))
        (self.android.state / "task").write_text(json.dumps(dict(task, until=time.time() - 1)))
        self.fails("NOT STARTED", "look")
        self.assertEqual(self.android.setting("system.screen_off_timeout"), "30000")
        (self.android.state / "task").write_text(json.dumps(dict(task, until=time.time() + 99999)))      # nobody can make it longer
        self.fails("NOT STARTED", "look")
        (self.android.state / "task").write_text("[broken")
        self.fails("NOT STARTED", "look")
        self.ok("start", "x")

    def test_locked_phone(self):
        self.android.front("com.example", locked=True)
        self.fails("PHONE LOCKED", "start", "x")
        self.assertNotRegex(self.calls(), "dismiss|swipe|keyevent 82")      # a lock with a code is the user's
        self.fails("NOT STARTED", "look")

    def test_a_lock_without_a_code(self):
        """It only keeps pockets out. Phones differ in what opens it."""
        for way, call in (("dismiss", "wm dismiss-keyguard"), ("swipe", "input swipe 540 1920 540 480 250"), ("menu", "input keyevent 82")):
            with self.subTest(way):
                self.android.write("opens-with", way)
                self.android.front("com.example", locked=True, code=False)
                self.android.sleep(1000, awake=False)
                self.calls()
                self.ok("start", "x")
                self.assertIn(call, self.calls())
                self.ok("look")
                self.ok("done", "y")
        self.android.write("opens-with", "nothing")
        self.android.front("com.example", locked=True, code=False)
        self.fails("PHONE LOCKED", "start", "x")

    def test_the_screen_goes_off_again(self):
        self.android.sleep(1000, awake=False)
        self.ok("start", "x")
        self.assertEqual(self.calls().count("input keyevent"), 1)       # only the wake-up key
        self.ok("start", "y")                       # in the middle of the task, so the screen is on by now
        self.calls()
        self.ok("done", "z")
        calls = self.calls()
        self.assertIn("input keyevent 223", calls)
        self.assertNotIn("com.anthropic.claude", calls)
        self.assertIn("mWakefulness=Asleep", self.android.read("power"))

    def test_a_phone_that_lies_on_its_face(self):
        """Xiaomi turns its screen off again half a second after the usual key. That is not the user's stop."""
        for code in (False, True):
            with self.subTest(code=code):
                if code:
                    self.android.lock()
                else:
                    self.android.front("com.example", locked=True, code=False)
                    self.android.sleep(1000, awake=False)
                self.android.write("covered", "")
                self.calls()
                self.ok("start", *["--unlock=2580"] * code, "x")
                self.assertRegex(self.calls(), "(?s)keyevent 224.*keyevent 82.*keyevent 24\n.*wm dismiss-keyguard")
                self.ok("tap", "10", "10")
                self.ok("done", "y")
                self.assertIn("mWakefulness=Asleep", self.android.read("power"))
                self.assertNotIn("STOPPED", self.state("log.txt"))
        self.android.write("covered", "always")
        self.fails("SCREEN STAYS OFF", "start", "x")
        self.fails("NOT STARTED", "look")

    def test_a_phone_that_does_not_say_whether_its_screen_is_on(self):
        self.android.write("power", "  mSomethingNew=1\n")
        self.ok("start", "x")
        self.ok("tap", "10", "10")
        self.ok("done", "y")
        self.assertNotIn("keyevent 223", self.calls())

    def test_another_command_while_it_starts(self):
        """Claude runs several commands at once. One that comes while "phone start" wakes the phone must not take the dark screen for a stop."""
        self.android.choose(**FULL)
        self.android.sleep(1000, awake=False)
        self.phone._take_screen("x")            # what "phone start" does first
        self.ok("shell", "echo hi")
        self.assertNotIn("STOPPED", self.state("log.txt"))
        self.ok("start", "x")

    def test_side_button_while_it_starts(self):
        for when in ("wake", "dismiss"):
            with self.subTest(when):
                self.android.front("com.example", locked=True, code=False)
                self.android.sleep(1000, awake=False)
                self.android.write("side-button", when)
                self.fails("STOPPED", "start", "x")
                self.assertIn("mWakefulness=Asleep", self.android.read("power"))
                self.fails("NOT STARTED", "look")

    def test_side_button_stops(self):
        self.ok("start", "x")
        self.ok("tap", "10", "10")
        self.android.sleep(2000)        # the screen went off, and is on again
        self.calls()
        self.fails("STOPPED", "tap", "10", "10")
        self.assertNotIn("input tap", self.calls())
        self.fails("NOT STARTED", "tap", "10", "10")
        self.ok("start", "x")           # the user approved again
        self.ok("tap", "10", "10")

    def test_screen_off_stops(self):
        self.ok("start", "x")
        self.android.sleep(1000, awake=False)
        self.fails("STOPPED", "look")

    def test_the_screen_went_off_by_itself(self):
        """Nobody did that, so it does not count as the user's stop."""
        self.ok("start", "x")
        self.android.sleep(2000, awake=False, reason="timeout")
        self.fails("SCREEN OFF", "look")
        self.assertNotIn("STOPPED", self.state("log.txt"))
        self.assertEqual(self.android.setting("system.screen_off_timeout"), "30000")
        self.ok("start", "x")

    def test_language(self):
        self.ok("start", "x")
        self.assertIn("לעצירה מיידית", self.calls())
        self.android.prop("persist.sys.locale", "")             # not every phone has this one
        self.android.prop("ro.product.locale", "en-US")
        self.ok("start", "x")
        self.assertIn("To stop it at once", self.calls())
        self.android.prop("persist.sys.locale", "fr-FR")
        self.ok("done")
        self.assertIn("Done", self.calls())

    def test_failures_are_in_the_diary(self):
        self.ok("start", "x")
        self.fails("is not on the screen", "tap", "לא קיים")
        self.assertIn("FAILED tap: 'לא קיים' is not on the screen", self.state("log.txt"))
        self.android.front("com.leumi.leumiwallet")
        self.fails("BLOCKED APP", "type", "my secret")
        self.assertRegex(self.state("log.txt"), "FAILED type: BLOCKED APP")
        self.assertNotIn("secret", self.state("log.txt"))
        self.ok("_note", "something", "happened")
        self.assertRegex(self.state("log.txt"), r"(?m)^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d SYSTEM something happened$")

    def test_not_connected(self):
        self.android.wireless = False
        self.android.devices.clear()
        out = self.fails("NOT CONNECTED", "start", "x")
        self.assertIn("ניפוי באגים אלחוטי", out)

    def test_connects_again_by_itself(self):
        self.android.devices.clear()
        self.ok("start", "x")

    def test_help(self):
        self.assertIn("the user approves it", self.ok("help"))
        code, out, _ = self.run_phone("nonsense")
        self.assertEqual(code, 2)
        self.assertIn("phone look", out)
        for line in filter(None, self.phone.HELP.splitlines()):         # every command in the help exists
            self.assertTrue(hasattr(self.phone, "cmd_" + line.split()[1].replace("-", "_")), line)


class Conversations(Case):
    """Several of them, and one screen."""
    answers = FULL

    def setUp(self):
        super().setUp()
        self.phone.PATIENCE = 0
        self.talk("A")
        self.ok("start", "להזמין מונית")
        self.calls()

    def test_the_second_one_waits(self):
        self.talk("B")
        self.assertIn("להזמין מונית", self.fails("SCREEN BUSY", "start", "x"))
        self.fails("Another conversation has the screen now, for: להזמין מונית", "tap", "1", "1")
        self.assertIn("another conversation has the screen now, for: להזמין מונית", self.ok("status"))
        self.assertEqual(self.ok("shell", "echo hi"), "hi\n")       # what does not need the screen
        self.assertNotIn("input", self.calls())
        self.phone.PATIENCE = 10
        began = time.time()

        def end():
            self.phone._state("task", "")
        threading.Timer(1.5, end).start()
        self.ok("start", "x")                                       # and as soon as the first one is done, it goes on
        self.assertLess(time.time() - began, 8)
        self.ok("tap", "1", "1")
        self.talk("A")
        self.fails("NOT STARTED", "tap", "1", "1")

    def test_done_ends_only_the_own_task(self):
        self.talk("B")
        self.ok("done", "x")
        self.assertNotIn("claude", self.calls())
        self.talk("A")
        self.ok("tap", "1", "1")
        self.ok("done", "y")
        self.talk("B")
        self.ok("start", "x")

    def test_one_that_does_nothing_gives_the_screen_up(self):
        quiet = time.time() - self.phone.QUIET - 1
        os.utime(self.android.state / "task", (quiet, quiet))
        self.ok("tap", "1", "1")                                    # now it used the screen
        self.talk("B")
        self.fails("SCREEN BUSY", "start", "x")
        os.utime(self.android.state / "task", (quiet, quiet))
        self.ok("start", "x")
        self.ok("tap", "1", "1")

    def test_a_stop_is_for_everyone(self):
        self.android.sleep(2000)                                    # the user stops A, and B wants to start right then
        self.talk("B")
        self.fails("STOPPED", "start", "x")
        self.fails("STOPPED", "start", "x")
        self.ok("shell", "echo hi")                                 # nobody stopped B itself
        self.ok("start", "--again", "x")                            # the user allowed B to go on
        self.assertNotIn("--again", self.state("log.txt"))
        self.ok("done", "y")
        self.ok("start", "z")                                       # and does not have to say it again
        self.ok("done", "y")
        self.talk("A")
        self.fails("STOPPED", "shell", "echo hi")                   # but A still waits
        self.fails("STOPPED", "start", "x")
        self.ok("start", "--again", "x")
        self.ok("shell", "echo hi")

    def test_two_at_the_same_moment(self):
        self.ok("done", "x")
        won = []

        def take(name):
            with mock.patch.object(self.phone, "_me", lambda: threading.current_thread().name):
                try:
                    self.phone._take_screen(name)
                    won.append(name)
                except self.phone.Problem:
                    pass
        with mock.patch.object(self.phone, "_me", lambda: threading.current_thread().name):
            threads = [threading.Thread(target=take, args=("t%d" % n,), name="t%d" % n) for n in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(won), 1)


class Screen(Case):
    def setUp(self):
        super().setUp()
        self.ok("start", "x")
        self.calls()

    def test_look(self):
        self.android.ui(
            node("כותרת", (0, 100, 1080, 200)),
            node("", (0, 300, 1080, 500), "LinearLayout", click=True, inside=node("דנה", (20, 300, 500, 400)) + node("מה קורה?", (20, 400, 500, 500))),
            node("", (900, 2200, 1000, 2300), "ImageButton", click=True, desc="שליחה"),
            node("הקלדת הודעה", (100, 2200, 800, 2300), "EditText", click=True, focused="true"),
            node("", (0, 0, 50, 50), "ImageView", click=True, name="menu"),
            node("\u200fימין\u200e", (0, 600, 200, 700), "CheckBox", click=True, checked="true"),
            node("", (0, 0, 0, 0), click=True, desc="בלי גודל"))
        out = self.ok("look")
        self.assertIn('front app: com.example\nscreenshot: %s/screen.png' % self.work, out)
        self.assertIn('(270,75) text "כותרת"', out)                 # 1080x2400 is shown at half size
        self.assertIn('(270,200) button "דנה · מה קורה?"', out)     # one line for a row of a list
        self.assertIn('(475,1125) button "שליחה"', out)
        self.assertIn('(225,1125) field "הקלדת הודעה" [focused]', out)
        self.assertIn('(12,12) button #menu', out)
        self.assertIn('(50,325) button "ימין" [checked]', out)
        self.assertNotIn("בלי גודל", out)
        self.assertEqual(out.count("דנה"), 1)
        from PIL import Image
        with Image.open(self.work / "screen.png") as im:
            self.assertEqual(im.size, (540, 1200))
        self.assertEqual(list((self.android.fake / "tmp").iterdir()), [self.android.fake / "tmp/tapopus-scrcpy.jar"]
                         if (self.android.fake / "tmp/tapopus-scrcpy.jar").exists() else [])      # nothing stays behind
        (self.work / "screen.png").unlink()
        out = self.ok("look", "--text")
        self.assertNotIn("screenshot", out)
        self.assertFalse((self.work / "screen.png").exists())

    def test_look_at_a_video(self):
        self.android.write("moving", "")
        out = self.ok("look")
        self.assertIn("The screen keeps moving", out)
        self.assertTrue((self.work / "screen.png").exists())

    def test_tap(self):
        self.android.ui(node("ביטול", (100, 100, 300, 200), "Button", click=True), node("אישור", (400, 100, 600, 200), "Button", click=True),
                        node("אישור הזמנה", (0, 0, 1080, 90)))
        self.assertIn('tapped: "אישור"', self.ok("tap", "אישור"))
        self.assertIn("input tap 500 150", self.calls())
        self.ok("tap", "270", "600")
        self.assertIn("input tap 540 1200", self.calls())
        self.ok("hold", "ביטול")
        self.assertIn("input swipe 200 150 200 150 900", self.calls())
        self.fails("is not on the screen", "tap", "לא קיים")
        self.android.ui(node("מחיקה", (0, 0, 100, 100), click=True), node("מחיקה", (0, 200, 100, 300), click=True))
        out = self.fails("2 places match", "tap", "מחיקה")
        self.assertIn("(25,125)", out)
        self.assertNotIn("input tap", self.calls())

    def test_two_taps_and_two_fingers(self):
        self.ok("double", "270", "600")
        self.assertEqual([c.split()[1] for c in self.calls().splitlines() if c.startswith("touch")], ["0", "1", "0", "1"])
        self.ok("zoom", "in")
        touches = [c.split() for c in self.calls().splitlines() if c.startswith("touch")]
        self.assertEqual(len(touches), 34)
        xs = [int(t[3].split(",")[0]) for t in touches]
        self.assertLess(xs[1] - xs[0], xs[-1] - xs[-2])           # the fingers moved apart
        self.assertEqual({t[1] for t in touches[-2:]}, {"1"})     # and both were lifted
        self.assertTrue(all(0 <= x <= 1080 for x in xs))
        self.fails("use: phone zoom", "zoom", "sideways")

    def test_type(self):
        self.ok("type", "hello world", "--enter")
        self.assertIn("input text hello%sworld\ninput keyevent 66", self.calls())
        self.ok("type", "שלום 😀\nשורה שנייה; $(rm -rf x) 'ציטוט'")
        self.assertIn("clipboard paste=1 שלום 😀\nשורה שנייה; $(rm -rf x) 'ציטוט'", self.calls())
        self.ok("type", "--replace", "חדש")
        self.assertRegex(self.calls(), "(?s)input keycombination 113 29\ninput keyevent 67\n.*clipboard paste=1 חדש")
        self.assertNotIn("שלום", self.state("log.txt"))          # what was typed is not written down

    def test_keys(self):
        for key, call in (("back", "input keyevent 4"), ("notifications", "cmd statusbar expand-notifications"),
                          ("select-all", "input keycombination 113 29"), ("KEYCODE_F1", "input keyevent KEYCODE_F1")):
            self.ok("key", key)
            self.assertIn(call + "\n", self.calls())
        self.fails("use one of these", "key", "nothing")
        self.fails("use one of these", "key", "4; reboot")

    def test_swipe_and_drag(self):
        self.ok("swipe", "up")
        self.assertIn("input swipe 540 1800 540 600 350", self.calls())
        self.ok("drag", "100", "100", "200", "300")
        self.assertIn("input swipe 200 200 400 600 800", self.calls())
        self.ok("drag", "100", "100", "200", "300", "--hold")
        self.assertIn("input draganddrop 200 200 400 600 800", self.calls())
        self.fails("use: phone drag", "drag", "1", "2")
        self.fails("use: phone swipe", "swipe", "sideways")

    def test_outside_the_screen(self):
        """Real pixels instead of the numbers that "look" gives. Android ignores such a tap without a word."""
        for words in (("tap", "700", "300"), ("hold", "100", "1300"), ("double", "600", "100"), ("drag", "100", "100", "100", "1700")):
            self.fails("is not on the screen, which ends at (540,1200)", *words)
        self.assertNotRegex(self.calls(), "(?m)^(input|touch)")
        self.ok("tap", "540", "1200")                               # the very edge
        self.assertIn("input tap 1079 2399", self.calls())
        self.android.write("window", self.android.read("window").replace("cur=1080x2400", "cur=2400x1080"))     # held sideways
        self.ok("tap", "1100", "300")
        self.assertIn("input tap 2200 600", self.calls())
        self.fails("which ends at (1200,540)", "tap", "300", "700")

    def test_find_scrolls(self):
        self.android.ui(node("ראשון", (0, 100, 100, 200)))
        self.android.ui(node("פרטיות", (0, 500, 100, 600), click=True), file="next.xml")
        self.assertIn('(25,275) button "פרטיות"', self.ok("find", "פרטיות"))
        self.fails("did not show, down to the end", "find", "אין כזה")

    def test_wait(self):
        self.assertIn("waited 0.1", self.ok("wait", "0.1"))
        self.android.ui(node("טוען", (0, 0, 100, 100)))
        threading.Timer(1, self.android.ui, [node("סיום", (0, 0, 100, 100))]).start()
        self.assertIn("סיום", self.ok("wait", "סיום"))

    def test_phone_that_refuses_taps(self):
        self.android.write("no-taps", "")
        self.fails("THE PHONE REFUSES TAPS", "tap", "1", "1")

    def test_blocked_app(self):
        self.android.front("com.leumi.leumiwallet")
        for args in (["look"], ["tap", "1", "1"], ["type", "1234"], ["key", "enter"], ["shell", "id"], ["clipboard"]):
            self.fails("BLOCKED APP", *args)
        self.assertEqual(self.calls(), "")
        self.assertFalse((self.work / "screen.png").exists())
        self.assertEqual(list((self.android.fake / "tmp").iterdir()), [])
        self.android.front("com.example")
        self.android.ui(node("קוד"), package="com.paypal.android.p2pmobile")       # a blocked app inside another one
        self.fails("BLOCKED APP", "look")

    def test_unknown_app_in_front(self):
        self.android.write("window", "")
        self.android.write("activity", "")
        self.fails("CANNOT TELL", "tap", "1", "1")
        self.assertEqual(self.calls(), "")


class Apps(Case):
    def setUp(self):
        super().setUp()
        self.ok("start", "x")
        self.calls()

    def test_open(self):
        self.ok("open", "Waze")
        self.assertIn("com.waze/.Main", self.calls())
        self.ok("open", "הגדרות")
        self.assertIn("com.android.settings/.Main", self.calls())
        self.ok("open", "וואטסאפ")
        self.assertIn("com.whatsapp.w4b/.Main", self.calls())
        self.ok("open", "whatsapp")
        self.assertIn("com.whatsapp/.Main", self.calls())
        self.fails("BLOCKED APP", "open", "PayPal")
        self.fails("no app named", "open", "אין כזו")
        self.fails("is not installed", "open", "no.such.app")
        self.assertNotIn("paypal", self.calls())

    def test_apps(self):
        out = self.ok("apps")
        self.assertIn("הגדרות  (com.android.settings)", out)
        self.assertEqual(self.ok("apps", "waze"), "Waze  (com.waze)\n")

    def test_url(self):
        self.ok("url", "https://wa.me/972501234567?text=a&b='c'")
        self.assertIn("-d https://wa.me/972501234567?text=a&b='c'", self.calls())
        for bad in ("javascript:alert(1)", "file:///x", "intent://x", "content://x"):
            self.fails("use: phone url", "url", bad)
        self.fails("the phone answered", "url", "https://no.such.app")

    def test_close(self):
        self.ok("close", "Waze")
        self.assertIn("am force-stop com.waze", self.calls())
        self.fails("BLOCKED APP", "close", "com.paypal.android.p2pmobile")

    def test_which_apps_are_blocked(self):
        for app in ("com.leumi.leumiwallet com.ideomobile.hapoalim com.eg.android.AlipayGphone com.unionpay cmb.pb com.icbc com.dbs.sg.dbsmbanking com.jkos.app kz.kaspi.mobile "
                    "ru.sberbankmobile ru.yoo.money com.ftband.mono uz.dida.payme com.venmo com.squareup.cash com.chase.sig.android com.infonow.bofa com.citi.citimobile "
                    "com.revolut.revolut co.uk.getmondo com.phonepe.app com.nu.production com.kraken.trade com.binance.dev com.ledger.live com.google.android.apps.authenticator2 "
                    "com.twofasapp com.x8bit.bitwarden io.enpass.app proton.android.pass com.onepassword.android com.samsung.android.spay").split():
            self.assertTrue(self.phone._is_blocked(app), app)
        for app in ("com.whatsapp com.tencent.mm org.telegram.messenger com.vkontakte.android com.taobao.taobao com.android.chrome com.android.settings com.android.vending "
                    "com.miui.home com.miui.securitycenter com.sec.android.app.launcher com.google.android.gm com.google.android.apps.maps com.google.android.apps.messaging "
                    "com.termux com.anthropic.claude com.spotify.music com.waze com.samsung.android.dialer org.example.gazelle il.co.greenpass.app").split():
            self.assertFalse(self.phone._is_blocked(app), app)
        for command in ("am start -n kz.kaspi.mobile/.Main", "ls /data/data/cmb.pb", "pm clear com.eg.android.AlipayGphone"):
            self.assertRaises(self.phone.Problem, self.phone.check_behind, command)
        self.android.choose(**dict(FULL, BANKS="open"))
        self.assertFalse(self.phone._is_blocked("com.paypal.android.p2pmobile"))

    def test_notifications(self):
        record = ("    NotificationRecord(0x0b5d1d3a: pkg=%s user=UserHandle{0} id=1 tag=null importance=4 key=0|x|1|null|10: Notification(channel=c))\n"
                  "      uid=10311 userId=0\n      extras={\n          android.title=String (%s)\n%s          android.subText=null\n      }\n")
        self.android.write("notification", "Current Notification Manager state:\n  Notification List:\n" +
                           record % ("com.whatsapp", "דנה (3)", "          android.text=String (שורה ראשונה\nשורה (שנייה))\n") +
                           record % ("com.example", "הורדה", "          android.bigText=SpannableString (הטקסט המלא)\n          android.text=String (קצר)\n") +
                           record % ("com.paypal.android", "סודי", "          android.text=String (סודי מאוד)\n"))
        self.ok("apps")
        out = self.ok("notifications")
        self.assertEqual(out, "WhatsApp: דנה (3) | שורה ראשונה\nשורה (שנייה)\ncom.example: הורדה | הטקסט המלא\n")
        self.android.write("notification", "  Notification List:\n")
        self.assertIn("there are no notifications", self.ok("notifications"))

    def test_clipboard(self):
        self.assertIn("the clipboard is empty", self.ok("clipboard"))
        self.ok("clipboard", "טקסט להעתקה")
        self.assertIn("clipboard paste=0 טקסט להעתקה", self.calls())
        self.assertEqual(self.ok("clipboard"), "טקסט להעתקה\n")

    def test_contacts(self):
        self.android.write("contacts", "Row: 0 display_name=דנה כהן, data1=050-123-4567\nRow: 1 display_name=דנה כהן, data1=050-123-4567\n"
                           "Row: 2 display_name=יוסי, מוסך, data1=+97239999999\nRow: 3 display_name=NULL, data1=100\n")
        self.assertEqual(self.ok("contacts", "דנה"), "דנה כהן: 050-123-4567\n")
        self.assertEqual(self.ok("contacts", "מוסך"), "יוסי, מוסך: +97239999999\n")
        self.assertEqual(self.ok("contacts", "0501234567"), "דנה כהן: 050-123-4567\n")
        self.assertIn("no contact matches", self.ok("contacts", "רוני"))

    def test_set(self):
        self.quick()
        for name in self.phone.SWITCHES:
            for value in ("on", "off"):
                if (name, value) != ("wifi", "off"):
                    self.ok("set", name, value)
        calls = self.calls()
        for words in ("svc wifi enable", "svc data disable", "cmd location set-location-enabled true", "cmd uimode night no",
                      "settings put system accelerometer_rotation 0", "cmd connectivity airplane-mode enable"):
            self.assertIn(words, calls)
        self.assertIn("phone set wifi off --anyway", self.fails("would cut you off", "set", "wifi", "off"))
        self.assertNotIn("svc wifi disable", self.calls())
        self.ok("set", "wifi", "off", "--anyway")                   # the user knows it, and wants it all the same
        self.assertIn("svc wifi disable", self.calls())
        self.ok("set", "volume", "50%")
        self.assertIn("cmd media_session volume --stream 3 --set 8", self.calls())
        self.ok("set", "brightness", "70")
        self.assertIn("cmd display set-brightness 0.70", self.calls())
        for bad in (["volume", "loud"], ["wifi", "50"], ["nothing", "on"], ["volume"], []):
            self.fails("use: phone set", "set", *bad)
        self.android.write("setting/global.adb_enabled", "1")       # a connection that does not need Wi-Fi
        self.android.prop("service.adb.tcp.port", "23456")
        self.ok("set", "wifi", "off")

    def test_the_last_internet_connection(self):
        """Without it this conversation would end, and could not turn it on again."""
        self.quick()
        self.android.write("internet-ends", "svc data disable")
        out = self.fails("TURNED BACK", "set", "data", "off")
        self.assertIn("phone set data off --anyway", out)
        self.assertEqual(self.calls(), "svc data disable\nsvc data enable\n")
        self.assertEqual(list((self.android.fake / "tmp").iterdir()), [])       # so the phone itself does nothing more
        self.ok("set", "data", "off", "--anyway")
        self.assertEqual(self.calls(), "svc data disable\n")
        self.ok("set", "data", "off")                                           # there is no internet anyway
        self.assertEqual(self.calls(), "svc data disable\n")

    def test_the_phone_turns_it_on_again_by_itself(self):
        """When the command itself is cut off, nobody is left to do it."""
        self.android.write("internet-ends", "svc data disable")
        with mock.patch.object(self.phone.time, "sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.phone._carefully("svc data disable", "svc data enable", "data off")
        for _ in range(100):
            if "svc data enable" in self.android.read("calls"):
                break
            time.sleep(0.05)
        else:
            self.fail("the phone did nothing")

    def test_files(self):
        data = bytes(range(256)) * 700
        there = self.android.fake / "תמונה bank.bin"
        there.write_bytes(data)
        self.assertIn("(179200 bytes)", self.ok("pull", str(there)))
        self.assertEqual((self.work / "תמונה bank.bin").read_bytes(), data)
        self.fails("No such file", "pull", "/no/such/file")
        self.assertEqual([p.name for p in self.work.iterdir()], ["תמונה bank.bin"])
        (self.work / "a.bin").write_bytes(data[::-1])
        self.ok("push", "a.bin", str(self.android.fake) + "/")
        self.assertEqual((self.android.fake / "a.bin").read_bytes(), data[::-1])
        self.fails("cannot create", "push", "a.bin", "/no/such/folder/a.bin")
        (self.work / "app.apk").write_bytes(data)
        self.assertIn("installed", self.ok("install", "app.apk"))
        self.assertEqual((self.android.fake / "installed.apk").read_bytes(), data)

    def test_shell(self):
        code, out, err = self.run_phone("shell", "echo out; echo err >&2; exit 7")
        self.assertEqual((code, out, err), (7, "out\n", "err\n"))
        self.assertIn("SHELL echo out", self.state("log.txt"))
        self.assertEqual(self.ok("shell", "cat"), "")               # a command that waits for input ends
        self.fails("BLOCKED APP", "shell", "am start -n com.paypal.android.p2pmobile/.Main")
        self.assertEqual(self.ok("shell", "echo /sdcard/bank.pdf"), "/sdcard/bank.pdf\n")
        self.fails("NO ROOT", "root", "id")


class Full(Case):
    answers = FULL

    def test_works_without_a_start(self):
        self.assertIn("full, without asking", self.ok("status"))
        self.assertEqual(self.ok("shell", "echo hi"), "hi\n")
        self.android.front("com.example", locked=True)              # also while the phone is locked
        self.android.sleep(5000, awake=False)
        self.assertEqual(self.ok("shell", "echo hi"), "hi\n")
        self.fails("What does not need the screen works", "start", "x")
        self.fails("NOT STARTED", "tap", "1", "1")                  # the screen needs a start, so that the user sees it

    def test_side_button_stops(self):
        self.ok("start", "x")
        self.android.sleep(2000)
        self.fails("STOPPED", "shell", "echo hi")
        self.fails("STOPPED", "shell", "echo hi")                   # and it stays so, until the user allows more
        self.assertIn('phone start --again "<task>"', self.fails("STOPPED", "start", "x"))
        self.ok("start", "--again", "x")
        self.ok("shell", "echo hi")
        self.ok("start", "y")

    def test_the_screen_went_off_by_itself(self):
        self.ok("start", "x")
        self.android.sleep(2000, awake=False, reason="timeout")
        self.assertEqual(self.ok("shell", "echo hi"), "hi\n")       # this does not need the screen
        self.fails("NOT STARTED", "tap", "1", "1")
        self.ok("start", "x")

    def test_side_button_and_a_locked_phone(self):
        self.ok("start", "x")
        self.android.front("com.example", locked=True)
        self.android.sleep(2000, awake=False)
        self.fails("STOPPED", "tap", "1", "1")
        self.fails("STOPPED", "shell", "echo hi")
        self.fails("STOPPED", "start", "x")
        self.fails("PHONE LOCKED", "start", "--again", "x")
        self.ok("shell", "echo hi")

    def test_open_banks(self):
        self.android.front("com.leumi.leumiwallet")
        self.fails("BLOCKED APP", "shell", "echo hi")
        self.android.choose(**dict(FULL, BANKS="open"))
        self.ok("start", "x")
        self.assertIn("front app: com.leumi.leumiwallet", self.ok("look"))
        self.ok("open", "PayPal")
        self.ok("shell", "echo com.paypal.android")


class Lock(Case):
    """A lock that has a code, and Claude may open it."""
    answers = dict(FULL, UNLOCK="ask")

    def setUp(self):
        super().setUp()
        self.android.lock("2580")
        self.phone._code("2580")

    def typed(self):
        return [line[11:] for line in self.calls().splitlines() if line.startswith("input text ")]

    def test_only_after_a_yes(self):
        out = self.fails("PHONE LOCKED", "start", "x")
        self.assertIn('Ask the user in this chat, and only after a yes run: phone start --unlock "<task>"', out)
        self.assertIn("phone allow unlock", out)
        self.assertNotRegex(self.calls(), "dismiss|input text|locksettings")
        self.assertIn("Started", self.ok("start", "--unlock", "לשלוח הודעה"))
        self.assertFalse(self.android.locked())
        self.assertEqual(self.typed(), ["2580"])
        self.assertIn("front app: com.example", self.ok("look"))
        self.ok("done", "נשלח")
        self.assertTrue(self.android.locked())                      # the phone is left the way it was
        self.assertNotIn("com.anthropic.claude", self.calls())
        self.fails("PHONE LOCKED", "start", "y")                    # that yes was for one task
        self.assertRegex(self.state("log.txt"), "UNLOCKED the phone, as the user allowed\n.*START לשלוח הודעה\n")
        self.assertNotIn("2580", self.state("log.txt") + self.state("task"))
        self.assertNotIn("2580", self.state("code"))                # nobody reads it there by accident
        self.assertFalse((self.android.fake / "wrong").exists())

    def test_locked_again_when_the_screen_was_on(self):
        self.android.sleep(1000)
        self.ok("start", "--unlock", "x")
        self.ok("done", "y")
        self.assertTrue(self.android.locked())

    def test_nothing_is_saved(self):
        self.phone._forget_code()
        for words in (["start", "x"], ["start", "--unlock", "x"]):
            said = self.fails("PHONE LOCKED", *words)
            self.assertIn("tapopus unlock", said)
            self.assertIn("--unlock=<the code>", said)
        self.assertNotRegex(self.calls(), "dismiss|input text|locksettings")

    def test_a_code_from_the_chat(self):
        self.phone._forget_code()
        self.assertIn("this code", self.fails("PHONE LOCKED", "start", "--unlock=1111", "x"))
        self.ok("start", "--unlock=2580", "x")
        self.assertEqual(self.state("code"), "")                    # it was for this one time
        self.ok("done", "y")
        self.fails("WRONG CODE", "allow", "code=1111")
        self.assertEqual(self.state("code"), "")
        self.android.choose(**dict(FULL, UNLOCK="no"))
        self.assertIn("after a yes, with the saved code", self.ok("allow", "code=2580"))
        self.assertEqual(self.phone.setting("UNLOCK"), "ask")       # or the launcher would delete the code at its next start
        self.ok("start", "--unlock", "x")
        self.assertNotRegex(self.state("log.txt"), "2580|1111")

    def test_always(self):
        self.assertIn("opening the lock: after a yes", self.ok("allow"))
        self.assertIn("opening the lock: always", self.ok("allow", "unlock"))
        self.assertIn("מעכשיו Claude פותח את הנעילה", self.calls())  # the phone shows it too
        self.assertIn("UNLOCK=always", self.state("settings"))
        self.assertIn("CONTROL=full\nBANKS=blocked\n", self.state("settings"))
        for _ in range(2):
            self.ok("start", "x")
            self.assertFalse(self.android.locked())
            self.ok("done", "y")
        self.assertIn("after a yes", self.ok("forbid", "unlock"))
        self.fails("PHONE LOCKED", "start", "x")
        self.ok("start", "--unlock", "x")
        self.ok("done", "y")
        self.assertIn("no code is saved", self.ok("forbid", "code"))
        self.assertEqual(self.state("code"), "")
        self.fails("NO CODE is saved", "allow", "unlock")
        self.assertEqual(self.phone.setting("UNLOCK"), "no")

    def test_a_wrong_code_is_tried_only_once(self):
        """Too many of them block the phone for a while, and some phones delete everything."""
        self.android.choose(**dict(FULL, UNLOCK="always"))
        self.phone._code("1111")
        self.assertIn("is deleted now", self.fails("PHONE LOCKED", "start", "x"))
        for _ in range(3):
            self.assertIn("tapopus unlock", self.fails("PHONE LOCKED", "start", "x"))
        self.assertEqual(self.android.read("wrong"), "x\n")
        self.assertEqual(self.typed(), [])

    def test_after_too_many_wrong_codes(self):
        self.android.write("throttled", "")
        self.fails("Too many wrong codes", "start", "--unlock", "x")
        self.assertEqual(self.typed(), [])
        self.assertEqual(self.phone._code(), "2580")                # it may well be right

    def test_a_phone_that_does_not_say_whether_it_is_right(self):
        self.android.write("says-nothing", "")
        self.ok("start", "--unlock", "x")
        self.ok("done", "y")
        self.phone._code("1111")
        self.assertIn("is deleted now", self.fails("PHONE LOCKED", "start", "--unlock", "x"))
        self.assertEqual(self.android.read("wrong"), "x\n")
        self.assertEqual(self.typed(), ["2580", "1111"])

    def test_a_phone_that_confirms_by_itself(self):
        self.android.write("confirms-itself", "")
        self.ok("start", "--unlock", "x")
        self.assertNotIn("input keyevent 66", self.calls())         # it would land in the app that is behind the lock

    def test_the_second_try(self):
        """When the first letter came before the lock listened. And some phones only ask for the code after a swipe."""
        self.android.write("loses-text", "")
        self.ok("start", "--unlock", "x")
        self.ok("done", "y")
        self.assertEqual(self.android.read("wrong"), "x\n")
        self.android.write("opens-with", "swipe")
        self.ok("start", "--unlock", "x")
        self.ok("done", "y")
        self.android.write("opens-with", "nothing")
        self.assertIn("The code is right", self.fails("PHONE LOCKED", "start", "--unlock", "x"))
        self.assertEqual(self.phone._code(), "2580")

    def test_password(self):
        for code in ("Pass word%s 1", "%%ss%", "it's; $(rm -rf x) \"`&|<>#*?~"):
            with self.subTest(code):
                self.android.lock(code, "PASSWORD")
                self.phone._code(code)
                self.ok("start", "--unlock", "x")
                self.assertFalse(self.android.locked())
                self.ok("done", "y")
        self.assertFalse((self.android.fake / "wrong").exists())

    def test_pattern(self):
        self.android.ui(node("", (100, 900, 980, 1780), "View", name="lockPatternView"), package="com.android.systemui")
        for code in ("2589", "1236987", "7415963", "1672"):
            with self.subTest(code):
                self.android.lock(code, "PATTERN")
                self.phone._code(code)
                self.ok("start", "--unlock", "x")
                self.assertFalse(self.android.locked())
                self.assertEqual(self.typed(), [])
                self.ok("done", "y")
        self.assertFalse((self.android.fake / "wrong").exists())
        self.phone._code("a word")
        self.assertIn("is deleted now", self.fails("PHONE LOCKED", "start", "--unlock", "x"))

    def test_when_something_else_would_get_the_code(self):
        self.android.write("window", self.android.read("window").replace("NotificationShade", "com.whatsapp/com.whatsapp.voipcalling.VoipActivityV2"))
        self.assertIn("com.whatsapp", self.fails("Another app shows on top", "start", "--unlock", "x"))
        self.android.lock("2580")
        self.android.prop("gsm.sim.state", "PIN_REQUIRED,LOADED")
        self.fails("The SIM card asks for its own PIN", "start", "--unlock", "x")
        self.android.prop("gsm.sim.state", "LOADED")
        self.assertEqual(self.typed(), [])
        self.ok("start", "--unlock", "x")

    def test_a_place_that_the_phone_trusts(self):
        self.android.write("trusted", "")
        self.ok("start", "--unlock", "x")
        self.assertEqual(self.typed(), [])

    def test_the_side_button_still_stops(self):
        self.ok("allow", "unlock")
        self.ok("start", "x")
        self.android.front("com.example", locked=True)
        self.android.sleep(2000, awake=False)
        self.fails("STOPPED", "tap", "1", "1")
        self.fails("STOPPED", "start", "x")
        self.assertTrue(self.android.locked())
        self.ok("start", "--again", "x")
        self.assertFalse(self.android.locked())

    def test_the_side_button_while_the_code_is_typed(self):
        self.android.write("side-button", "text")
        self.assertNotIn("works now too", self.fails("STOPPED", "start", "--unlock", "x"))
        self.assertIn("mWakefulness=Asleep", self.android.read("power"))        # and the screen stays off
        self.assertEqual(self.typed(), ["2580"])
        self.fails("STOPPED", "start", "--unlock", "x")
        self.fails("STOPPED", "shell", "echo hi")
        self.ok("start", "--again", "--unlock", "x")

    def test_the_user_opens_the_lock_at_the_same_moment(self):
        """Then the code must not land in the app that is open now."""
        self.android.front("com.whatsapp")
        self.phone.read(self.phone._typing("2580"))
        self.assertNotIn("input", self.calls())

    def test_the_next_conversation_locks_it(self):
        self.talk("A")
        self.ok("start", "--unlock", "x")
        quiet = time.time() - self.phone.QUIET - 1
        os.utime(self.android.state / "task", (quiet, quiet))
        self.talk("B")
        self.ok("start", "y")
        self.assertFalse(self.android.locked())
        self.ok("done", "z")
        self.assertTrue(self.android.locked())

    def test_with_approvals_in_the_app(self):
        self.android.choose(**dict(ASK, UNLOCK="ask"))
        self.assertIn('gets an approval request for this: phone start --unlock "<task>"', self.fails("PHONE LOCKED", "start", "x"))
        self.ok("start", "--unlock", "x")
        self.ok("done", "y")

    def test_for_the_launcher(self):
        def code(words, text=None):
            with mock.patch.object(sys, "stdin", io.StringIO(text or "")):
                return self.ok("_code", *words)
        self.assertEqual(code([]), "saved\n")
        self.phone._forget_code()
        self.assertEqual(code([]), "missing\n")
        self.assertEqual(code(["save"], "1111"), "no\n")
        self.assertEqual(self.phone._code(), "")
        self.assertEqual(code(["save"], "2580"), "yes\n")
        self.assertEqual(self.phone._code(), "2580")
        self.assertIn("unlock yes", self.ok("_check"))
        self.android.write("throttled", "")
        self.assertEqual(code(["save"], "3333"), "wait\n")
        self.assertIn("unlock no", self.ok("_check"))
        self.assertEqual(self.phone._code(), "2580")
        (self.android.fake / "throttled").unlink()
        self.android.write("lock-code", "4444")                     # the user changed the code
        self.assertIn("unlock no", self.ok("_check"))
        self.assertNotIn("unlock", self.ok("_check"))
        (self.android.fake / "lock-code").unlink()
        (self.android.fake / "lock-kind").unlink()
        self.assertEqual(code([]), "none\n")
        self.android.wireless = False
        self.android.devices.clear()
        self.assertEqual(code([]), "missing\n")
        self.assertEqual(code(["save"], "4444"), "unknown\n")
        self.assertEqual(self.phone._code(), "4444")
        self.phone._state("code", "something broken")
        self.assertEqual(self.phone._code(), "")


class Allowed(Case):
    """Blocked apps, and the user opens some of them."""
    answers = FULL

    def test_for_one_task(self):
        self.ok("start", "x")
        out = self.fails("BLOCKED APP: com.paypal.android.p2pmobile", "open", "PayPal")
        self.assertIn('only after a yes run: phone start --with com.paypal.android.p2pmobile "<task>"', out)
        self.assertIn("phone allow com.paypal.android.p2pmobile", out)
        self.ok("start", "--with", "PayPal", "לבדוק יתרה")
        self.assertIn("START לבדוק יתרה\n", self.state("log.txt"))
        self.ok("open", "PayPal")
        self.android.front("com.paypal.android.p2pmobile")
        self.ok("tap", "1", "1")
        self.ok("shell", "am start -n com.paypal.android.p2pmobile/.Main")
        self.fails("BLOCKED APP", "shell", "am start -n com.leumi.leumiwallet/.Main")        # only the one that the user named
        self.ok("done", "y")
        self.fails("BLOCKED APP", "shell", "am start -n com.paypal.android.p2pmobile/.Main")
        self.ok("start", "x")
        self.fails("BLOCKED APP", "look")
        self.ok("start", "--with=com.leumi.leumiwallet", "--with=com.paypal.android.p2pmobile", "x")
        self.ok("look")
        self.fails("no app named", "start", "--with", "אין כזו", "x")
        self.fails("say what you will do", "start", "--with", "PayPal")

    def test_always(self):
        self.assertIn("closed, one opens after a yes\n", self.ok("allow"))
        self.assertIn("always open: com.paypal.android.p2pmobile\n", self.ok("allow", "PayPal"))
        self.assertIn("מעכשיו מותר ל-Claude להשתמש באפליקציה: PayPal", self.calls())
        self.ok("allow", "com.leumi.leumiwallet")
        self.ok("allow", "PayPal")
        self.assertIn("APPS=com.paypal.android.p2pmobile,com.leumi.leumiwallet\n", self.state("settings"))
        self.ok("start", "x")
        self.ok("open", "PayPal")
        self.fails("BLOCKED APP", "open", "com.eg.android.AlipayGphone")
        self.assertNotIn("always open: com.paypal", self.ok("forbid", "PayPal"))
        self.fails("BLOCKED APP", "open", "PayPal")
        self.assertRegex(self.state("log.txt"), "(?s)ALLOWED always: com.paypal.*FORBIDDEN from now on: com.paypal")
        self.assertIn("all open", self.ok("allow", "banks"))
        self.ok("open", "PayPal")
        self.fails("All of these apps are open", "forbid", "PayPal")
        self.assertIn("closed", self.ok("forbid", "banks"))
        self.fails("BLOCKED APP", "open", "com.leumi.leumiwallet")
        self.fails("use: phone forbid", "forbid")

    def test_with_approvals_in_the_app(self):
        self.android.choose(**ASK)
        self.ok("start", "x")
        self.assertIn("gets an approval request for this: phone start --with", self.fails("BLOCKED APP", "open", "PayPal"))
        self.ok("start", "--with", "PayPal", "x")
        self.ok("open", "PayPal")


class Bridge(Case):
    """The helper that runs in Termux, and root."""
    answers = dict(FULL, LINK="root")
    connected = False

    def setUp(self):
        super().setUp()
        self.android.devices.clear()
        self.android.wireless = False       # there is no adb at all here
        usr = self.android.termux / "usr/bin"
        su = usr / "su"
        su.write_text('#!/bin/sh\n[ ! -f "$FAKE/no-root" ] || { echo "Permission denied"; exit 1; }\nshift\nexport FAKE_USER=0\n'
                      'echo "su $1" | head -c 60 >>"$FAKE/su"\nexec sh -c "$(printf %%s "$1" | sed "s#/data/local/tmp#%s#g")"\n' % (self.android.fake / "tmp"))
        su.chmod(0o755)
        (usr / "bash").symlink_to("/bin/bash")
        self.service = threading.Thread(target=self.phone.cmd__serve, args=([],), daemon=True)
        self.service.start()
        for _ in range(100):
            if (self.android.state / "bridge").exists():
                break
            time.sleep(0.02)
        os.umask(0o022)

    def test_everything_through_root(self):
        self.assertEqual(stat.S_IMODE((self.android.state / "bridge").stat().st_mode) & 0o077, 0)      # only for Termux itself
        self.assertIn("connected: yes, through root", self.ok("status"))
        self.ok("start", "x")
        self.assertIn("שלום", self.ok("look"))
        self.assertTrue((self.work / "screen.png").exists())
        self.ok("tap", "שלום")
        self.ok("type", "עברית")
        self.assertIn("clipboard paste=1 עברית", self.calls())
        self.assertEqual(self.ok("clipboard"), "עברית\n")
        self.ok("double", "1", "1")
        self.ok("set", "wifi", "off")
        self.assertNotIn("adb", self.calls())

    def test_root_command(self):
        code, out, err = self.run_phone("root", "echo out; echo err >&2; exit 3")
        self.assertEqual((code, out, err), (3, "out\n", "err\n"))
        self.assertIn("ROOT echo out", self.state("log.txt"))
        self.fails("BLOCKED APP", "root", "cat /data/data/com.paypal.android/x")

    def test_files_through_root(self):
        data = os.urandom(300000)
        (self.work / "a.bin").write_bytes(data)
        self.ok("push", "a.bin", str(self.android.fake / "b.bin"))
        self.ok("pull", str(self.android.fake / "b.bin"), "c.bin")
        self.assertEqual((self.work / "c.bin").read_bytes(), data)

    def test_termux_command(self):
        self.assertEqual(self.ok("termux", "pwd"), str(self.android.termux / "home") + "\n")
        began = time.time()
        self.ok("termux", "sleep 1; (exec /bin/sleep 5; echo late) & echo now")        # a program in the background does not hold it
        self.assertLess(time.time() - began, 3)

    def test_many_at_once(self):
        results = []
        threads = [threading.Thread(target=lambda n=n: results.append(self.phone.shell("echo %d; exit %d" % (n, n)))) for n in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), sorted((n, b"%d\n" % n, "") for n in range(20)))

    def test_caller_gone(self):
        with self.phone._bridge("termux", "/bin/sleep 30 & echo $!; wait") as s:
            pid = int(self.phone._packet(s)[1])
        for _ in range(50):
            try:
                if Path("/proc/%d/stat" % pid).read_text().split()[2] == "Z":
                    break
            except OSError:         # it is gone
                break
            time.sleep(0.1)
        else:
            self.fail("the command went on after its caller was gone")

    def test_no_permission(self):
        self.android.write("no-root", "")
        self.fails("does not give root to Termux", "start", "x")
        self.assertEqual(self.run_phone("_connect")[0], 1)

    def test_no_helper(self):
        (self.android.state / "bridge").unlink()
        self.fails("NOT CONNECTED", "root", "id")


class Always(Case):
    answers = dict(ASK, LINK="always")

    def global_(self, name):
        return self.android.setting("global." + name)

    def test_moves_to_a_fixed_port(self):
        self.assertEqual(self.ok("_stay"), "ok\n")
        port = self.android.fixed
        self.assertTrue(20000 <= port < 30000)
        self.assertEqual(self.state("serial"), "127.0.0.1:%d" % port)
        self.assertEqual(self.global_("adb_enabled"), "1")
        self.assertEqual(self.global_("adb_wifi_enabled"), "0")             # not needed any more
        self.assertEqual(self.global_("adb_allowed_connection_time"), "0")
        self.android.wireless = False                                       # the phone leaves Wi-Fi
        self.phone.on_wifi = lambda: False
        self.assertIn("also without Wi-Fi", self.ok("status"))
        self.android.devices.clear()                                        # Android closed adb in the background
        self.ok("status")
        self.assertEqual(self.ok("_stay"), "ok\n")                          # again: nothing changes
        self.assertEqual(self.android.fixed, port)

    def test_the_user_approves(self):
        self.android.known_key = False
        self.assertEqual(self.ok("_stay"), "ok\n")
        self.assertEqual(self.android.asked, 1)

    def test_adb_starts_again_on_the_way(self):
        self.android.restarts = True
        self.assertEqual(self.ok("_stay"), "ok\n")
        self.assertEqual(self.ok("_port"), "ours %d\n" % self.android.fixed)
        self.assertEqual(json.loads(self.state("before")), {"adb_enabled": "0", "adb_allowed_connection_time": "null"})

    def test_android_17_keeps_wireless_debugging(self):
        self.android.prop("ro.build.version.sdk", "37")
        self.ok("_stay")
        self.assertEqual(self.global_("adb_wifi_enabled"), "1")

    def test_not_on_an_open_phone(self):
        self.android.prop("ro.adb.secure", "0")
        self.assertEqual(self.run_phone("_stay")[:2], (1, "unsafe\n"))
        self.assertIsNone(self.android.fixed)

    def test_close_when_debugging_was_off(self):
        self.ok("_stay")
        self.calls()
        self.ok("_close")
        self.assertEqual((self.global_("adb_enabled"), self.global_("adb_wifi_enabled")), ("0", "0"))
        self.assertEqual(self.global_("adb_allowed_connection_time"), "")
        self.assertEqual(json.loads(self.state("before")), {})

    def test_close_when_debugging_was_on(self):
        self.android.write("setting/global.adb_enabled", "1")
        self.android.write("setting/global.adb_allowed_connection_time", "777")
        self.ok("_stay")
        self.calls()
        self.ok("_close")
        self.assertIn("usb:", self.calls())
        self.assertIsNone(self.android.fixed)
        self.assertEqual(self.global_("adb_enabled"), "1")
        self.assertEqual(self.global_("adb_allowed_connection_time"), "777")

    def test_on_again_before_the_phone_restarts(self):
        self.ok("_stay")
        port = self.android.fixed
        self.assertEqual(self.ok("_port"), "ours %d\n" % port)
        self.ok("_close")
        self.assertEqual(self.ok("_port"), "")
        self.android.write("setting/global.adb_wifi_enabled", "1")          # the user turns wireless debugging on, and the port is back
        self.assertEqual(self.ok("_stay"), "ok\n")
        self.assertEqual(self.android.fixed, port)
        self.android.wireless = False                                       # the phone leaves Wi-Fi
        self.assertIn("also without Wi-Fi", self.ok("status"))
        self.ok("_close")
        self.assertEqual(self.ok("_port"), "")
        self.assertEqual(self.global_("adb_enabled"), "0")
        self.assertEqual(self.global_("adb_allowed_connection_time"), "")

    def test_a_port_of_the_user_stays(self):
        self.android.write("setting/global.adb_enabled", "1")
        number = fakes.free_port()
        self.android.tcpip(number)          # the user ran "adb tcpip" before
        self.assertEqual(self.ok("_stay"), "ok\n")
        self.assertEqual(self.android.fixed, number)
        self.assertEqual(self.global_("adb_allowed_connection_time"), "")
        self.ok("_close")
        self.assertEqual(self.ok("_port"), "other %d\n" % number)
        self.assertNotIn("usb:", self.calls())

    def test_a_port_of_the_user_without_usb_debugging(self):
        """It would end together with Wi-Fi, so USB debugging is turned on for as long as we need it."""
        number = fakes.free_port()
        self.android.tcpip(number)
        self.assertEqual(self.ok("_stay"), "ok\n")
        self.android.wireless = False
        self.assertIn("also without Wi-Fi", self.ok("status"))
        self.assertEqual(self.ok("_port"), "ours %d\n" % number)
        self.ok("_close")
        self.assertEqual(self.ok("_port"), "")
        self.assertEqual(self.global_("adb_enabled"), "0")

    def test_keeper(self):
        """After a restart of the phone, the helper connects as soon as wireless debugging is on, and moves to a fixed port."""
        self.android.devices.clear()
        self.android.wireless = False
        with self.keeper():
            time.sleep(0.5)
            self.assertIsNone(self.android.fixed)
            self.android.wireless = True
            for _ in range(100):
                if self.global_("adb_wifi_enabled") == "0":
                    break
                time.sleep(0.1)
            self.assertIsNotNone(self.android.fixed)


class Guard(Case):
    """The phone closes Termux, and starts it again."""
    answers = FULL
    DAY = "2026-12-27"

    def pids(self):
        """The guards that run on this pretend phone."""
        found = []
        for p in Path("/proc").glob("[0-9]*"):
            with contextlib.suppress(OSError):
                if ("%s/tmp/tapopus-guard" % self.android.fake).encode() in (p / "cmdline").read_bytes().split(b"\0"):
                    found.append(int(p.name))
        return found

    def wait_until(self, test):
        for _ in range(200):
            if test():
                return
            time.sleep(0.05)
        self.fail("it did not happen. Calls:\n" + self.android.read("calls"))

    def test_starts_termux_again(self):
        self.phone._keep_guard()
        self.assertEqual(self.pids(), [])                           # Claude is not running
        self.phone._state("running", "x")
        before = self.android.fake / "tmp/phone-pilot-guard"
        before.write_text("the number of a guard of version 2.5\n")
        self.phone._keep_guard()
        self.wait_until(lambda: not before.exists())                # so that one ends by itself
        guards = self.pids()
        self.assertEqual(len(guards), 1)
        self.phone._keep_guard()
        self.assertEqual(self.pids(), guards)                       # one is enough
        self.assertIn("guard yes", self.ok("_check"))
        self.calls()
        self.android.front("com.example", locked=True)
        self.android.write("termux-is-closed", "")
        time.sleep(1)
        self.assertNotIn("com.termux/.app", self.calls())           # not while the phone is locked
        self.android.front("com.example")
        self.wait_until(lambda: not (self.android.fake / "termux-is-closed").exists())
        self.assertIn("am start -n com.termux/.app.TermuxActivity", self.calls())
        self.assertEqual(self.pids(), guards)
        self.ok("_end")                                             # Claude was stopped
        self.wait_until(lambda: not self.pids())

    def test_gives_up(self):
        """Something does not let Termux start. Then the guard does not go on forever."""
        self.phone._state("running", "x")
        self.phone._keep_guard()
        for _ in range(3):
            self.android.write("termux-is-closed", "")
            self.wait_until(lambda: not (self.android.fake / "termux-is-closed").exists())
        self.wait_until(lambda: not self.pids())
        self.assertEqual(self.calls().count("TermuxActivity"), 3)

    def test_what_closed_termux(self):
        today = time.strftime("%Y-%m-%d ")
        self.android.exits((today + "00:00:03.721", "OneKeyClean", "com.termux", 400, "13 (OTHER KILLS BY SYSTEM)"),      # nothing ran in it
                           (today + "00:00:02.409", "OneKeyClean", "com.termux", 125, "13 (OTHER KILLS BY SYSTEM)"),
                           (today + "00:00:01.146", "null", "com.termux", 125, "3 (LOW_MEMORY)"),
                           (today + "00:00:01.100", "null", "com.termux", 125, "1 (EXIT_SELF)"),                            # it ended by itself
                           (today + "00:00:01.000", "null", "com.termux:other", 125, "3 (LOW_MEMORY)"),
                           ("2026-01-01 00:00:00.000", "OneKeyClean", "com.termux", 125, "13 (OTHER KILLS BY SYSTEM)"))
        self.assertIn("closed 2 %s_00:00 OneKeyClean\n" % today.strip(), self.ok("_check"))
        self.ok("_closed")
        rows = re.findall("SYSTEM (.*)", self.state("log.txt"))
        self.assertEqual(rows, ["the phone closed Termux at %s00:00:01: low_memory" % today, "the phone closed Termux at %s00:00:02: OneKeyClean" % today])
        self.assertNotIn("notification", self.calls())
        self.android.exits((today + "00:00:04.000", "null", "com.termux", 100, "10 (USER REQUESTED)"),
                           (today + "00:00:02.409", "OneKeyClean", "com.termux", 125, "13 (OTHER KILLS BY SYSTEM)"))
        self.ok("_closed", "--tell")
        self.assertEqual(self.state("log.txt").count("SYSTEM"), 3)              # only the new one
        self.assertIn("הטלפון סגר את Termux בשעה 00:00", self.calls())
        self.android.write("exits", "")
        self.ok("_closed", "--tell")
        self.assertEqual(self.state("log.txt").count("SYSTEM"), 3)

    def test_keeper(self):
        """The helper starts the guard, writes down when the connection is lost, and gives the screen its own timeout back."""
        self.phone._state("running", "x")
        self.phone._state("screen-timeout", "30000")                            # left by a conversation that ended in the middle
        self.android.write("setting/system.screen_off_timeout", "600000")
        with self.keeper():
            self.wait_until(self.pids)
            self.wait_until(lambda: self.android.setting("system.screen_off_timeout") == "30000")
            self.assertNotIn("SYSTEM", self.state("log.txt"))
            self.android.wireless = False
            self.wait_until(lambda: "the connection to the phone was lost" in self.state("log.txt"))
            self.android.wireless = True
            self.wait_until(lambda: "the connection to the phone is back" in self.state("log.txt"))
            self.phone._state("running", "")
            self.ok("_end")
            self.wait_until(lambda: not self.pids())


class Setup(Case):
    """The commands that only the script uses."""

    def test_pair(self):
        self.assertEqual(self.run_phone("_pair", "123456")[0], 0)
        self.assertEqual(self.run_phone("_pair", "000000")[0], 1)
        self.assertIn("adb pair 127.0.0.1:%d 123456" % self.android.wifi_port, self.calls())

    def test_change_and_put_back(self):
        self.ok("_change", "a", "1")
        self.android.write("setting/global.b", "old")
        self.ok("_change", "b", "2")
        self.ok("_change", "b", "3")
        self.assertEqual((self.android.setting("global.a"), self.android.setting("global.b")), ("1", "3"))
        self.ok("_put_back", "a", "b")
        self.assertEqual((self.android.setting("global.a"), self.android.setting("global.b")), ("", "old"))

    def test_rules(self):
        path = self.work / "claude/settings.json"
        self.ok("_rules", str(path))
        rules = json.loads(path.read_text())["permissions"]
        self.assertEqual(rules["deny"], ["Bash(adb *)", "Bash(phone _*)"])
        self.assertEqual(rules["allow"], ["Bash(phone *)"])
        self.assertIn("Bash(phone start *)", rules["ask"])
        self.assertIn("Bash(phone root *)", rules["ask"])
        self.assertIn("Bash(phone allow *)", rules["ask"])
        mine = json.loads(path.read_text())
        mine["permissions"]["allow"].append("Bash(git *)")
        mine["model"] = "x"
        mine["agentPushNotifEnabled"] = False
        path.write_text(json.dumps(mine))
        self.android.choose(**FULL)
        self.ok("_rules", str(path))
        new = json.loads(path.read_text())
        self.assertEqual(new["permissions"]["ask"], [])
        self.assertEqual(sorted(new["permissions"]["allow"]), ["Bash(git *)", "Bash(phone *)"])
        self.assertEqual((new["model"], new["agentPushNotifEnabled"], new["inputNeededNotifEnabled"]), ("x", False, True))
        path.write_text("{broken")
        self.ok("_rules", str(path))
        self.assertEqual(path.with_name("settings.json.broken").read_text(), "{broken")

    def test_check(self):
        out = self.ok("_check")
        self.assertEqual(out, "connect yes\ntap yes\nread yes\npicture yes\ntype yes\nbattery no\n")
        self.android.write("no-taps", "")
        self.assertIn("tap no", self.ok("_check"))
        self.android.wireless = False
        self.assertEqual(self.ok("_check"), "connect no\n")

    def test_open_url(self):
        self.ok("_open_url", "https://claude.ai/x?a=1&b=2")
        self.assertIn("-d https://claude.ai/x?a=1&b=2 -p com.android.chrome", self.calls())

    def test_shell(self):
        self.assertEqual(self.run_phone("_shell", "echo a; exit 4")[:2], (4, "a\n"))


if __name__ == "__main__":
    unittest.main()
