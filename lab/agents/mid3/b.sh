#!/bin/bash
cd /d/NCKH/HACKATHON-IU-2026/agents/mid3; bash build.sh -j2 && cp target/release/rapxep.exe ${1:-m.exe}; ls -la ${1:-m.exe}; date
