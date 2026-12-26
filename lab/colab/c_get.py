import subprocess, base64, os
print(subprocess.run("tail -3 /content/fed/build.log; ls -la /content/fed/target/release/rapxep", shell=True, capture_output=True, text=True).stdout)
if os.path.exists("/content/fed/target/release/rapxep") and "done" in open("/content/fed/build.log").read():
    subprocess.run("cp /content/fed/target/release/rapxep /content/fed/rapxep; strip /content/fed/rapxep; cd /content/fed; xz -9 -k -f rapxep; ldd rapxep; sha256sum rapxep", shell=True)
    print(subprocess.run("cd /content/fed; ldd rapxep; sha256sum rapxep", shell=True, capture_output=True, text=True).stdout)
    print("B64[" + base64.b64encode(open("/content/fed/rapxep.xz","rb").read()).decode() + "]")
