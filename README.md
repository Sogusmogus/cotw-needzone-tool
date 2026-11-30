# Need Zone Scanner for theHunter: Call of the Wild

Marks the need zones of a reserve as "discovered" in your save, so they show up on the map –
no lookout tower, no skill points, no walking to every zone. You choose per species which zones you
want: **Feed**, **Drink** and/or **Rest**.

**Singleplayer only.** The game itself is not modified. The tool only *reads* the game's memory and
writes a single file in your save (`found_need_zones_adf`), and it makes a backup before every change.

[Deutsche Anleitung](README.de.md)

## Download
Get `NeedZoneScanner.exe` from the [Releases](https://github.com/Sogusmogus/cotw-needzone-tool/releases) page. No installation needed.

> Windows SmartScreen or your antivirus may warn about the exe. It is an unsigned program packed with
> PyInstaller that reads another process's memory, which some scanners flag. The full source code is in
> this repository, and you can build the exe yourself (see below).

## Usage
1. **Back up your saves** once:
   `Documents\Avalanche Studios\COTW\Saves` (copy the whole folder somewhere safe).
2. **Scan (once per reserve).** Start the game and load the reserve in singleplayer. In the tool, click
   **"Scan reserve"**. This takes about 8 minutes (progress bar). The result is stored, so the tool does not
   need the game for this reserve again.
3. **Close the game.** Important: the game overwrites the save when it exits.
4. **Select.** Choose the reserve and tick the species/needs you want. Next to each box you see
   **on map / total**, counting zones you discovered yourself plus zones added by the tool,
   e.g. `3/51  48 missing (own 3)` or `48/48  complete`.
5. Click a button:
   - **"Add"** adds the ticked zones. Everything already on the map stays.
   - **"Delete selected"** removes only the ticked zones (added by the tool).
   - **"Remove all tool zones"** resets the reserve to your own discoveries.
   - **"Restore last backup"** undoes the last change.
6. Start the game. The zones are on the map.

Zones you discovered yourself are never changed or removed.
More than about 1000 entries per reserve can make the map slow to open – add only what you need.

Data and backups are stored in `%APPDATA%\NeedZoneScanner`.

## Limits
- Tested on **Te Awaroa National Park**. Other reserves should work the same way (scan once), but are untested –
  feedback welcome.
- A species can only be selected when its daily schedule is known: either it is in `tools/species.json`, or the
  scan found it unambiguously. For that you need to have discovered at least one zone of that species yourself.
- The tool detects the newest save folder automatically (Steam). Other setups may not be found.
- Game updates can change the memory or file layout. If something looks wrong, use "Restore last backup".

Use at your own risk.

## Command line and building
- `python tools/reveal_all.py scan | list N | apply N --all|--clear` uses the same logic as the window.
- Tests (only ever on **copies** of a save folder):
  - `python tools/test_roundtrip.py <copy>\found_need_zones_adf`
  - `python tools/test_core.py <copy> <second-copy> <reserve> <memory_N.json>`
- Build the exe: `pip install numpy pyinstaller`, then `python build_exe.py` → `dist\NeedZoneScanner.exe`.

How it works (file format, memory layout): see [TECHNICAL.md](TECHNICAL.md).

## License
MIT, see [LICENSE](LICENSE). Not affiliated with Avalanche Studios / Expansive Worlds.
