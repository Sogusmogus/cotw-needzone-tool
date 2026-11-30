"""Core logic of the Need Zone Scanner (shared by the window and the command line).

Flow:
  1. scan(): game running, reserve loaded. Reads zone positions and daily schedules from memory (read-only)
     and stores them in the cache (%APPDATA%\\NeedZoneScanner\\memory_<N>.json).
  2. overview(): species of the reserve with the number of zones per need.
  3. apply(): game closed. Adds or deletes tool entries (add/remove/clear).
     Tool entries have an empty DiscoveredGroups list (the game never writes empty lists).

Data sources in memory:
  - 80-byte path record per zone: Id @0, count @12/@24, pointer @16, AABB min @32, max @44 (center = position)
  - daily schedule per species: 56-byte rows {i32 NeedType, -1, f32 start, u32, empty AABB (FLT_MAX), 16x 0}
"""
import collections
import ctypes
import datetime
import json
import os
import secrets
import shutil
import struct
import sys
import uuid

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cotw_save import NeedZoneFile, check_chain, load_adf_root  # noqa: E402
from jhash import hashlittle  # noqa: E402
from memscan import Process, find_pid  # noqa: E402
from texts import ANIMALS, T, animal_name  # noqa: E402

GAME_EXE = 'theHunterCotW_F.exe'
APP_DIR = os.environ.get('NEEDZONE_APPDIR') or os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')), 'NeedZoneScanner')
BUNDLE_DIR = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
NZ_FILE = 'found_need_zones_adf'
EMPTY_AABB = b'\xff\xff\x7f\x7f' * 3 + b'\xff\xff\x7f\xff' * 3
ROW = 56
READY = 'ready'

LOC_BY_HASH = {hashlittle('animal_%s_name' % k): 'animal_%s_name' % k for k in ANIMALS}


def entry_key(z):
    return z['NeedZoneId'] & 0xFFFFFFFF, z['NeedZoneScheduleIndex'], z['AnimalTypeLocalizationName']


def s32(v):
    return v - (1 << 32) if v >= 1 << 31 else v


def species_name(loc):
    key = loc[len('animal_'):-len('_name')] if loc else ''
    return animal_name(key) if key else '?'


# ---------------------------------------------------------------- files and folders

def _documents_dir():
    """The real Documents folder (may be redirected, e.g. to OneDrive)."""
    try:
        guid = uuid.UUID('FDD39AD0-238F-46AF-ADB4-6C85480369C7').bytes_le   # FOLDERID_Documents
        path = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.c_char_p(guid), 0, None, ctypes.byref(path)) == 0:
            res = path.value
            ctypes.windll.ole32.CoTaskMemFree(path)
            return res
    except (AttributeError, OSError):
        pass
    return os.path.join(os.path.expanduser('~'), 'Documents')


def find_save_dir():
    """Newest save folder (one per account) that contains found_need_zones_adf."""
    cands = []
    for docs in dict.fromkeys([_documents_dir(), os.path.join(os.path.expanduser('~'), 'Documents')]):
        base = os.path.join(docs, 'Avalanche Studios', 'COTW', 'Saves')
        if os.path.isdir(base):
            cands += [os.path.join(base, d) for d in os.listdir(base)
                      if os.path.exists(os.path.join(base, d, NZ_FILE))]
    return max(cands, key=lambda d: os.path.getmtime(os.path.join(d, NZ_FILE))) if cands else None


def game_running():
    return find_pid(GAME_EXE) is not None


def reserves_in_save(save_dir):
    out = []
    for n in os.listdir(save_dir):
        if n.startswith('animal_population_') and n[18:].isdigit():
            out.append(int(n[18:]))
    return sorted(out)


def cached_reserves():
    if not os.path.isdir(APP_DIR):
        return []
    return sorted(int(n[7:-5]) for n in os.listdir(APP_DIR) if n.startswith('memory_') and n.endswith('.json'))


def _read_json(path, default):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)


def load_species():
    sp = _read_json(os.path.join(BUNDLE_DIR, 'species.json'), {})
    sp.update(_read_json(os.path.join(APP_DIR, 'species.json'), {}))
    return sp


def save_learned_species(species):
    _write_json(os.path.join(APP_DIR, 'species.json'), species)


# ---------------------------------------------------------------- reading the save

def population_usage(save_dir, rid):
    """Returns {zone_id: {(species, slot), ...}} and {species: slot count}."""
    pop = load_adf_root(os.path.join(save_dir, 'animal_population_%d' % rid))
    uses = collections.defaultdict(set)
    slots = {}
    for p in pop['Populations']:
        for g in p['Groups']:
            zl = g['NeedZonePathGuids']
            slots.setdefault(p['NameHashId'], len(zl))
            for k, zid in enumerate(zl):
                uses[zid].add((p['NameHashId'], k))
    return uses, slots


