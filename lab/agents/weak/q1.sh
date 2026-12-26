cd /d/NCKH/HACKATHON-IU-2026; A="000113 000257 000438 000526 000577 000586 000588 000924"
until grep -q COST agents/weak/ec_p2_000924.txt 2>/dev/null; do sleep 2; done
export BONUS=45 DRY=20
KICKS=0.3,0.2,0.15 bash agents/weak/ec.sh w3.exe 40 p4 pool $A
KICKS=0.3,0.2,0.15 TUNEH=10,1,1,15,5,15,8 bash agents/weak/ec.sh w3.exe 40 p5 pool $A
PYTHONUTF8=1 python agents/weak/curve.py base p1 p2 p4 p5 -- $A | grep mean
cat agents/weak/ec_p4_*.txt | grep HOPS | sed 's/.*KICKS//' | tr -d '[],' | awk '{for(i=1;i<=15;i++) a[i]+=$i} END{print "tries none cluster swap flip exch:",a[1],a[2],a[3],a[4],a[5]," separated",a[7],a[8],a[9],a[10]," better",a[12],a[13],a[14],a[15]}'
