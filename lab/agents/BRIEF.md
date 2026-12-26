# Shared brief (SPaDe solver, IT Hackathon 2026)
Task of the solver: place as many COMPLETE garment sets as possible on a 6000 x 1500 mm fabric (min gap 1 mm between pieces, no flips;
rotation free, or limited to the file's top-level "rotations" in degrees). Score = area of placed sets / fabric area ("util").
Main setting: 292 s per test (5 min), also measured at 112 s; 4 threads is the reference. Goal: mean util 88 %; today about 83-84 %.
How it works (read src/main.rs `periodic` first): blocks of k sets on a cylinder (src/block.rs, period w) via a patched Sparrow separator
(vendor/sparrow), 180-degree symmetric starts (`--sym`), coarse angles first (`--coarse 0,90,180,270`, free-rotation files only), LP compaction
(`--compact`, src/compact.rs), then tiling and a whole-sheet N+1 search (src/global.rs `attempt`). Current best flags: `--sym --coarse 0,90,180,270 --compact`.
Known: util lost = block density < 100 %, about 0.9 pt at tiling/ends, the rest because sets are whole. 8 of 40 tests have a block dense enough for one more
set but fail at the fabric ends. 4 -> 8 threads gives no gain. Run-to-run noise of block density is about +-1.5 pt: compare on the SAME files and seeds, several of each.
Already tried without gain: focus on the single best block, joint LP over the whole sheet for N+1 (leftover overlaps are 30-250 mm deep), one N+1 search per thread, basin hopping.
## Rules
- Work only inside your own copy agents/<name>/ (own target dir; build with `bash agents/<name>/build.sh`, Windows, Git Bash). New behaviour behind a command-line flag, default unchanged.
- Never touch solver/, v3/, v4/, kaggle/, bench/ (read-only for you; write your scripts in your own folder). No uploads, no git push, no Kaggle/Colab, no installs outside your folder.
- Never open any file named apikaggle.txt, nor D:\NCKH\GPU-cau-hinh.
- The PC has 8 logical CPUs shared with other running jobs: at most 2 solver threads at a time in total (`--threads 2`, one job at a time). Keep single commands under ~10 min; use background runs for longer ones. Stop only processes you started.
- Tests: organiser files data/extracted/ITHackathon-main/train/set_XXXXXX.json (list of 20 in bench/files20.txt), rotation-limited files data/btcmix100/btc_XXX.json (list kaggle/btcmix20.txt). Run: `rapxep.exe FILE --mode periodic --time S --threads 2 --seed N --out OUT.json FLAGS`; prints one JSON line (n, ub, util, log). Block-only: `--mode block --k K`.
- Check every layout: `PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py FILE OUT.json` must say valid true.
- Stop after about 75 minutes of work. Report: what you changed (files, flag), measured numbers with/without on the same files and seeds (sets, density), validity, what did not work, and whether it should be merged. Say plainly when a result is within noise.
