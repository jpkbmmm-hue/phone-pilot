"""Runs phone.py for the tests of the script, without ever looking at the real ports or network of this computer."""
import importlib.util, os, sys, time

if sys.argv[1] == "-c":
    sys.exit(0 if os.path.exists(os.environ["PREFIX"] + "/bin/pillow") else 1)
fake = os.environ["FAKE"]
spec = importlib.util.spec_from_file_location("phone", sys.argv[1])
phone = importlib.util.module_from_spec(spec)
spec.loader.exec_module(phone)
phone.open_ports = lambda: iter([int(p) for p in open(fake + "/ports").read().split()])
phone.on_wifi = lambda: not os.path.exists(fake + "/no-wifi")
phone._online = lambda: not os.path.exists(fake + "/no-internet")
if os.path.exists(fake + "/quick-keeper"):      # the helper looks after the connection and the guard every second
    sleep = time.sleep
    time.sleep = lambda seconds: sleep(1 if seconds == 30 else seconds)
sys.argv = ["phone", *sys.argv[2:]]
with open(fake + "/phone-calls", "a") as f:
    f.write(" ".join(sys.argv) + "\n")
phone.main()
