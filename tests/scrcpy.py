"""A pretend scrcpy server: speaks its control protocol, and writes down what it was asked."""
import os, socket, struct, sys

fake = os.environ["FAKE"]
opts = dict(a.split("=", 1) for a in sys.argv[2:])
assert sys.argv[1] == open(fake + "/scrcpy-version").read().strip(), "the server and the client must have the same version"


def say(text):
    with open(fake + "/calls", "a", encoding="utf-8") as f:
        f.write(text + "\n")


if opts.get("list_apps") == "true":
    print("[server] INFO: List of apps:\n * הגדרות                       com.android.settings\n - WhatsApp                      com.whatsapp\n"
          " - וואטסאפ עסקי                  com.whatsapp.w4b\n - PayPal                        com.paypal.android.p2pmobile\n - Waze                          com.waze")
    sys.exit()

name = "\0scrcpy_" + opts["scid"]
if opts["tunnel_forward"] == "true":
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(name)
        listener.listen(1)
        listener.settimeout(20)
        s = listener.accept()[0]
    s.sendall(b"\0")
else:
    s = socket.socket(socket.AF_UNIX)
    s.connect(name)
s.settimeout(20)


def need(n):
    data = b""
    while len(data) < n:
        part = s.recv(n - len(data))
        if not part:
            sys.exit()
        data += part
    return data


while True:
    kind = need(1)[0]
    if kind == 9:
        sequence, paste, size = struct.unpack(">QBI", need(13))
        text = need(size).decode()
        with open(fake + "/clipboard", "w", encoding="utf-8") as f:
            f.write(text)
        say("clipboard paste=%d %s" % (paste, text))
        s.sendall(struct.pack(">BQ", 1, sequence))
    elif kind == 8:
        need(1)
        if os.path.exists(fake + "/clipboard"):
            data = open(fake + "/clipboard", encoding="utf-8").read().encode()
            s.sendall(struct.pack(">BI", 0, len(data)) + data)
    elif kind == 2:
        action, finger, x, y, w, h, pressure, button, buttons = struct.unpack(">BqiiHHHII", need(31))
        say("touch %d finger=%d %d,%d of %dx%d pressure=%d" % (action, finger, x, y, w, h, pressure))
    else:
        say("scrcpy got an unknown message %d" % kind)
        sys.exit(1)
