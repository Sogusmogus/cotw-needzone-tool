# Technical notes

## Why a save editor and not a game-file mod?
The in-game way to reveal need zones from a lookout is the skill effect `show_need_zone_in_range_on_map`
(in `settings/hp_settings/player_skills.bin`). The requirement to stand at a lookout tower and to own the skill
lives in the game code, not in that file. So instead this tool reads the zones from the running game and writes
them into the save. The game itself is not touched.

## Files
| File | Content |
|---|---|
| `tools/cotw_save.py` | Save container (SAVE/COMP + zlib), ADF reader, `NeedZoneFile` (byte-exact writer), `check_chain` |
| `tools/memscan.py` | Read process memory (ctypes, read-only) |
| `tools/needzones_core.py` | Scan, schedule matching, overview, add/remove, backups |
| `tools/needzone_gui.py` | Window (tkinter) → `NeedZoneScanner.exe` |
| `tools/texts.py` | All user-visible text, species names |
| `tools/species.json` | Known daily schedules and localization names per species |
| `tools/jhash.py` | Jenkins lookup3 (hash of the localization keys `animal_<species>_name`) |

## Save container
- 0x20-byte header: `SAVE` (u32 build, u32 payload length, 0) + `COMP` (0x101, length, 0), then one zlib stream.
- The payload has a 5-byte prefix, then an ADF v4 file.

## `found_need_zones_adf` (ADF v4)
- Layout: `NeedZoneSave_3 { u8 AlreadyConverted, NZData[] { u64 ReserveId, NeedZoneData[] } }`.
- One entry is 64 bytes:
  - Position Vec3 @0
  - NeedZoneId i32 @0xC
  - NeedType @0x10
  - MapIconId u64 @0x18
  - start/end hour f32 @0x20/@0x24
  - AnimalTypeLocalizationName @0x28
  - ScheduleIndex i8 @0x2C
  - DiscoveredGroups[] @0x30
- **Array header** `{u32 offset, u32 next, u32 count, u32 0}`:
  - `next` is the distance to the next pointer of the instance. The chain runs in address order, the last value is 0.
  - Empty arrays are `(0,0,0)` and are not part of the chain.
  - If `next` is wrong, the game crashes.
- **Chain head:** directly after the instance there is a u32 with the offset of the first `next` field
  (`0x0c` for `found_need_zones`, 0 if there are no pointers). If it is 0 although there are pointers, the game does
  not relocate them and crashes in the main menu.
- The instance table follows on the next 8-byte boundary.
- The game writes one entry per (zone, species, slot). Entries written by this tool have an empty
  `DiscoveredGroups` list; the game never writes empty lists. That is how the tool tells its entries apart.

## Where the zone data comes from
- `animal_population_N` (save): `Groups[].NeedZonePathGuids` = zone ids of a group. Index k = slot in the daily schedule.
- Game memory, path record (80 bytes):
  - Id @0, count @12/@24, pointer @16, AABB min @32 / max @44
  - center of the AABB = zone position.
- Game memory, daily schedule per species: rows of 56 bytes `{i32 NeedType, -1, f32 start, u32, empty AABB, 16x0}`.
  - End = start of the next slot, the last one ends at 0.
  - Only the lowest byte of the type is reliable.
  - Every schedule is checked against zones the player discovered.
- NeedType: 1 = feed, 2 = drink, 3 = rest (confirmed in game).
