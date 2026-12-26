import json,glob,re,sys
sys.path.insert(0,'D:/NCKH/HACKATHON-IU-2026/bench'); from validate import check
D='D:/NCKH/HACKATHON-IU-2026/'
for t in sorted(glob.glob(D+'agents/weak3/et/*.txt')):
    s=open(t,errors='ignore').read()
    if '"ok":true' not in s: continue
    r=json.loads(s[s.rindex('{"dens"'):].splitlines()[0]); I=json.load(open(D+'data/extracted/ITHackathon-main/train/'+r['file'])); I['L']=r['l']
    c=check(I,json.load(open(t[:-3]+'json'))); print(t.split('/')[-1].split('\\')[-1],'needed',r['n'],{k:c[k] for k in('valid','n','mingap','errors')})
