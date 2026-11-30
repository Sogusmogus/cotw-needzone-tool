"""Command line for the Need Zone Scanner (same logic as the window, see needzones_core.py).

    python reveal_all.py scan              game running, reserve loaded: detect and read the reserve
    python reveal_all.py list N            species of reserve N with the number of zones per need
    python reveal_all.py apply N --all     game closed: add all known zones of reserve N
    python reveal_all.py apply N --clear   game closed: remove all tool zones of reserve N
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import needzones_core as core  # noqa: E402
from texts import T, need_name  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['scan', 'list', 'apply'])
    ap.add_argument('reserve', type=int, nargs='?')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--clear', action='store_true')
    ap.add_argument('--save', default=None, help='save folder (default: detected automatically)')
    args = ap.parse_args()
    save = args.save or core.find_save_dir()
    if not save:
        sys.exit(T('err_no_save'))

    if args.cmd == 'scan':
        rid, found, total = core.scan(save, lambda f: print('\r%3d %%' % (f * 100), end='', flush=True))
        print('\n' + T('cli_scanned', rid=rid, found=found, total=total))
    elif args.cmd == 'list':
        for row in core.Reserve(save, args.reserve).overview():
            print('%-28s %-18s %s' % (row['name'], T('status_' + row['status']),
                                      {need_name(k): v for k, v in sorted(row['counts'].items())}))
    else:
        if args.clear:
            n, bdir = core.apply(save, args.reserve, {}, 'clear')
        elif args.all:
            r = core.Reserve(save, args.reserve)
            n, bdir = core.apply(save, args.reserve,
                                 {row['sp']: [1, 2, 3] for row in r.overview() if row['status'] == core.READY}, 'add')
        else:
            sys.exit(T('cli_need_flag'))
        print(T('cli_changed', n=n, b=bdir))


if __name__ == '__main__':
    main()
