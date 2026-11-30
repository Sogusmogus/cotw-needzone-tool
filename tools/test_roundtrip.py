"""Roundtrip test: load found_need_zones_adf and write it back unchanged -> identical content."""
import os
import sys
sys.path.insert(0, os.path.dirname(__file__))
from cotw_save import check_chain, load_need_zones, unpack_save, NeedZoneFile

path = sys.argv[1]
nz = load_need_zones(path)
raw2, payload2 = nz.to_bytes()
_, payload1 = unpack_save(open(path, 'rb').read())
if payload1 != payload2:
    n = next(i for i in range(min(len(payload1), len(payload2))) if payload1[i] != payload2[i])
    sys.exit('DIFFERENCE from byte %#x (lengths %d/%d)' % (n, len(payload1), len(payload2)))
again = NeedZoneFile(raw2)
assert again.data['NZData'][0]['NeedZoneData'][0]['NeedZoneId'] == nz.data['NZData'][0]['NeedZoneData'][0]['NeedZoneId']
ok, bad = check_chain(payload2)
assert bad == 0, 'pointer chain broken: %d errors' % bad
print('OK: payload byte-identical (%d bytes), file readable again, pointer chain %d/%d' % (len(payload2), ok, ok + bad))
