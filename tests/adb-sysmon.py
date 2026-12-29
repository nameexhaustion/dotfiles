"""Run the device awk programs against offline snapshots."""
from pathlib import Path
import os
os.environ["LC_ALL"] = "C"
import subprocess
import tempfile

source = Path("adb-sysmon").read_text()
lib = source.split("export COLS LIB='", 1)[1].split("\n  '", 1)[0]

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)

    def run(program, data="", files=(), **variables):
        args = ["awk"]
        for key, value in variables.items():
            args.extend(["-v", f"{key}={value}"])
        return subprocess.check_output([*args, program, *files], cwd=root, input=data, text=True)

    parcel = source.split("i32 2 2>/dev/null | awk '")[1].split("' > cur")[0]
    assert run(parcel, "0x00000000: 00000000 00000000 00000001 ffffffed\n0x00000010: ffffffff\n") == "-19\n"
    power = lib + source.split(' -v cv=')[1].split('"$LIB"\'',1)[1].split("}' || return")[0] + "}"
    def sample(raw, charge, maker="Honor", plug="true", status=2):
        data = f"  level: 1\n  Charge counter: {charge}\n  USB powered: {plug}\n  status: {status}\n  voltage: 4000\n"
        result = run(power, data, cur=raw, state="power", ua="ua", inv="inv", now=10, maker=maker, serviceCur=1)
        (root / "power.new").replace(root / "power")
        return result

    assert "+762 mA" in sample(762, 99000, status=5)
    assert "+2 mA" in sample(2343, 99000, "Samsung", status=4)
    sample(-600, 99000)
    assert "+600 mA" in sample(-600, 99100)
    assert "-100 mA" in sample(100000, 99000, plug="false", status=3)
    assert "99 of 9900" in sample(100000, 99000, plug="false", status=3)

    thermal = source.split("throttle=$(awk '")[1].split("' th)")[0]
    data = """Current temperatures from HAL:
Temperature{mValue=40, mType=3, mName=skin, mStatus=1}
Temperature static thresholds from HAL:
TemperatureThreshold{mType=3, mName=skin, mHotThrottlingThresholds=[38, 41], mColdThrottlingThresholds=[NaN, NaN]}
"""
    assert "skin" not in run(thermal, data.replace("40", "-40").split("Temperature static")[0])
    assert "skin" not in run(thermal, data)
    assert "skin" in run(thermal, data.replace("41", "40"))

    cpu = lib + source.split('st=$S/stat "$LIB"\'')[1].split("' freq park")[0]
    (root / "park").touch()
    (root / "stat").write_text("cpu0 110 10\n")
    def clock(gap, cap=0, busy=90):
        fields = dict(related_cpus=0, scaling_cur_freq=2000000-gap, cpuinfo_max_freq=2000000, scaling_max_freq=cap)
        (root / "freq").write_text("".join(f"/sys/devices/system/cpu/cpufreq/policy0/{k}:{v}\n" for k,v in fields.items()))
        (root / "ticks").write_text(f"cpu0 {100+busy} 0 0 {110-busy} 0 0 0 0 999 999\n")
        return run(cpu, files=["freq","park","ticks"], st="stat")
    assert "possible throttling" in clock(300000)
    assert "possible throttling" not in clock(299999)
    assert "possible throttling" not in clock(300000, busy=89)
    assert "possible throttling" not in clock(300000, 2000000)
    assert "capped at" in clock(317000, 1700000)
    assert "capped at" not in clock(317001, 1700000)

    (root / "stat").write_text("cpu1 110 10\n")
    assert "possible throttling" not in clock(300000)
    (root / "stat").write_text("")
    assert "possible throttling" not in clock(300000)
    net = lib + source.split('st=$S/net "$LIB"\'')[1].split("' net")[0]
    (root / "net").write_text("tx0 0 1 1\nreset0 100 2 1\n")
    rates = run(net, "tx0: 0 0 0 0 0 0 0 0 100\nreset0: 1 0 0 0 0 0 0 0 100\n", st="net")
    assert "tx0" in rates and "reset0" not in rates


    data = data.replace("Temperature{", "  Temperature{mValue=32, mType=3, mName=ok, mStatus=0}\n  Temperature{")
    assert "skin" in run(thermal, data.replace("41", "40"))
    assert "skin" in run(thermal, data.replace("41", "NaN").replace("NaN, NaN", "NaN, 40"))
    assert "unknown" in run(power, "", state="power", ua="ua", inv="inv", cur=-2147483648)
    assert "current unavailable" in run(power, "", state="power", ua="ua", inv="inv", cur=-2147483648)

    disk = lib + source.split('file=$S/disk')[1].split('"$LIB"\'')[1].split("' diskstats vmstat")[0]
    disk = disk.replace("/proc/uptime", "uptime")
    (root / "uptime").write_text("10.00 0\n")
    (root / "space").write_text("/dev/block/dm-0 1048576 50 1048526 1% /data\n")
    (root / "diskstats").write_text("253 0 dm-0 1 0 40 0 1 0 80 0\n")
    (root / "vmstat").write_text("pgpgin 200\npgpgout 400\n")
    def disk_sample(old, dev="253:0"):
        (root / "disk").write_text(old)
        return run(disk, files=["diskstats", "vmstat"], dev=dev, file="disk", boot="abc")
    assert "10/20" in disk_sample("253:0 abc 9 10 20")
    for old in ("", "vm abc 9 10 20", "253:0 xyz 9 10 20", "253:0 abc 9 21 20"):
        assert "KiB/s" not in disk_sample(old)
    assert "device-wide" in disk_sample("vm abc 9 10 20", "")
    assert "190/380" in disk_sample("vm abc 9 10 20", "")

    ranks = source.split("# --- TOP:")[1].split("awk '")[1].split("' topmem")[0]
    rows = "".join(f"{i} {i}.5 10M name {i}\n" for i in range(1, 11))
    assert run(ranks, rows).splitlines() == rows.splitlines()[::-1][:8]
    assert (root / "topmem.8").read_text().splitlines() == rows.splitlines()[:8]

    zeros = "".join(f"{i} 0.0 1M idle {i}\n" for i in range(10))
    assert run(ranks, zeros).splitlines() == zeros.splitlines()[:8]
    assert "unknown" in run(power, "", state="power", ua="ua", inv="inv", cur=0).split("Charger")[1]
    os.environ.update(W="[warn]", A="[alarm]", N="[/]")
    memory = lib + source.split(' -v cpus=')[1].split('"$LIB"\'')[1].split("' slab /proc/meminfo")[0]
    def pressure(avail, swap):
        return run(memory, f"MemTotal: 10000\nMemAvailable: {avail}\nSwapTotal: 10000\nSwapFree: {swap}\n")
    assert "[alarm]" in pressure(999, 999)
    assert "[alarm]" not in pressure(1000, 999)
    assert "[warn]" in pressure(1000, 1999)
    assert "[warn]" not in pressure(1000, 2000)
    assert "swap" not in run(memory, "MemTotal: 10000\nMemAvailable: 1000\n")

    missing = run(memory, "MemTotal: 10000\nSwapTotal: 10000\nSwapFree: 1\n")
    assert "unknown" in missing and "[alarm]" not in missing
    assert "swap" not in run(memory, "MemTotal: 10000\nMemAvailable: 100\nSwapTotal: 10000\n")

    zones = lib + source.split('throttle="$throttle" "$LIB"\'')[1].split("' - trips th")[0]
    (root / "th").touch()
    (root / "trips").write_text("/sys/class/thermal/thermal_zone0/trip:60000:active\n/sys/class/thermal/thermal_zone0/trip:80000:passive\n")
    (root / "temps").write_text("/sys/class/thermal/thermal_zone0/type:pm1_tz\n/sys/class/thermal/thermal_zone0/temp:65000\n/sys/class/thermal/thermal_zone1/type:battery\n/sys/class/thermal/thermal_zone1/temp:43000\n")
    heat = run(zones, files=["temps","trips","th"], FS=":", throttle="moderate")
    assert "[warn]65" in heat and "[warn]43" in heat and "[warn]moderate" in heat, heat

    (root / "temps").write_text("")
    (root / "trips").write_text("")
    (root / "th").write_text("""  Current temperatures from HAL:
    Temperature{mValue=NaN, mType=0, mName=bad, mStatus=0}
    Temperature{mValue=-273, mType=0, mName=missing, mStatus=0}
    Temperature{mValue=66, mType=0, mName=good, mStatus=0}
    TemperatureThreshold{mValue=99, mType=0, mName=limit}
    Temperature{mValue=88, mType=0, mName=late, mStatus=0}
""")
    hal = run(zones, files=["temps","trips","th"], FS=":", throttle="moderate (skin)")
    assert "-273" not in hal, hal
    assert "[warn]moderate (skin)" in hal and "66" in hal and "99" not in hal and "88" not in hal, hal
    assert "[alarm]severe" in run(zones, files=["th"], FS=":", throttle="severe (skin)")
    gpu = lib + source.split('st=$S/gpu "$LIB"\'')[1].split("' pkgs kgsl gmem gwork")[0]
    for name in ["pkgs", "gmem", "gwork", "gpu.new"]:
        (root / name).touch()
    (root / "gpu").write_text("t 10\n100 200\n")
    (root / "kgsl").write_text("30 100\n")
    assert "30%" in run(gpu, files=["pkgs", "kgsl", "gmem", "gwork"], st="gpu")
    assert (root / "gpu.new").read_text() == ""

    fake = root / "adb"
    fake.write_text("""#!/bin/bash
case $1 in
  devices) exit 124 ;;
  push) exit 124 ;;
  shell)
    [[ $3 == mkdir* ]] && exit 0
    echo "${#3}" >> sizes
    bash -n <<< "$3" || exit 10
    [[ $3 == *'DEX=none;'* ]] || exit 3
    echo recovered ;;
esac
""")
    fake.chmod(0o755)
    (root / "sysmon-pw.dex").touch()
    monitor = root / "adb-sysmon"
    monitor.write_text(source)
    env = dict(os.environ, PATH=f"{root}:" + os.environ["PATH"], ANDROID_SERIAL="offline", COLUMNS="80")
    result = subprocess.run(["bash", str(monitor)], cwd=root, env=env, text=True, capture_output=True)
    assert result.stdout.strip() == "recovered", result.stderr
    assert "timed out" in result.stderr
    env.pop("ANDROID_SERIAL")
    listing = subprocess.run(["bash", str(monitor)], cwd=root, env=env, text=True, capture_output=True)
    assert listing.returncode == 124 and "adb devices timed out" in listing.stderr, listing
    sizes = (root / "sizes").read_text().splitlines()
    assert len(sizes) == 2 and max(map(int, sizes)) < 65536
    print("snapshot bytes", sizes[0])

print("monitor fixtures passed")
