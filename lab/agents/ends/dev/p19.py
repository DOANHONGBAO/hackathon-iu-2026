s=open('src/main.rs',encoding='utf8').read()
a="                let r = if spare > 0.1 {\n"
assert a in s
s=s.replace(a,"                // ends that stay far too long (n not a multiple of k, few large pieces): the whole-fabric search gets the next turn\n                let far = plans.0 == n && !plans.1.is_empty() && plans.1[0].length() - l > 40.0;\n                let r = if far { plans.1.clear(); go(&blocks, n, seed * 77 + round, dl, best.0)? } else if spare > 0.1 {\n")
open('src/main.rs','w',encoding='utf8',newline='\n').write(s)
