import sys; sys.path.insert(0,'D:/NCKH/HACKATHON-IU-2026/agents/weak3')
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): from fs import *
for pre,s in (('F','3'),('R','1')):
    d=[]
    for f in sorted({re.search(r'-(\d{6})',x)[1] for x in glob.glob(D+pre+'N-0*.txt')}):
        b,n=rd(D+pre+f'B-{f}-{s}.txt'),rd(D+pre+f'N-{f}-{s}.txt')
        if b and n: d.append((f,n[1]-b[1],b[0]=='FIT',n[0]=='FIT'))
    v=[x[1] for x in d]; print(pre,len(v),'over %.1f +- %.1f'%(st.mean(v),st.stdev(v)/len(v)**.5),'fits B',sum(x[2] for x in d),'N',sum(x[3] for x in d))
