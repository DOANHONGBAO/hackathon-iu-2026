s=open('src/ends.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
r("t[4] as usize, cur.l + t[5], &stop)","t[4] as usize, cur.l + t[5], t[6] as f64, &stop)")
r('"10,1,1,15,10,25"','"10,1,1,30,5,15,8"')
r("longest layout worth repairing","longest layout and deepest overlap worth repairing")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/compact.rs',encoding='utf8').read()
r("max_l: f32, stop: &dyn Fn() -> bool) -> Option<(Vec","max_l: f32, deep: f64, stop: &dyn Fn() -> bool) -> Option<(Vec")
r("    let v0 = v;\n    while v >= 2e-3 && it < max_it","    let v0 = v;\n    if v0 > deep { return None; }\n    while v >= 2e-3 && it < max_it")
open('src/compact.rs','w',encoding='utf8',newline='\n').write(s)
