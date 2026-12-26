s=open('src/ends.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
r("struct Plan { mid: Vec<Pl>, ends: [End; 2],","struct Plan { mid: Vec<Pl>, ends: [End; 2], /** the ends before any search */ orig: [End; 2],")
r("Plan { mid, ends, l0","Plan { mid, orig: ends.clone(), ends, l0")
r("                // least remaining length first, with a handicap for every earlier run\n","                // least remaining length first, with a handicap for runs without gain and the usual first gain assumed for ends not searched yet\n")
r("g[x].length() + dryc * g[x].dry[s] as f32 + 0.1 * g[x].runs[s] as f32","g[x].length() + dryc * g[x].dry[s] as f32 + 0.1 * g[x].runs[s] as f32 - bonus * g[x].runs.iter().filter(|r| **r == 0).count() as f32")
r("                (x, s, g[x].ends[s].clone())\n","                // an end that is stuck is searched again from the beginning every other time\n                let e = if g[x].dry[s] % 2 == 1 { g[x].orig[s].clone() } else { g[x].ends[s].clone() };\n                (x, s, e)\n")
r("            let l1 = e.l;\n","")
r("            let p = &mut g[x];\n            p.busy[s] = false;","            let p = &mut g[x];\n            let l1 = p.ends[s].l;\n            p.busy[s] = false;")
r('let dryc = env("DRY", 10.0);','let (dryc, bonus) = (env("DRY", 10.0), env("BONUS", 25.0));')
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
