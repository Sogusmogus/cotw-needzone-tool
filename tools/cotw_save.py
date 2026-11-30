"""Read/write theHunter: COTW save files (SAVE/COMP + zlib + ADF).

Layout of a save file:
  0x00  'SAVE'  u32 magic2  u32 len(payload)  u32 0
  0x10  'COMP'  u32 0x101   u32 len(payload)  u32 0
  0x20  zlib(payload)
payload = 5-byte prefix + ADF file.
"""
import struct
import zlib

PRIM = {
    0x075E4E4F: ('uint32', '<I', 4), 0x7515A207: ('float', '<f', 4), 0x0CA2821D: ('uint8', '<B', 1),
    0x192FE633: ('int32', '<i', 4), 0x86D152BD: ('uint16', '<H', 2), 0xA139E01F: ('uint64', '<Q', 8),
    0x580D0A62: ('int8', '<b', 1), 0xD13FCF93: ('int16', '<h', 2), 0xC609F663: ('double', '<d', 8),
    0xAF41354F: ('int64', '<q', 8), 0x8955583E: ('String', None, 8),
}
ADF_BASE = 5


# ---------------------------------------------------------------- Container

def unpack_save(raw):
    """Returns (header, payload)."""
    if raw[:4] != b'SAVE' or raw[0x10:0x14] != b'COMP':
        raise ValueError('not a COTW save file')
    size = struct.unpack_from('<I', raw, 8)[0]
    payload = zlib.decompress(raw[0x20:])
    if len(payload) != size:
        raise ValueError('size mismatch: %d != %d' % (len(payload), size))
    return raw[:0x20], payload


def pack_save(header, payload):
    h = bytearray(header)
    struct.pack_into('<I', h, 0x08, len(payload))
    struct.pack_into('<I', h, 0x18, len(payload))
    return bytes(h) + zlib.compress(payload, 1)


# ---------------------------------------------------------------- reading ADF

class ADF:
    """Minimal ADF v4 reader (type definitions + instances)."""

    def __init__(self, data, base=ADF_BASE):
        self.d = data
        self.b = base
        if data[base:base + 4] != b' FDA':
            raise ValueError('not an ADF')
        (self.inst_count, self.inst_off, self.type_count, self.type_off,
         self.hash_count, self.hash_off, self.name_count, self.name_off,
         self.total_size) = struct.unpack_from('<9I', data, base + 8)
        lens = data[base + self.name_off:base + self.name_off + self.name_count]
        p = base + self.name_off + self.name_count
        self.names = []
        for n in lens:
            self.names.append(data[p:p + n].decode('latin1'))
            p += n + 1
        self.types = {}
        p = base + self.type_off
        for _ in range(self.type_count):
            kind, size, _align, h = struct.unpack_from('<4I', data, p)
            ni = struct.unpack_from('<Q', data, p + 16)[0]
            _flags, et, el, mc = struct.unpack_from('<4I', data, p + 24)
            q = p + 0x28
            mem = []
            if kind == 1:
                for _ in range(mc):
                    mni, mt, _mal, mo, _dt, _dv = struct.unpack_from('<QIIIIQ', data, q)
                    mem.append((self.names[mni], mt, mo & 0xFFFFFF))
                    q += 32
            elif kind == 7:
                q += 12 * mc
            self.types[h] = dict(kind=kind, size=size, name=self.names[ni], et=et, el=el, mem=mem)
            p = q
        self.instances = []
        for i in range(self.inst_count):
            o = base + self.inst_off + 24 * i
            nh, th, off, sz = struct.unpack_from('<4I', data, o)
            ni = struct.unpack_from('<Q', data, o + 16)[0]
            self.instances.append(dict(name=self.names[ni], type=th, off=off, size=sz))

    def type_name(self, h):
        return PRIM[h][0] if h in PRIM else self.types.get(h, {}).get('name', hex(h))

    def size_of(self, h):
        return PRIM[h][2] if h in PRIM else self.types[h]['size']

    def read(self, h, o, io):
        """Reads a value of type h at absolute position o (io = instance offset)."""
        d = self.d
        if h in PRIM:
            fmt = PRIM[h][1]
            if fmt is None:
                a = self.b + io + struct.unpack_from('<I', d, o)[0]
                return d[a:d.index(b'\0', a)].decode('latin1')
            return struct.unpack_from(fmt, d, o)[0]
        t = self.types[h]
        if t['kind'] == 1:
            return {m[0]: self.read(m[1], o + m[2], io) for m in t['mem']}
        if t['kind'] in (3, 4):
            po, _, cnt = struct.unpack_from('<III', d, o)
            es = self.size_of(t['et'])
            a = self.b + io + po
            return [self.read(t['et'], a + i * es, io) for i in range(cnt)]
        if t['kind'] == 2:
            es = self.size_of(t['et'])
            return [self.read(t['et'], o + i * es, io) for i in range(t['el'])]
        if t['kind'] == 7:
            return struct.unpack_from('<I', d, o)[0]
        raise NotImplementedError('type kind %d' % t['kind'])

    def root(self, index=0):
        inst = self.instances[index]
        return self.read(inst['type'], self.b + inst['off'], inst['off'])


# ---------------------------------------------------------------- found_need_zones

def _align(n, a):
    return (n + a - 1) & ~(a - 1)


