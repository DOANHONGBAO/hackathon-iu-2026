"""Sanity tests of the checker with the statement's own example and deliberate violations."""
import copy
from validate import check
I={"L":6000,"W":1500,"pieces":[{"id":"R1","quantity":2,"vertices":[[0,0],[60,0],[60,80],[0,80]]},{"id":"C1","quantity":1,"radius":50}]}
O={"placements":[{"set_id":1,"piece_id":"R1","vertices":[[0,0],[60,0],[60,80],[0,80]]},{"set_id":1,"piece_id":"R1","vertices":[[180,0],[180,60],[100,60],[100,0]]},{"set_id":1,"piece_id":"C1","center":[260,50]}]}
r=check(I,O,'free'); assert r['valid'] and r['n']==1, r
def mod(f):
    o=copy.deepcopy(O); f(o['placements']); return check(I,o,'free')
assert not mod(lambda p:p[2].update(center=[230.5,50]))['valid']          # gap .5
assert mod(lambda p:p[2].update(center=[231,50]))['valid']                # gap exactly 1
assert not mod(lambda p:p[2].update(center=[260,49.9]))['valid']          # outside
assert not mod(lambda p:p.pop())['valid']                                 # incomplete set
assert not mod(lambda p:p[0].update(vertices=[[60,0],[0,0],[0,80],[60,80]]))['valid']  # mirrored
assert not mod(lambda p:p[0].update(vertices=[[0,0],[61,0],[61,80],[0,80]]))['valid']  # scaled
assert check(I,{"placements":[]})['n']==0
# rotation limit: the statement's example turns the second R1 by 90 degrees
assert not check(I,O,'180')['valid'] and check(I,O,'90')['valid']
def turned(deg):
    import math
    c,s=math.cos(math.radians(deg)),math.sin(math.radians(deg)); o=copy.deepcopy(O)
    o['placements'][1]['vertices']=[[300+c*x-s*y,300+s*x+c*y] for x,y in I['pieces'][0]['vertices']]
    return o
for d in (0,180,-180,360): assert check(I,turned(d),'180')['valid'], d
for d in (90,270,1,179.999): assert not check(I,turned(d),'180')['valid'] and check(I,turned(d),'free')['valid'], d
print('validator ok')