def known_slots(zones, uses):
    """From zones the player discovered: {species: {slot: (NeedType, start)}} and {species: loc hash}."""
    sched = collections.defaultdict(dict)
    loc = {}
    for z in zones:
        if not z['DiscoveredGroups']:
            continue
        k = z['NeedZoneScheduleIndex']
        for sp, slot in uses.get(z['NeedZoneId'] & 0xFFFFFFFF, ()):
            if slot == k:
                sched[sp][k] = (z['NeedType'], z['NeedZoneStartTimeHours'])
                loc[sp] = z['AnimalTypeLocalizationName']
    return sched, loc


def load_nz(save_dir):
    with open(os.path.join(save_dir, NZ_FILE), 'rb') as fh:
        return NeedZoneFile(fh.read())


# ---------------------------------------------------------------- reading memory

def _row(d, q):
    if q < 0 or q + ROW > len(d) or d[q + 16:q + 40] != EMPTY_AABB:
        return None
    st = struct.unpack_from('<f', d, q + 8)[0]
    if not 0 <= st < 24:
        return None
    return d[q], st          # only the lowest byte of the type is reliable


def _tables(data):
    out, seen = [], set()
    i = data.find(EMPTY_AABB)
    while i >= 0:
        q = i - 16
        if q not in seen and _row(data, q):
            s = q
            while _row(data, s - ROW):
                s -= ROW
            rows = []
            while _row(data, s):
                rows.append(_row(data, s))
                seen.add(s)
                s += ROW
            st = [r[1] for r in rows]
            if len(rows) >= 4 and st[0] == 0 and st == sorted(st) and all(x == int(x) for x in st):
                out.append((tuple(int(x) for x in st), tuple(r[0] for r in rows)))
        i = data.find(EMPTY_AABB, i + 1)
    return out


def _paths(data, needle, found):
    n = len(data) // 4 - 16
    if n <= 0:
        return
    a = np.frombuffer(data, dtype=np.uint32, count=n + 16)
    f = a.view(np.float32)
    idx = np.nonzero(np.isin(a[:n], needle))[0]
    if not len(idx):
        return
    cnt = a[idx + 3]
    ok = (cnt > 0) & (cnt < 100000) & (cnt == a[idx + 6]) & ((a[idx + 4] | a[idx + 5]) != 0)
    mn = np.stack([f[idx + 8], f[idx + 9], f[idx + 10]], 1)
    mx = np.stack([f[idx + 11], f[idx + 12], f[idx + 13]], 1)
    with np.errstate(invalid='ignore', over='ignore'):
        ext = mx - mn
        ok &= np.all(np.isfinite(mn) & np.isfinite(mx), 1)
        ok &= np.all((ext > 0) & (ext < 5000), 1) & np.all(np.abs(mn) < 50000, 1)
    for j in np.nonzero(ok)[0]:
        c = (mn[j] + mx[j]) / 2
        found[int(a[idx[j]])][(float(c[0]), float(c[1]), float(c[2]))] += 1


def scan_memory(ids, progress=None):
    """One pass over the game's memory. progress(fraction 0..1) is called along the way."""
    proc = Process(GAME_EXE)
    try:
        total = sum(size for _, size in proc.regions()) or 1
        needle = np.array(sorted(ids), dtype=np.uint32)
        found = collections.defaultdict(collections.Counter)
        tables = collections.Counter()
        done = 0
        for _base, data in proc.snapshot():
            _paths(data, needle, found)
            tables.update(_tables(data))
            done += len(data)
            if progress:
                progress(min(done / total, 1.0))
    finally:
        proc.close()
    pos = {zid: c.most_common(1)[0][0] for zid, c in found.items()}
    return pos, list(tables)


def scan(save_dir, progress=None):
    """Detects the loaded reserve, reads it and writes the cache. Returns (reserve, zones found, zones total)."""
    ids = {}
    for rid in reserves_in_save(save_dir):
        uses, _ = population_usage(save_dir, rid)
        for zid in uses:
            ids.setdefault(zid, rid)
    if not ids:
        raise RuntimeError(T('err_no_pop'))
    pos, tables = scan_memory(set(ids), progress)
    hits = collections.Counter(ids[z] for z in pos)
    if not hits:
        raise RuntimeError(T('err_no_zones'))
    rid = hits.most_common(1)[0][0]
    uses, _ = population_usage(save_dir, rid)
    mine = {z: p for z, p in pos.items() if z in uses}
    if len(mine) < len(uses) // 2:
        raise RuntimeError(T('err_partial', found=len(mine), total=len(uses)))
    _write_json(os.path.join(APP_DIR, 'memory_%d.json' % rid),
                {'pos': {str(k): v for k, v in mine.items()}, 'tables': tables})
    return rid, len(mine), len(uses)


