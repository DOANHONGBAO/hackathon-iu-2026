"""Applies the end search (--ends) to a copy of the solver: merge.py DIR   (DIR has src/ and vendor/)"""
import sys,os,shutil
D=sys.argv[1]; H=os.path.dirname(os.path.abspath(__file__))
def rd(p): return open(p,encoding='utf8',newline='').read().replace('\r\n','\n')
def sub(p,L):
    p=os.path.join(D,p); s=rd(p)
    for a,b in L:
        assert a in s,(p,a); s=s.replace(a,b) if b.startswith('*ALL*') is False else s.replace(a,b[5:])
    open(p,'w',encoding='utf8',newline='\n').write(s)
V='vendor/sparrow/src/'
sub(V+'optimizer/worker.rs',[
("    pub sample_config: SampleConfig,\n}","    pub sample_config: SampleConfig,\n    /// pieces that never move\n    pub frozen: Vec<PItemKey>,\n}"),
(".filter(|pk| self.ct.get_loss(*pk) > 0.0)",".filter(|pk| self.ct.get_loss(*pk) > 0.0 && !self.frozen.contains(pk))")])
sub(V+'optimizer/separator.rs',[
("    pub thread_pool: Option<ThreadPool>,\n}","    pub thread_pool: Option<ThreadPool>,\n    /// pieces that never move; the keys stay valid as long as the strip width is not changed\n    pub frozen: Vec<PItemKey>,\n}"),
("                sample_config: config.sample_config,\n","                sample_config: config.sample_config,\n                frozen: vec![],\n"),
("                sample_config: self.config.sample_config,\n","                sample_config: self.config.sample_config,\n                frozen: vec![],\n"),
("            thread_pool: pool,\n","            thread_pool: pool,\n            frozen: vec![],\n"),
("    /// Algorithm 9 from","""    pub fn freeze(&mut self, keys: Vec<PItemKey>) {
        for w in self.workers.iter_mut() { w.frozen = keys.clone(); }
        self.exempt(&keys);
        self.frozen = keys;
    }

    fn exempt(&mut self, keys: &[PItemKey]) {
        for k in keys { let i = self.ct.pk_idx_map[*k]; self.ct.container_collisions[i].loss = 0.0; }
        self.ct.exempt = keys.to_vec();
    }

    /// Algorithm 9 from"""),
("                self.ct = CollisionTracker::new_periodic(self.prob.layout(), self.ct.period);\n            }\n","                self.ct = CollisionTracker::new_periodic(self.prob.layout(), self.ct.period);\n                let f = self.frozen.clone(); self.exempt(&f);\n            }\n")])
sub(V+'quantify/tracker.rs',[
("    pub period: Option<Period>,\n}","    pub period: Option<Period>,\n    /// pieces that may stick out of the container (fixed pieces at an open side)\n    pub exempt: Vec<PItemKey>,\n}"),
("            period,\n        };","            period,\n            exempt: vec![],\n        };"),
("                BasicHazardEntity::Exterior => {","                BasicHazardEntity::Exterior if self.exempt.contains(&pk) => {}\n                BasicHazardEntity::Exterior => {")])
sub(V+'optimizer/explore.rs',[
(".filter(|(_, pi)| pi.shape().surrogate().convex_hull_area >= ch_area_cutoff);",".filter(|(k, pi)| pi.shape().surrogate().convex_hull_area >= ch_area_cutoff && !frozen.contains(k));"),
("    let large_items = sep","    let frozen = sep.frozen.clone();\n    let large_items = sep"),
(".filter(|(pk, _)| *pk != pk1) //",".filter(|(pk, _)| *pk != pk1 && !frozen.contains(pk)) //"),
("into_iter().filter(|c1_pk| *c1_pk != pk2)","into_iter().filter(|c1_pk| *c1_pk != pk2 && !frozen.contains(c1_pk))"),
("into_iter().filter(|c2_pk| *c2_pk != pk1)","into_iter().filter(|c2_pk| *c2_pk != pk1 && !frozen.contains(c2_pk))")])
g=rd(os.path.join(D,'src/global.rs'))
L=[("    v = sep.prob.layout().placed_items().iter().map(|(k, p)|","    v = sep.prob.layout().placed_items().iter().filter(|(k, _)| !sep.frozen.contains(k)).map(|(k, p)|"),
("as usize).max(2);\n    let l = inst.inner_l();","as usize).max(2);\n    let l = if sep.ct.period.is_some() { inst.inner_l() } else { sep.prob.strip_width() };")]
if "pub fn to_pls(" not in g: L.append(("fn to_pls(","pub fn to_pls("))
sub('src/global.rs',L)
m=rd(os.path.join(H,'src/main.rs'))
a=m.index("        if ends { // same order"); b=m.index("        } else {\n        for b in blocks",a)
sub('src/main.rs',[
("mod compact;\n","mod compact;\nmod endlp;\nmod ends;\n"),
('        "block" => {','        "ends" => return ends::dev(&a[1], &get("--blocks", ""), th, seed, time, &get("--method", "old"), &get("--margins", "0.5"), get("--b", "0").parse()?, &out),\n        "block" => {'),
("    let cmp = hop ||","    let ends = has(\"--ends\");\n    let cmp = hop ||"),
("    let mut round = 0u64;\n    loop {\n","    let mut round = 0u64;\n    let mut plans: (usize, Vec<ends::Plan>) = (0, vec![]);\n    loop {\n"+m[a:b]+"        } else {\n"),
("        // keep improving the most promising blocks\n        round += 1;","        }\n        // keep improving the most promising blocks\n        round += 1;")])
e=rd(os.path.join(H,'src/ends.rs')).replace("crate::compact::","crate::endlp::")
open(os.path.join(D,'src/ends.rs'),'w',encoding='utf8',newline='\n').write(e)
c=rd(os.path.join(H,'src/compact.rs'))
# only the end functions are used from this copy; the block compaction stays in compact.rs
c="#![allow(dead_code)]\n"+c if not c.startswith("//!") else c.replace("\nuse crate::block::Block;","\n#![allow(dead_code)]\nuse crate::block::Block;",1)
open(os.path.join(D,'src/endlp.rs'),'w',encoding='utf8',newline='\n').write(c)
