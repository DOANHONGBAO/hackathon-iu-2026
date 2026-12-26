s=open('src/ends.rs',encoding='utf8').read()
def r(a,b,c=1):
    global s
    assert a in s,a; s=s.replace(a,b,c)
r("if g[x].runs[s] == 0 { 2 } else if g[x].runs[s] == 1 ||","if g[x].runs[s] == 1 { 2 } else if g[x].runs[s] == 2 ||")
r("compact_end(inst, &mut e, 8.0,","compact_end(inst, &mut e, 5.0,")
r("if e.l < l1 - 0.3 {","if e.l < l1 - 0.3 || kind == 2 {")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/compact.rs',encoding='utf8').read()
r(".unwrap_or(2.0) }",".unwrap_or(1.5) }")
open('src/compact.rs','w',encoding='utf8',newline='\n').write(s)
