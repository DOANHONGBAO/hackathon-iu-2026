# round 28: is the refined density of a start its own property, and does the density before refining tell it?
import json,glob,statistics as S
R=[json.loads(l) for p in glob.glob('kaggle/real/results/spade-ideas-r28-*/*.jsonl') for l in open(p,encoding='utf-8')]
def corr(a,b): ma,mb=S.mean(a),S.mean(b); s=(sum((x-ma)**2 for x in a)*sum((y-mb)**2 for y in b))**.5; return sum((x-ma)*(y-mb) for x,y in zip(a,b))/s if s else 0
between=within=0; X=[];Y=[];K=[]; g1=[];gm=[];gbest=[]
for r in R:
    A=r.get('acc') or []
    if len(A)<4: print('skipped',r['file'],r.get('error'),r.get('err')); continue
    m=[S.mean(a[1:]) for a in A]; w=S.mean(S.variance(a[1:]) for a in A); n=len(A[0])-1
    within+=w; between+=max(0,S.variance(m)-w/n); X+=[a[0]-S.mean(x[0] for x in A) for a in A]; Y+=[x-S.mean(m) for x in m]
    top=max(range(len(A)),key=lambda i:A[i][0]); g1.append(m[top]); gbest.append(max(m)); gm.append(S.mean(m))
print(len(g1),'files; sd between starts %.2f, sd between repeats of one start %.2f'%((between/len(g1))**.5,(within/len(g1))**.5))
print('corr of density before and mean density after, inside a file: %.2f'%corr(X,Y))
print('after refining: densest start %.2f, average start %.2f, best start in hindsight %.2f'%(S.mean(g1),S.mean(gm),S.mean(gbest)))