def load_cache(rid):
    c = _read_json(os.path.join(APP_DIR, 'memory_%d.json' % rid), None)
    if c is None:
        return None, None
    return ({int(k): tuple(v) for k, v in c['pos'].items()},
            [(tuple(a), tuple(b)) for a, b in c['tables']])


# ---------------------------------------------------------------- matching schedules

def fits(table, known):
    st, ty = table
    return all(k < len(st) and st[k] == s and ty[k] == t for k, (t, s) in known.items())


def resolve_schedules(species, slots, known, tables):
    """Assigns a schedule to each species: stored, or unique from memory. Returns (plan, reasons)."""
    plan, why = {}, {}
    for sp, n in slots.items():
        info = species.get(str(sp), {})
        if 'starts' in info:
            t = (tuple(info['starts']), tuple(info['types']))
            if len(t[0]) == n and fits(t, known.get(sp, {})):
                plan[sp] = t
            else:
                why[sp] = 'times_mismatch'
    used = set(plan.values())
    for sp, n in slots.items():
        if sp in plan or sp in why:
            continue
        cand = [t for t in tables if len(t[0]) == n and t not in used and fits(t, known.get(sp, {}))]
        if len(cand) == 1 and known.get(sp):
            plan[sp] = cand[0]
            used.add(cand[0])
            species.setdefault(str(sp), {}).update(starts=list(cand[0][0]), types=list(cand[0][1]), learned=True)
        else:
            why[sp] = 'times_unknown'
    return plan, why


# ---------------------------------------------------------------- overview and entries

class Reserve:
    """Everything needed for one reserve (from the save and the cache)."""

    def __init__(self, save_dir, rid):
        self.save_dir, self.rid = save_dir, rid
        self.pos, self.tables = load_cache(rid)
        if self.pos is None:
            raise RuntimeError(T('err_not_scanned', rid=rid))
        self.species = load_species()
        self.uses, self.slots = population_usage(save_dir, rid)
        nz = load_nz(save_dir)
        res = nz.reserve(rid, False)
        zones = res['NeedZoneData'] if res else []
        self.player_zones = [z for z in zones if z['DiscoveredGroups']]
        self.tool_keys = {entry_key(z) for z in zones if not z['DiscoveredGroups']}
        self.tool_count = len(zones) - len(self.player_zones)
        known, self.loc_seen = known_slots(self.player_zones, self.uses)
        self.plan, self.why = resolve_schedules(self.species, self.slots, known, self.tables)
        if any(v.get('learned') for v in self.species.values() if isinstance(v, dict)):
            save_learned_species(self.species)

    def loc_name(self, sp):
        info = self.species.get(str(sp), {})
        if 'loc' in info:
            return info['loc']
        h = self.loc_seen.get(sp)
        return LOC_BY_HASH.get(h) if h is not None else None

    def candidates(self):
        """All possible tool entries: dicts with sp, need, key, present (already added), entry (without MapIconId).
        Zones the player discovered are counted in self.own[(species, need)]."""
        have = {entry_key(z) for z in self.player_zones}
        mine = set(have)
        self.own = collections.Counter()
        out = []
        for zid in sorted(self.uses):
            if zid not in self.pos:
                continue
            x, y, zc = self.pos[zid]
            for sp, k in sorted(self.uses[zid]):
                loc = self.loc_name(sp)
                if sp not in self.plan or loc is None:
                    continue
                loc_h = hashlittle(loc)
                st, ty = self.plan[sp]
                key = (zid, k, loc_h)
                if key in have:
                    if key in mine:
                        mine.discard(key)
                        self.own[(sp, ty[k])] += 1
                    continue
                have.add(key)
                out.append({'sp': sp, 'need': ty[k], 'key': key, 'present': key in self.tool_keys, 'entry': {
                    'Position': {'X': x, 'Y': y, 'Z': zc}, 'NeedZoneId': s32(zid), 'NeedType': ty[k],
                    'MapIconId': 0, 'NeedZoneStartTimeHours': float(st[k]),
                    'NeedZoneEndTimeHours': float(st[k + 1] if k + 1 < len(st) else 0),
                    'AnimalTypeLocalizationName': loc_h, 'NeedZoneScheduleIndex': k,
                    'DiscoveredGroups': []}})
        return out

    def overview(self):
        """Table rows: [{sp, name, counts, present, own, status}] sorted by name.
        counts = addable by the tool, present = of those already added, own = discovered by the player (each {need: n}).
        status is a code: ready, name_unknown, times_unknown, times_mismatch."""
        counts = collections.defaultdict(collections.Counter)
        present = collections.defaultdict(collections.Counter)
        own = collections.defaultdict(collections.Counter)
        for c in self.candidates():
            counts[c['sp']][c['need']] += 1
            present[c['sp']][c['need']] += c['present']
        for (sp, need), n in self.own.items():
            own[sp][need] = n
        rows = []
        for sp in self.slots:
            loc = self.loc_name(sp)
            status = READY
            if loc is None:
                status = 'name_unknown'
            elif sp in self.why:
                status = self.why[sp]
            rows.append({'sp': sp, 'name': species_name(loc) if loc else T('species_n', n=sp),
                         'counts': dict(counts[sp]), 'present': dict(present[sp]), 'own': dict(own[sp]),
                         'status': status})
        return sorted(rows, key=lambda r: r['name'])


