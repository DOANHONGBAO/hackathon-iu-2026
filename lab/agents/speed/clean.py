import re
src=open('instr8.py',encoding='utf8').read()
# undo instr8 (restart experiment) by swapping every pair
def unsub(f, pairs):
    s=open(f,encoding='utf8').read()
    for a,b in reversed(pairs):
        assert s.count(b)>=1,(f,b[:80]); s=s.replace(b,a,1)
    open(f,'w',encoding='utf8',newline='\n').write(s)
s=open('src/block.rs',encoding='utf8').read()
s=s.replace(", feasible: true","").replace(", feasible: init.feasible","").replace(", feasible: feas","").replace("feas = true; }\n    }\n    let p = best.1;","}\n    }\n    let p = best.1;").replace("period.unwrap()); }\n    }\n    let p","period.unwrap()); }\n    }\n    let p")
open('src/block.rs','w',encoding='utf8',newline='\n').write(s)
body=src.split("V='vendor/sparrow/src/'\n",1)[1]
a=body.split("s=open(f",1)
tail=a[1][a[1].index("sub('src/compact.rs'"):]
f='src/block.rs'; sub=unsub
exec(a[0]); exec(tail)
unsub('src/block.rs',[("    let mut step = if init.is_some() { 0.002f32 } else { 0.01 };","    let st: Vec<f32> = std::env::var(\"STEP\").map(|v| v.split(',').map(|x| x.parse().unwrap()).collect()).unwrap_or(vec![0.01, 0.5, 0.001]);\n    let mut step = if init.is_some() { 0.002f32 } else { st[0] };"),
("step = (step * 0.5).max(0.001);","step = (step * st[1]).max(st[2]);")])
s=open('src/inst.rs',encoding='utf8').read()
s=re.sub(r'        if std::env::var\("SHAPES"\).*\n','',s)
s=re.sub(r'        if coarse \{ if let Some\(t\) = arg\("--simpl"\).*\n','',s).replace("        let coarse = rots.is_some();\n","")
s=s.replace('if let Some(p) = arg("--poles") {','if let Some(p) = arg("--poles").or(std::env::args().any(|a| a == "--fast").then(|| "20,10,8".into())) {').replace("b from 80 % coverage on, c from 90 %","b from 80 % coverage on, c from 90 % (--fast: 20,10,8)")
open('src/inst.rs','w',encoding='utf8',newline='\n').write(s)
