for q in $(seq 1 580); do [ $(wc -l < /d/NCKH/HACKATHON-IU-2026/agents/ends/run/ab.jsonl) -ge 28 ] && break; sleep 1; done
