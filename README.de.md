# Need Zone Scanner für theHunter: Call of the Wild

Trägt die Need Zones eines Reviers als „entdeckt“ in deinen Spielstand ein, damit sie auf der Karte erscheinen.
Du brauchst keinen Aussichtsturm und keine Skillpunkte und musst nicht zu jeder Zone laufen. Du wählst pro Tierart
aus, welche Zonen du willst: **Feed** (Fressen), **Drink** (Trinken) und/oder **Rest** (Ruhen).

**Nur für den Singleplayer.** Das Spiel selbst wird nicht verändert. Das Tool *liest* nur den Spielspeicher und schreibt
eine einzige Datei in deinem Spielstand (`found_need_zones_adf`). Vor jeder Änderung legt es ein Backup an.

Die Oberfläche ist auf Englisch.

## Download
`NeedZoneScanner.exe` gibt es unter [Releases](https://github.com/Sogusmogus/cotw-needzone-tool/releases). Eine Installation ist nicht nötig.

> Windows SmartScreen oder der Virenscanner können vor der exe warnen. Sie ist nicht signiert, mit PyInstaller gepackt
> und liest den Speicher eines anderen Programms. Das melden manche Scanner. Der komplette Quellcode liegt hier,
> und du kannst die exe auch selbst bauen (siehe unten).

## Bedienung
1. **Spielstände einmal sichern:** den Ordner `Dokumente\Avalanche Studios\COTW\Saves` komplett woandershin kopieren.
2. **Scannen (einmal pro Revier).** Spiel starten und das Revier im Singleplayer laden. Im Tool auf **„Scan reserve“**
   klicken. Das dauert etwa 8 Minuten. Das Ergebnis wird gespeichert, danach braucht das Tool das Spiel für dieses
   Revier nicht mehr.
3. **Spiel beenden.** Das ist wichtig, weil das Spiel den Spielstand beim Beenden überschreibt.
4. **Auswählen.** Revier wählen und Häkchen setzen. Neben jedem Häkchen steht **on map / total** (auf der Karte / gesamt).
   Gezählt werden selbst entdeckte Zonen und solche vom Tool, z. B. `3/51  48 missing (own 3)`.
5. Knopf drücken:
   - **„Add“** trägt die angehakten Zonen ein. Was schon auf der Karte ist, bleibt erhalten.
   - **„Delete selected“** entfernt nur die angehakten Zonen, die vom Tool stammen.
   - **„Remove all tool zones“** setzt das Revier auf deine eigenen Entdeckungen zurück.
   - **„Restore last backup“** macht die letzte Änderung rückgängig.
6. Spiel starten. Die Zonen sind auf der Karte.

Selbst entdeckte Zonen werden nie verändert oder gelöscht.
Mehr als etwa 1000 Einträge pro Revier können die Karte beim Öffnen verlangsamen. Trag also nur ein, was du brauchst.

Daten und Backups liegen in `%APPDATA%\NeedZoneScanner`.

## Grenzen
- Getestet mit **Te Awaroa National Park**. Andere Reviere sollten genauso funktionieren (einmal scannen),
  sind aber noch ungetestet. Rückmeldungen sind willkommen.
- Eine Tierart ist nur wählbar, wenn ihr Tagesplan bekannt ist, also in `tools/species.json` steht oder beim Scan
  eindeutig erkannt wurde. Dafür musst du mindestens eine Zone dieser Art selbst entdeckt haben.
- Spiel-Updates können das Format ändern. Wenn etwas komisch aussieht: „Restore last backup“.

Nutzung auf eigene Gefahr.

## Selbst bauen
`pip install numpy pyinstaller`, dann `python build_exe.py`. Die exe landet in `dist\NeedZoneScanner.exe`.

Lizenz: MIT, siehe [LICENSE](LICENSE). Keine Verbindung zu Avalanche Studios / Expansive Worlds.
