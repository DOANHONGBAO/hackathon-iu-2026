import subprocess
print(subprocess.run("nproc; ls /content; ls ~/.cargo/bin 2>/dev/null; grep -o -m1 avx2 /proc/cpuinfo; [ -x ~/.cargo/bin/cargo ] || (curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain nightly-2026-12-16 2>&1 | tail -2); ~/.cargo/bin/cargo --version", shell=True, capture_output=True, text=True).stdout)
