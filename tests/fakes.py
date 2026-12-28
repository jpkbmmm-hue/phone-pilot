"""A pretend phone for the tests: an adb server, adb's own port on the phone, and Android's commands.

Nothing here touches a real phone, so the tests run on any computer with Linux, bash and Python (with Pillow).
"""
import contextlib, os, re, select, shutil, signal, socket, struct, subprocess, sys, threading, time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SCRIPT = TESTS.parent / "phone-pilot.sh"
for script in TESTS.glob("*.sh"):
    if not os.access(script, os.X_OK):      # files that were uploaded on GitHub's website come without this
        script.chmod(0o755)
COMMANDS = "getprop dumpsys wm settings input uiautomator screencap am svc pm content device_config app_process cmd sleep pidof id locksettings".split()

WINDOW = """  Display: mDisplayId=0 (organized)
    init=1080x2400 440dpi mMinSizeOfResizeableTaskDp=220 cur=1080x2400 app=1080x2400 rng=1080x1008-2400x2328
    mCurrentFocus=Window{4a1b2c3 u0 %s}
    mFocusedApp=ActivityRecord{8d7e6f5 u0 %s/.Main t120}
    mShowingLockscreen=%s
"""
ACTIVITY = """    ResumedActivity: ActivityRecord{8d7e6f5 u0 %s/.Main t120}
  KeyguardController:
    mKeyguardShowing=%s
"""
POLICY = """    KeyguardServiceDelegate
      showing=%s
      showingAndNotOccluded=%s
      occluded=false
      secure=%s
"""
EXIT = """        ApplicationExitInfo #%d:
          timestamp=%s pid=7781 realUid=10380 packageUid=10380 definingUid=10380 user=0
          process=%s reason=%s subreason=0 (UNKNOWN) status=0
          importance=%d pss=48MB rss=142MB description=%s state=empty trace=null
"""
UI = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation="0">
<node index="0" text="" resource-id="" class="android.widget.FrameLayout" package="%s" content-desc="" clickable="false" enabled="true" password="false" bounds="[0,0][1080,2400]">
%s</node></hierarchy>"""


def node(text="", box=(0, 0, 100, 100), kind="TextView", click=False, desc="", name="", inside="", **flags):
    return ('<node text="%s" resource-id="%s" class="android.widget.%s" package="com.example" content-desc="%s" clickable="%s" '
            'enabled="true" %s bounds="[%d,%d][%d,%d]">%s</node>\n') % (
        text, name and "com.example:id/" + name, kind, desc, str(click).lower(),
        " ".join('%s="%s"' % f for f in flags.items()), *box, inside)


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


def recv(s, n):
    data = b""
    while len(data) < n:
        part = s.recv(n - len(data))
        if not part:
            raise EOFError
        data += part
    return data


class Phone:
    def __init__(self, root):
        self.root = Path(root)
        self.termux, self.fake, self.bin = self.root / "files", self.root / "android", self.root / "android/bin"
        self.state = self.termux / "home/.phone-pilot"
        for d in (self.termux / "usr/bin", self.state, self.fake / "prop", self.fake / "setting", self.fake / "tmp", self.bin):
            d.mkdir(parents=True)
        for c in COMMANDS:
            (self.bin / c).symlink_to(TESTS / "android.sh")
        self.devices, self.known_key, self.asked = {}, True, 0
        self.adb_port = self._listen(self._server)      # the adb server that runs in Termux
        self.wifi_port = self._listen(self._adbd)       # wireless debugging on the phone
        self.fixed = None                               # "adb tcpip"
        self.wireless = True
        self.restarts, self.down_until = False, 0       # does adb start again when USB debugging is turned on?
        for name, value in {"persist.sys.locale": "he-IL", "ro.build.version.sdk": "35", "ro.adb.secure": "1", "ro.product.model": "Test Phone",
                            "ro.build.version.release": "15", "ro.build.version.security_patch": "2026-10-01",
                            "ro.product.manufacturer": "Test"}.items():
            self.prop(name, value)
        self.write("size", "1080x2400")
        self.write("whitelist", "system-excidle,com.android.shell,2000\n")
        self.write("packages", "package:com.android.chrome\npackage:com.termux\n")
        self.write("scrcpy-version", "5.2")
        self.write("contacts", "")
        self.write("calls", "")
        self.write("setting/system.screen_off_timeout", "30000")
        self.write("setting/global.device_name", "Galaxy Test")
        self.write("setting/global.adb_enabled", "0")
        self.write("setting/global.adb_wifi_enabled", "1")
        (self.state / "scrcpy-server").write_bytes(b"server")
        (self.state / "scrcpy-version").write_text("5.2")
        self.front("com.example")
        self.sleep(1000)
        self.ui(node("שלום", (100, 200, 500, 300)))
        self.picture()
        adb = self.termux / "usr/bin/adb"
        adb.write_text('#!/bin/sh\necho "adb $*" >>"%s/calls"\ncase "$1 $3" in "pair 123456") echo "Successfully paired to $2";; pair*) echo Failed;; esac\n' % self.fake)
        adb.chmod(0o755)
        self.env = {"PATH": "%s:/usr/bin:/bin" % self.bin, "HOME": str(self.termux / "home"), "FAKE": str(self.fake),
                    "FAKE_TESTS": str(TESTS), "LANG": "C.UTF-8", "ANDROID_ADB_SERVER_PORT": str(self.adb_port),
                    "PILOT_STATE": str(self.state), "PILOT_TERMUX": str(self.termux), "TERM": "xterm"}

    # ---- what the tests set and read

    def write(self, name, text):
        (self.fake / name).write_text(text, encoding="utf-8")

    def read(self, name):
        try:
            return (self.fake / name).read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def prop(self, name, value):
        self.write("prop/" + name, value + "\n")

    def setting(self, name):
        return self.read("setting/" + name).strip()

    def front(self, app, locked=False, code=True):
        """Which app is in front? With locked: the lock shows on top of it, and has a code or not."""
        self.app = app
        yes = str(locked).lower()
        self.write("window", WINDOW % ("NotificationShade" if locked else app + "/.Main", app, yes))
        self.write("activity", ACTIVITY % (app, yes))
        self.write("policy", POLICY % (yes, yes, str(code).lower()))

    def lock(self, code="2580", kind="PIN", app="com.example"):
        """The phone is locked with this code, and its screen is off. A pattern is written in digits, with 1 at the top left."""
        self.write("lock-code", code)
        self.write("lock-kind", kind)
        self.front(app, locked=True)
        self.sleep(1000, awake=False)
        for name in ("asks-for-code", "entered"):
            (self.fake / name).unlink(missing_ok=True)

    def locked(self):
        return "mShowingLockscreen=true" in self.read("window")

    def sleep(self, when, awake=True, reason="power_button"):
        """When the screen last went off, why, and whether it is on now."""
        self.write("power", "  mWakefulness=%s\n  mLastSleepTime=%d (1234 ms ago)\n  mLastSleepReason=%s\n" % ("Awake" if awake else "Asleep", when, reason))

    def exits(self, *rows):
        """What Android remembers about programs that ended: (time, description, process, importance, reason), the newest first."""
        self.write("exits", "  package: com.termux\n" + "".join(EXIT % (n, when, process, reason, weight, why)
                   for n, (when, why, process, weight, reason) in enumerate(rows)))

    def ui(self, *nodes, file="ui.xml", package="com.example"):
        self.write(file, UI % (package, "".join(nodes)))

    def picture(self, size=(1080, 2400)):
        from PIL import Image
        Image.new("RGB", size, "white").save(self.fake / "screen.png")

    def calls(self, clear=True):
        text = self.read("calls")
        if clear:
            self.write("calls", "")
        return text

    def choose(self, **answers):
        (self.state / "settings").write_text("".join("%s=%s\n" % a for a in answers.items()))

    def attach(self):
        """As if adb is connected already."""
        name = "127.0.0.1:%d" % self.wifi_port
        self.devices[name] = "device"
        (self.state / "serial").write_text(name)

    def close(self):
        self.closed = True
        for t in self.threads:
            t.join()

    # ---- the network side

    closed = False
    threads = ()

    def _listen(self, handler, port=0):
        listener = socket.create_server(("127.0.0.1", port))

        def loop():
            with listener:          # closed by the same thread that uses it, or it could go on with the number of another socket
                while not self.closed:
                    if select.select([listener], [], [], 0.1)[0]:
                        threading.Thread(target=self._quiet, args=(handler, listener.accept()[0]), daemon=True).start()
        self.threads = [*self.threads, threading.Thread(target=loop, daemon=True)]
        self.threads[-1].start()
        return listener.getsockname()[1]

    @staticmethod
    def _quiet(handler, conn):
        with conn, contextlib.suppress(OSError, EOFError):
            handler(conn)
            conn.shutdown(socket.SHUT_WR)       # and what still arrives is read, or the other side would lose the end of the answer
            conn.settimeout(2)
            while conn.recv(65536):
                pass

    def _adbd(self, conn):
        """adb's port on the phone itself. Answers a hello, if this port is on now."""
        port = conn.getsockname()[1]
        if self._listens(port):
            recv(conn, 31)
            conn.sendall(b"STLS" if port == self.wifi_port else b"AUTH")

    def _listens(self, port):
        """A fixed port keeps its number while adb is off, and is back as soon as any kind of debugging is on."""
        wifi = self.wireless and self.setting("global.adb_wifi_enabled") == "1"
        return port and time.time() > self.down_until and (port == self.wifi_port and wifi or port == self.fixed and (wifi or self.setting("global.adb_enabled") == "1"))

    def _server(self, conn):
        device = None
        while True:
            service = recv(conn, int(recv(conn, 4), 16)).decode()
            if service.startswith("host:transport:"):
                device = service[15:]
                if self.devices.get(device) != "device":
                    return self._fail(conn, "device '%s' not found" % device)
                conn.sendall(b"OKAY")
            elif service.startswith("host:"):
                conn.sendall(b"OKAY")
                answer = self._host(service[5:]).encode()
                return conn.sendall(b"%04x" % len(answer) + answer)
            elif service.startswith("shell,v2,raw:"):
                conn.sendall(b"OKAY")
                if self.restarts and service.endswith("put global adb_enabled 1"):
                    self.restart()
                    return
                return self._shell(conn, service[13:])
            elif service.startswith("localabstract:"):
                with socket.socket(socket.AF_UNIX) as there:
                    try:
                        there.connect("\0" + service[14:])
                    except OSError:
                        return self._fail(conn, "closed")
                    conn.sendall(b"OKAY")
                    return self._join(conn, there)
            elif service.startswith("tcpip:"):
                conn.sendall(b"OKAY")
                self.tcpip(int(service[6:]))
                return conn.sendall(b"restarting in TCP mode port: " + service[6:].encode())
            elif service == "usb:":
                conn.sendall(b"OKAY")
                self.write("calls", self.read("calls") + "usb:\n")
                self.prop("service.adb.tcp.port", "0")
                self.fixed = None
                self.devices.clear()
                return conn.sendall(b"restarting in USB mode")
            else:
                return self._fail(conn, "unknown service " + service)

    def restart(self):
        """Android starts adb again, so the connection breaks, and wireless debugging comes back on another port."""
        self.write("setting/global.adb_enabled", "1")
        self.down_until = time.time() + 2
        self.devices.clear()
        self.wifi_port = self._listen(self._adbd)

    def tcpip(self, port):
        self.devices.clear()
        self.prop("service.adb.tcp.port", str(port))
        self.fixed = port
        self._listen(self._adbd, port)

    @staticmethod
    def _fail(conn, text):
        conn.sendall(b"FAIL%04x" % len(text) + text.encode())

    def _host(self, what):
        if what == "version":
            return "0029"
        if what == "devices":
            for name in list(self.devices):       # debugging that was turned off takes its connection along
                if not self._listens(int(name.rsplit(":", 1)[1])):
                    del self.devices[name]
            return "".join("%s\t%s\n" % d for d in self.devices.items())
        if what.startswith("connect:"):
            name = what[8:]
            port = int(name.rsplit(":", 1)[1])
            if not self._listens(port):
                return "failed to connect to " + name
            if port == self.wifi_port:
                self.devices[name] = "device"
            else:
                if self.known_key:
                    self.devices[name] = "device"
                else:           # the phone asks the user, and the user approves after a moment
                    self.devices[name] = "unauthorized"
                    self.asked += 1
                    threading.Timer(1.5, lambda: self.devices.update({name: "device"})).start()
                    return "failed to authenticate to " + name
            return "connected to " + name
        if what.startswith("disconnect:"):
            self.devices.pop(what[11:], None)
            return "disconnected " + what[11:]
        return ""

    def _shell(self, conn, cmd):
        """adb's shell protocol, around a normal shell where the names of Android's folders are replaced."""
        p = subprocess.Popen(["sh", "-c", cmd.replace("/data/local/tmp", str(self.fake / "tmp"))], env=self.env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        kinds = {p.stdout: 1, p.stderr: 2}
        try:
            while kinds:
                for f in select.select([conn, *kinds], [], [])[0]:
                    if f is conn:
                        kind, size = struct.unpack("<BI", recv(conn, 5))
                        data = recv(conn, size)
                        with contextlib.suppress(OSError, ValueError):
                            if kind == 0:
                                p.stdin.write(data)
                                p.stdin.flush()
                            elif kind == 4:
                                p.stdin.close()
                    else:
                        data = os.read(f.fileno(), 65536)
                        if data:
                            conn.sendall(struct.pack("<BI", kinds[f], len(data)) + data)
                        else:
                            del kinds[f]
            conn.sendall(struct.pack("<BIB", 3, 1, p.wait() & 255))
        finally:
            if p.poll() is None:        # the caller is gone, and then adb ends the command
                with contextlib.suppress(OSError):
                    os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            for f in (p.stdin, p.stdout, p.stderr):
                with contextlib.suppress(OSError):
                    f.close()

    @staticmethod
    def _join(a, b):
        while True:
            for s in select.select([a, b], [], [])[0]:
                data = s.recv(65536)
                if not data:
                    return
                (b if s is a else a).sendall(data)


def phone_py(where):
    """Take phone.py out of the script, the way the script itself writes it."""
    text = SCRIPT.read_text(encoding="utf-8")
    code = re.search(r"<<'PHONE_PY'\n(.*?)\nPHONE_PY\n", text, re.S).group(1)
    path = Path(where) / "phone.py"
    path.write_text(code + "\n", encoding="utf-8")
    return path
