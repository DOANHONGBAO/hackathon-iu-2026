import subprocess,time,sys
for r in range(40):
    time.sleep(300)
    o=subprocess.run([sys.executable,'cx.py'],input='import subprocess\nprint(subprocess.run("cat /content/spade_r/results_colab.jsonl; tail -2 /content/spade_r/run.log", shell=True, capture_output=True, text=True).stdout)',capture_output=True,text=True).stdout
    L=[l for l in o.splitlines() if l.startswith('set_')]
    if L: open('colab_r.txt','w').write('\n'.join(L)+'\n')
    print(time.strftime('%H:%M'),len(L),o[-150:] if not L else '',flush=True)
    if len(L)>=40: break
