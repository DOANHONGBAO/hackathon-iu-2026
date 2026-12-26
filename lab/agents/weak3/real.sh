# end stage with the thread-seconds of a real run (8 threads x 64 s = 3 x 170 s) and the spare length the four files had in the 8-thread run
cd /d/NCKH/HACKATHON-IU-2026; export EXE=e.exe TH=3; N="VAC=0.3 VACLP=1 EDGE=1 SIMPL=0.0002 RECOMP=5"; SD=${1:-1}
for x in 000810:0.24 000532:0.0 000113:-0.02 000924:-0.06; do f=${x%:*}; export MG=${x#*:}
bash agents/weak3/et.sh RB 170 $SD "VAC=0" $f; bash agents/weak3/et.sh RN 170 $SD "$N" $f
bash agents/weak3/et.sh RH 170 $SD "$N HOT=1" $f; done
