"""Test of the core logic on copies of save folders (never on the real save).

Usage: python test_core.py <copy-of-a-save> <copy-of-an-untouched-save> <reserve> <cache-json>
Uses its own app folder in the temp directory, so no real backups or settings are touched.
"""
import collections
import os
import shutil
import sys
import tempfile

work, orig, rid, cache = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
app = tempfile.mkdtemp(prefix='nzs_test_')
os.environ['NEEDZONE_APPDIR'] = app
shutil.copy(cache, os.path.join(app, 'memory_%d.json' % rid))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import needzones_core as core  # noqa: E402
from texts import need_name  # noqa: E402
from cotw_save import check_chain, unpack_save  # noqa: E402
from texts import ANIMALS  # noqa: E402


def zones(save):
    return core.load_nz(save).reserve(rid)['NeedZoneData']


def player(save):
    return [z for z in zones(save) if z['DiscoveredGroups']]


def tool_by_combo(save):
    """{(species, need): count} of the tool entries."""
    r = core.Reserve(save, rid)
    c = collections.Counter()
    for x in r.candidates():
        if x['present']:
            c[(x['sp'], x['need'])] += 1
    assert sum(c.values()) == r.tool_count, 'tool entry without a match'
    return c


rows = core.Reserve(work, rid).overview()
for row in rows:
    print('  %-26s %-17s %s' % (row['name'], row['status'],
                               {need_name(k): '%d/%d' % (row['present'].get(k, 0), v) for k, v in sorted(row['counts'].items())}))
avail = {(row['sp'], k): v for row in rows for k, v in row['counts'].items()}
before_player = player(work)
red = next(x['sp'] for x in rows if x['name'] in ANIMALS['reddeer'])
duck = next(x['sp'] for x in rows if x['name'] in ANIMALS['mallard'])

core.apply(work, rid, {}, 'clear')
assert tool_by_combo(work) == {} and player(work) == before_player
print('OK 1: clear -> no tool entries')

n, _ = core.apply(work, rid, {red: [2]}, 'add')
assert n == avail[(red, 2)] and tool_by_combo(work) == {(red, 2): n}
print('OK 2: red deer drink added (%d)' % n)

n2, _ = core.apply(work, rid, {duck: [1]}, 'add')
assert tool_by_combo(work) == {(red, 2): n, (duck, 1): n2}
print('OK 3: mallard feed added (%d), red deer stays' % n2)

n3, b = core.apply(work, rid, {red: [2]}, 'add')
assert n3 == 0 and b is None and len(zones(work)) == len(before_player) + n + n2
print('OK 4: adding again -> no duplicates, nothing written')

n4, _ = core.apply(work, rid, {red: [2]}, 'remove')
assert n4 == n and tool_by_combo(work) == {(duck, 1): n2} and player(work) == before_player
print('OK 5: red deer drink deleted, mallard stays')

core.apply(work, rid, {x['sp']: [1, 2, 3] for x in rows if x['status'] == core.READY}, 'add')
assert sum(tool_by_combo(work).values()) == sum(avail.values())
print('OK 6: everything added = %d' % sum(avail.values()))

# untouched save: clear changes nothing (no tool entries) -> nothing written; add+clear -> byte-identical
ref = {rel: unpack_save(open(os.path.join(orig, rel), 'rb').read())[1] for rel in core.nz_targets(orig)}
assert core.apply(orig, rid, {}, 'clear') == (0, None)
core.apply(orig, rid, {red: [1, 2, 3]}, 'add')
core.apply(orig, rid, {}, 'clear')
for rel, p in ref.items():
    q = unpack_save(open(os.path.join(orig, rel), 'rb').read())[1]
    assert q == p and check_chain(q)[1] == 0, rel
print('OK 7: untouched save byte-identical after add + clear, chain intact')

core.restore_backup(orig)
print('OK 8: %d backups, restore ok' % len(core.list_backups()))
shutil.rmtree(app)
