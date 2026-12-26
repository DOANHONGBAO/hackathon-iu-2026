CARGO_BUILD_JOBS=4 bash v4/build.sh && cp v4/target/release/rapxep.exe g2.exe && export HOPLOG=1 && SEEDS="7 8" bash hrun.sh g2.exe t2 "now | same 10 | near 1e-4 | both"
