# call.sh TOOL 'JSON ARGS' [wait seconds]
cd /d/NCKH/HACKATHON-IU-2026/work/colab/nb2; n=$(date +%s%N); printf '{"tool":"%s","args":%s}' "$1" "${2:-{\}}" > req/$n.tmp; mv req/$n.tmp req/$n.json
for i in $(seq 1 $(( ${3:-60} * 2 ))); do [ -f req/$n.out.json ] && { cat req/$n.out.json; exit; }; sleep 0.5; done; echo "no answer yet: req/$n.out.json"
