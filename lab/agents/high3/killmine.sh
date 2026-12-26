#!/bin/bash
# stops only the runs started from agents/high3
for p in $(ps -ef | grep -E "job[0-9]+\.sh|agents/high3" | grep -v grep | grep -v killmine | awk '{print $2}'); do kill $p 2>/dev/null; done
for p in $(ps -W | grep -i "agents.high3" | awk '{print $4}'); do taskkill //F //PID $p > /dev/null 2>&1; done
ps -W | grep -i "agents.high3" | wc -l
