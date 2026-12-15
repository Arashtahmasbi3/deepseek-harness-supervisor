import subprocess, sys, time
ps = []
for _ in range(63):
    ps.append(subprocess.Popen(["ping", "-n", "20", "127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
time.sleep(2)
try:
    extra = subprocess.Popen(["ping", "-n", "20", "127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("EXTRA_ALLOWED")
    extra.terminate()
except OSError as exc:
    print("EXTRA_BLOCKED", getattr(exc, "winerror", None))
for proc in ps:
    proc.terminate()
