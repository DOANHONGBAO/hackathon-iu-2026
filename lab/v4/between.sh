#!/bin/bash
# between two passes the computer is free: build the version with learned moves and compare it on 16 finished blocks
cd /d/NCKH/HACKATHON-IU-2026; rm -f work/v4/build.flag; export PYTHONUTF8=1
bash work/v4/mg2/build.sh -j8 && cp work/v4/mg2/target/release/rapxep.exe work/v4/v4m.exe
[ -f work/v4/v4m.exe ] && for s in 1 2; do EXE=work/v4/v4m.exe tools/venv/Scripts/python work/v4/moves.py 40 $s no,learn; done
