import subprocess
print(subprocess.run("ps -eo pid,etimes,args | grep -E '[r]ustc|[c]argo|/content/fed|[r]apxep' | cut -c1-110 | head; echo ---; tail -n 2 /content/fed/build.log", shell=True, capture_output=True, text=True).stdout)
