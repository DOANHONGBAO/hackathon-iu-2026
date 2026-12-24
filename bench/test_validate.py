"""Sanity tests of the checker with the statement's own example and deliberate violations."""
import copy, math
from validate import check
I={"L":6000,"W":1500,"pieces":[{"id":"R1","quantity":2,"vertices":[[0,0],[60,0],[60,80],[0,80]]},{"id":"C1","quantity":1,"radius":50}]}
O={"placements":[{"set_id":1,"piece_id":"R1","vertices":[[0,0],[60,0],[60,80],[0,80]]},{"set_id":1,"piece_id":"R1","vertices":[[180,0],[180,60],[100,60],[100,0]]},{"set_id":1,"piece_id":"C1","center":[260,50]}]}
r=check(I,O); assert r['valid'] and r['n']==1, r
def mod(f):
    o=copy.deepcopy(O); f(o['placements']); return check(I,o)
assert not mod(lambda p:p[2].update(center=[230.5,50]))['valid']          # gap .5
assert mod(lambda p:p[2].update(center=[231,50]))['valid']                # gap exactly 1
assert not mod(lambda p:p[2].update(center=[260,49.9]))['valid']          # outside
assert not mod(lambda p:p.pop())['valid']                                 # incomplete set
assert not mod(lambda p:p[0].update(vertices=[[60,0],[0,0],[0,80],[60,80]]))['valid']  # mirrored
assert not mod(lambda p:p[0].update(vertices=[[0,0],[61,0],[61,80],[0,80]]))['valid']  # scaled
assert check(I,{"placements":[]})['n']==0
assert check(I, O, rot45=True)['valid']
assert not check(dict(I, rotations=[0, 180]), O, rot45=True)['valid']
# A rigid turn can satisfy the legacy rules but fall between grid angles.
for degrees in [22.5, 45, 315]:
    a = math.radians(degrees)
    vertices = [[500 + x*math.cos(a) - y*math.sin(a), 500 + x*math.sin(a) + y*math.cos(a)]
                for x, y in I['pieces'][0]['vertices']]
    turned = copy.deepcopy(O)
    turned['placements'][0]['vertices'] = vertices
    assert check(I, turned)['valid']
    assert check(I, turned, rot45=True)['valid'] == (degrees != 22.5)
print('validator ok')
