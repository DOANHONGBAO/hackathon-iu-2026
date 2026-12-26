import json,subprocess,sys
from shapely.geometry import Polygon
for f in sys.argv[1:]:
    d=json.loads(subprocess.run(['D:/NCKH/HACKATHON-IU-2026/v4/target/release/rapxep.exe',f,'--mode','info','--out','work/v4/i.json'],capture_output=True,text=True).stdout.strip().splitlines()[-1]); a=b=c=0
    for p in d:
        P=Polygon(p['orig']); q=p['qty']; a+=P.area*q; b+=P.buffer(.5025,join_style=2).area*q; c+=Polygon(p['cd']).area*q
    print(f.split('/')[-1],'verts',sum(len(p['orig']) for p in d),'->',sum(len(p['cd']) for p in d),f'gap offset +{100*(b-a)/a:.2f}%  simplification extra +{100*(c-b)/a:.2f}%')