class NeedZoneFile:
    """found_need_zones_adf: read, modify and write back byte-exactly."""

    def __init__(self, raw):
        self.header, self.payload = unpack_save(raw)
        self.adf = ADF(self.payload)
        names = [self.adf.type_name(h) for h in self.adf.types]
        if 'NeedZoneSave_3' not in names:
            raise ValueError('unexpected version: %s' % names)
        self.inst = self.adf.instances[0]
        self.data = self.adf.root()

    def reserve(self, reserve_id, create=True):
        for r in self.data['NZData']:
            if r['ReserveId'] == reserve_id:
                return r
        if not create:
            return None
        r = {'ReserveId': reserve_id, 'NeedZoneData': []}
        self.data['NZData'].append(r)
        return r

    def _build_instance(self):
        """Rebuilds the instance.

        Array header = {u32 offset, u32 next, u32 count, u32 0}. 'next' is the distance to the next
        pointer of the instance (relocation chain in address order, last = 0). Empty arrays are
        (0, 0, 0) and are not part of the chain.
        """
        out = bytearray()
        ptrs = []           # positions of non-empty array headers

        def pad_to(a):
            out.extend(b'\0' * (_align(len(out), a) - len(out)))

        def array(pos, off, count):
            struct.pack_into('<III', out, pos, off if count else 0, 0, count)
            if count:
                ptrs.append(pos)

        res = self.data['NZData']
        out.extend(struct.pack('<B7x16x', self.data['AlreadyConverted']))
        array(8, 0x18, len(res))
        res_hdr = len(out)
        out.extend(b'\0' * (24 * len(res)))
        for ri, r in enumerate(res):
            zones = r['NeedZoneData']
            pad_to(8)
            ro = res_hdr + 24 * ri
            struct.pack_into('<Q', out, ro, r['ReserveId'])
            array(ro + 8, len(out), len(zones))
            zhdr = len(out)
            out.extend(b'\0' * (64 * len(zones)))
            for zi, z in enumerate(zones):
                pad_to(8)
                grp = z['DiscoveredGroups']
                zo = zhdr + 64 * zi
                p = z['Position']
                struct.pack_into('<fffii4xQffIb3x', out, zo,
                                 p['X'], p['Y'], p['Z'], z['NeedZoneId'], z['NeedType'],
                                 z['MapIconId'], z['NeedZoneStartTimeHours'], z['NeedZoneEndTimeHours'],
                                 z['AnimalTypeLocalizationName'], z['NeedZoneScheduleIndex'])
                array(zo + 0x30, len(out), len(grp))
                out.extend(b''.join(struct.pack('<I', g) for g in grp))
        ptrs.sort()
        for a, b in zip(ptrs, ptrs[1:]):
            struct.pack_into('<I', out, a + 4, b - a)
        return bytes(out), (ptrs[0] + 4 if ptrs else 0)

    def to_bytes(self):
        a, p = self.adf, self.payload
        b = ADF_BASE
        inst, chain_head = self._build_instance()
        old_inst_off = self.inst['off']
        # everything before the instance (ADF header + comment) is kept
        head = bytearray(p[b:b + old_inst_off])
        inst_table = bytearray(p[b + a.inst_off:b + a.inst_off + 24 * a.inst_count])
        types = p[b + a.type_off:b + a.name_off]           # type definitions (+ possibly empty hash table)
        names = p[b + a.name_off:b + a.total_size]
        body = bytearray(head + inst)
        # right after the instance: start of the pointer chain (offset of the first 'next' field, 0 = no pointers)
        body += struct.pack('<I', chain_head)
        body.extend(b'\0' * (_align(len(body), 8) - len(body)))
        inst_off = len(body)
        struct.pack_into('<I', inst_table, 12, len(inst))
        body += inst_table
        type_off = len(body)
        body += types
        name_off = type_off + (a.name_off - a.type_off)
        body += names
        struct.pack_into('<I', body, 0x0C, inst_off)
        struct.pack_into('<I', body, 0x14, type_off)
        struct.pack_into('<I', body, 0x24, name_off)
        struct.pack_into('<I', body, 0x28, len(body))
        payload = p[:b] + bytes(body)
        return pack_save(self.header, payload), payload


def check_chain(payload):
    """Checks the relocation chain of all instances. Returns (ok, bad)."""
    a = ADF(payload)
    ok = bad = 0
    for inst in a.instances:
        io = a.b + inst['off']
        ptrs = []

        def walk(h, o):
            if h not in a.types:
                if h == 0x8955583E and struct.unpack_from('<I', payload, o)[0]:
                    ptrs.append((o - io, struct.unpack_from('<I', payload, o + 4)[0]))
                return
            t = a.types[h]
            if t['kind'] == 1:
                for m in t['mem']:
                    walk(m[1], o + m[2])
            elif t['kind'] in (3, 4):
                off, nxt, cnt = struct.unpack_from('<III', payload, o)
                if off:
                    ptrs.append((o - io, nxt))
                es = a.size_of(t['et'])
                for i in range(cnt):
                    walk(t['et'], io + off + i * es)
            elif t['kind'] == 2:
                es = a.size_of(t['et'])
                for i in range(t['el']):
                    walk(t['et'], o + i * es)

        walk(inst['type'], io)
        ptrs.sort()
        for i, (o, nxt) in enumerate(ptrs):
            if nxt == (ptrs[i + 1][0] - o if i + 1 < len(ptrs) else 0):
                ok += 1
            else:
                bad += 1
    return ok, bad


def load_need_zones(path):
    with open(path, 'rb') as f:
        return NeedZoneFile(f.read())


def load_adf_root(path):
    """Reads any save ADF file (e.g. animal_population_N) and returns the root instance."""
    with open(path, 'rb') as f:
        _, payload = unpack_save(f.read())
    return ADF(payload).root()


if __name__ == '__main__':
    import sys
    nz = load_need_zones(sys.argv[1])
    for r in nz.data['NZData']:
        print('Reserve %3d: %4d discovered zones' % (r['ReserveId'], len(r['NeedZoneData'])))