# ---------------------------------------------------------------- writing

def nz_targets(save_dir):
    """Root file plus every slot file identical to it (relative to the save folder)."""
    root = os.path.join(save_dir, NZ_FILE)
    with open(root, 'rb') as fh:
        root_bytes = fh.read()
    out = [NZ_FILE]
    slot_dir = os.path.join(save_dir, 'slots')
    if os.path.isdir(slot_dir):
        for s in sorted(os.listdir(slot_dir)):
            f = os.path.join(slot_dir, s, NZ_FILE)
            if os.path.exists(f):
                with open(f, 'rb') as fh:
                    if fh.read() == root_bytes:
                        out.append(os.path.join('slots', s, NZ_FILE))
    return out


def backup(save_dir):
    """Backs up all found_need_zones_adf files. Returns the backup folder."""
    dst = os.path.join(APP_DIR, 'backups', datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    for rel in [NZ_FILE] + [os.path.join('slots', s, NZ_FILE) for s in
                            (os.listdir(os.path.join(save_dir, 'slots')) if os.path.isdir(os.path.join(save_dir, 'slots')) else [])]:
        src = os.path.join(save_dir, rel)
        if os.path.exists(src):
            os.makedirs(os.path.dirname(os.path.join(dst, rel)), exist_ok=True)
            shutil.copy2(src, os.path.join(dst, rel))
    return dst


def list_backups():
    d = os.path.join(APP_DIR, 'backups')
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def restore_backup(save_dir, name=None):
    if game_running():
        raise RuntimeError(T('err_close_game'))
    names = list_backups()
    if not names:
        raise RuntimeError(T('err_no_backup'))
    src = os.path.join(APP_DIR, 'backups', name or names[-1])
    for root, _, files in os.walk(src):
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), src)
            shutil.copy2(os.path.join(root, f), os.path.join(save_dir, rel))
    return src


def apply(save_dir, rid, selection, mode='add'):
    """Changes the tool entries of a reserve. selection: {species: [need types]}.

    mode 'add':    add the chosen combinations (only missing ones), everything else stays
    mode 'remove': delete the tool entries of the chosen combinations, everything else stays
    mode 'clear':  delete all tool entries of the reserve
    Zones the player discovered are never changed. Returns (number changed, backup folder).
    """
    if mode not in ('add', 'remove', 'clear'):
        raise ValueError(mode)
    if game_running():
        raise RuntimeError(T('err_close_game'))
    r = Reserve(save_dir, rid)
    want = {int(sp): set(types) for sp, types in selection.items()}
    chosen = [c for c in r.candidates() if c['need'] in want.get(c['sp'], ())]

    nz = load_nz(save_dir)
    res = nz.reserve(rid)
    before = len(res['NeedZoneData'])
    if mode == 'clear':
        res['NeedZoneData'] = [z for z in res['NeedZoneData'] if z['DiscoveredGroups']]
    elif mode == 'remove':
        drop = {c['key'] for c in chosen}
        res['NeedZoneData'] = [z for z in res['NeedZoneData']
                               if z['DiscoveredGroups'] or entry_key(z) not in drop]
    else:
        icons = {z['MapIconId'] for rr in nz.data['NZData'] for z in rr['NeedZoneData']}
        for c in chosen:
            if c['present']:
                continue
            e = dict(c['entry'])
            icon = secrets.randbits(64)
            while icon in icons:
                icon = secrets.randbits(64)
            icons.add(icon)
            e['MapIconId'] = icon
            res['NeedZoneData'].append(e)
    changed = abs(len(res['NeedZoneData']) - before)
    if changed == 0:
        return 0, None

    raw, payload = nz.to_bytes()
    _, bad = check_chain(payload)
    check = NeedZoneFile(raw)
    if bad or len(check.reserve(rid)['NeedZoneData']) != len(res['NeedZoneData']):
        raise RuntimeError(T('err_check'))

    targets = nz_targets(save_dir)
    bdir = backup(save_dir)
    for rel in targets:
        dst = os.path.join(save_dir, rel)
        with open(dst + '.tmp', 'wb') as fh:
            fh.write(raw)
        os.replace(dst + '.tmp', dst)
    return changed, bdir
