# saved blocks already contain the EDGE shift that `--mode ends` adds again: take it off (argument: the shift)
import json,sys
for c in ('000577_2','000924_2','000577_1','000644_1','000410_1','000113_1','000913_2','000924_1'):
    b=json.load(open(f'work/v4/full_81/{c}.blk'))
    for x in b:
        for p in x['pls']: p[3]-=float(sys.argv[1])
    json.dump(b,open(f'work/v4/extb/{c}.blk','w'))
