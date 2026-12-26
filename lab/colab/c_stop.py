import subprocess
print(subprocess.run("pkill -f 'cargo build --release --locked --features simd'; sleep 2; ps -ef | grep -E 'rustc|cargo|rapxep' | grep -v grep | cut -c1-120; tail -2 /content/fed/build.log", shell=True, capture_output=True, text=True).stdout)
