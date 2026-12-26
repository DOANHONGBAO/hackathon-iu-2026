cd /d/NCKH/HACKATHON-IU-2026/agents/ends
B="000983 000568 000924 000888 000335"
TUNEH=10,1,1,30,5,15,0.01 bash cost.sh A e12.exe 40 1 $B
TUNEH=10,1,1,30,5,15,8 bash cost.sh B e12.exe 40 1 $B
TUNEH=10,1,1,12,5,15,8 bash cost.sh C e12.exe 40 1 $B
TUNEH=25,1,1,30,5,15,8 bash cost.sh D e12.exe 40 1 $B
