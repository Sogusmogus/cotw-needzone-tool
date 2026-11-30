"""Builds NeedZoneScanner.exe with PyInstaller (pip install pyinstaller numpy).

    python build_exe.py [--dist DIR]

The language of the exe is the LANG setting in tools/texts.py.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, 'tools')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dist', default=os.path.join(HERE, 'dist'))
    args = ap.parse_args()
    build = os.path.join(HERE, 'build')
    subprocess.check_call([
        sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onefile', '--noconsole',
        '--name', 'NeedZoneScanner',
        '--add-data', os.path.join(TOOLS, 'species.json') + os.pathsep + '.',
        '--paths', TOOLS,
        '--distpath', os.path.abspath(args.dist), '--workpath', build, '--specpath', build,
        os.path.join(TOOLS, 'needzone_gui.py')])
    print(os.path.join(os.path.abspath(args.dist), 'NeedZoneScanner.exe'))


if __name__ == '__main__':
    main()
