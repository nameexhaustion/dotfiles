"""Exercise the device half of adb-sysmon offline."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile

source = Path(__file__).resolve().parents[1].joinpath("adb-sysmon").read_text()
remote = source.split("$(cat <<'EOF'\n", 1)[1].split("\nEOF\n", 1)[0]
start = remote.index("( exec < /dev/null")
end = remote.index("WD=$!", start)
# The harness owns the timeout. Keep cleanup's kill target invalid.
remote = remote[:start] + "WD=invalid\n" + remote[end + len("WD=$!"):]
remote = remote.replace('split($0, p, "/")', 'sub("^" ENVIRON["FIX"], ""); split($0, p, "/")')
remote = remote.replace("/proc/", "$FIX/proc/").replace("/sys/", "$FIX/sys/")
# Single-quoted awk programs also need literal fixture paths.
fixtures = """
T=$FIX/state ID=test DEX=none COLS=100 COLOR=0 SERIAL=fixture
service() { echo '0x00000000: 00000000 00000000 00000001 000f4240 00000000'; }
dumpsys() { if [ "$1" = battery ]; then echo '  status: 2'; fi; }
getprop() { echo fixture; }
settings() { echo fixture; }
top() { :; }
df() { :; }
ps() { :; }
"""


def run(*, blocked=False):
    with subprocess.Popen(["bash", "-c", fixtures + remote.replace("$FIX/", str(root) + "/")],
                          cwd=root, env={"FIX": str(root), "PATH": "/usr/bin:/bin"},
                          start_new_session=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        try:
            out, err = proc.communicate(timeout=5)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if blocked:
            assert proc.returncode != 0 and err.strip() and not out.strip(), (out, err)
            return
        assert proc.returncode == 0, (out, err)
        return out


with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
    root = Path(tmp).resolve()
    policy = root / "sys/devices/system/cpu/cpufreq/policy0"
    policy.mkdir(parents=True)
    for name, value in dict(related_cpus=0, scaling_cur_freq=1000000,
                            cpuinfo_max_freq=2000000).items():
        (policy / name).write_text(f"{value}\n")
    cpu = root / "proc"
    (cpu / "net").mkdir(parents=True)
    (cpu / "meminfo").touch()
    (cpu / "loadavg").write_text("0 0 0 1/1 1\n")
    for tick in (1, 2):
        (cpu / "stat").write_text(f"cpu0 {100 * tick} 0 0 900 0 0 0 0\n")
        (cpu / "uptime").write_text(f"{tick} 0\n")
        (cpu / "net/dev").write_text(f" wlan0: {1024*tick} 0 0 0 0 0 0 0 {2048*tick}\n")
        output = run()
        assert ("possible throttling" in output) == (tick == 2), output
        assert "1000 mA" in output, output
    assert "wlan0 1/2" in output, output

    state = root / "state/state.test"
    (cpu / "stat").write_text("")
    assert "1000 mA" in run()
    assert not (state / "stat").read_text()
    (cpu / "stat").unlink()
    (cpu / "net/dev").unlink()
    partial = run()
    assert "1000 mA" in partial and "possible throttling" not in partial, partial
    assert not (state / "net").read_text()

    state.rename(root / "saved")
    state.touch()
    run(blocked=True)
