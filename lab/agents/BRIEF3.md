# Shared brief (SPaDe solver, IT Hackathon 2026), night of 2026-12-23
Task of the solver: place as many COMPLETE garment sets as possible on a 6000 x 1500 mm sheet (gap >= 1 mm, free rotation, no flips). Score = area of the
placed sets / sheet area. Setting that counts: 292 s per file, ONE machine with 8 threads. Citable level now: **86.57 %** (40 files, desktop, 1 seed). Aim: 87 and more.
Flags of the current version: `--mode periodic --sym --coarse 0,90,180,270 --compact --fast --race --ends`.
Pipeline: blocks of k sets on a cylinder (180-degree symmetric), racing starts for ~88 s (`Arena` in src/block.rs), then hopping + LP compaction of the leaders (`hop_with`, compact.rs),
tiling, end stage for N+1 (ends.rs, endlp.rs: a pool of possible sheet ends, then a squeeze of the whole sheet).
## Facts measured today
- 40 files: block density 89.07 on average; score = block - 2.2 (rounding to whole sets) - 0.4 (sheet ends).
- Per file (sets, score, best block, how much block density is missing for one more set): run `python agents/table.py`. 14 of 40 files miss one more set by less than 0.9 density
  (924 113 532 810 782 522 644 797 129 913 568 410 332 036). Winning all of them would give about 87.9 %; files that miss 2 or more cannot move. **So only near-miss files can raise the score.**
- The end stage needs roughly 0.3-0.9 density above the pure tiling limit (leftover 20-50 mm in failures).
- Leading block over time: 87.24 at 95 s, 87.99 at 140 s, 88.33 at 190 s, 88.54 at 240 s, 88.62 at 290 s (4 CPU). Same file, other seed: sd 0.40. 2x compute: about +.37 density.
- Hop time: ~50 % failed separations, ~30 % LP compaction, ~20 % successful separations. Many stalled blocks gain nothing at all in 40 s.
- Small pieces (<12 % of the largest) are 51 % of the pieces but 7 % of the area.
## Tried without gain (do not repeat)
Duplicate removal; giving up hopeless tries (LMAX/EMAX); large pieces first (BIG: +.1 density at 292 s, no sets); one-set blocks without symmetry; HTEMP lower or higher; TIRED; 8 or 2 coarse angles;
k 4+ only; doubled finished blocks; other shares of hole/flip/exchange moves; other halving schedules; joint LP over the sheet for N+1 with deep overlaps; mimalloc. Strip rows (`--rows`) help 3 files only.
More detail: C:\Users\doanh\.claude\projects\D--NCKH-HACKATHON-IU-2026\memory\hackathon-solver-state.md (long; search it for keywords before you try an idea).
## Rules
- First reason from the data (logs in work/v4/t8/*.txt, work/v4/t8b/*.txt, layouts *.json beside them; Kaggle logs kaggle/real/results/spade-ideas-r1[2-8]-*/*.jsonl), write down the hypothesis, estimate the gain, then test the cheapest decisive experiment.
- Work only inside your own folder agents/<name>/ (src, vendor and Cargo files are there; build with `bash agents/<name>/build.sh`, Git Bash). New behaviour behind an environment variable or flag; default unchanged. Everything else is read-only for you. No uploads, no git push, no Kaggle/Colab, no installs.
- Never open a file named apikaggle.txt nor D:\NCKH\GPU-cau-hinh.
- **The desktop is measuring until `work/v4/t8d.txt` has 20 lines (about 00:20).** Until then no builds and no solver runs, only reading, thinking, Python on one core, writing code and `cargo check -j1`. After that: at most 2 solver threads at a time for you (two other agents work at the same time), one build at a time with `-j2`.
- Test on the same files and seeds with and without the change, several of each; report mean difference and standard error. Do not pick lucky runs; say plainly when a result is within noise. The user insists on numbers that are not inflated.
- The solver writes intermediate layouts to --out while it runs; judge only finished runs. Check layouts with `PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py FILE OUT.json`.
- Keep single commands under 10 minutes (background for longer). Stop only processes you started. Finish by about 02:15.
- Final report (max 400 words): the reasoning, what you changed (files, switch), the paired numbers, validity, what failed, and whether to merge.
