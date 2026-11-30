"""Need Zone Scanner: window for scanning and adding need zones (singleplayer only)."""
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import needzones_core as core  # noqa: E402
from texts import T, need_name, reserve_name  # noqa: E402

LAG_HINT = 1000
NEEDS = (1, 2, 3)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(T('title'))
        self.geometry('1100x640')
        self.minsize(640, 480)
        self.save_dir = core.find_save_dir()
        self.reserve = None
        self.vars = {}            # (species, need) -> BooleanVar
        self.counts = {}          # (species, need) -> addable by the tool
        self.present = {}         # (species, need) -> already added by the tool
        self.events = queue.Queue()
        self.scanning = False
        self._build()
        self._refresh_reserves()
        self._poll_game()
        self.after(100, self._drain_events)

    def _info(self, text):
        messagebox.showinfo(T('app'), text)

    def _error(self, text):
        messagebox.showerror(T('app'), text)

    def _ask(self, text):
        return messagebox.askyesno(T('app'), text)

    # ------------------------------------------------------------ layout
    def _build(self):
        pad = {'padx': 10, 'pady': 4}
        top = ttk.LabelFrame(self, text=T('box_status'))
        top.pack(fill='x', **pad)
        self.lbl_save = ttk.Label(top, text=T('save', p=self.save_dir or T('not_found')))
        self.lbl_save.pack(anchor='w', padx=8)
        self.lbl_game = ttk.Label(top, text=T('game_unknown'))
        self.lbl_game.pack(anchor='w', padx=8)
        row = ttk.Frame(top)
        row.pack(fill='x', padx=8, pady=4)
        self.btn_scan = ttk.Button(row, text=T('btn_scan'), command=self._scan)
        self.btn_scan.pack(side='left')
        self.progress = ttk.Progressbar(row, length=300, maximum=1.0)
        self.progress.pack(side='left', padx=10)
        self.lbl_scan = ttk.Label(row, text=T('scan_hint'))
        self.lbl_scan.pack(side='left')

        mid = ttk.LabelFrame(self, text=T('box_select'))
        mid.pack(fill='both', expand=True, **pad)
        sel = ttk.Frame(mid)
        sel.pack(fill='x', padx=8, pady=4)
        ttk.Label(sel, text=T('reserve')).pack(side='left')
        self.cmb = ttk.Combobox(sel, state='readonly', width=40)
        self.cmb.pack(side='left', padx=6)
        self.cmb.bind('<<ComboboxSelected>>', lambda e: self._load_reserve())
        ttk.Button(sel, text=T('all'), command=lambda: self._set_all(True)).pack(side='left', padx=(20, 2))
        ttk.Button(sel, text=T('none'), command=lambda: self._set_all(False)).pack(side='left')

        canvas = tk.Canvas(mid, highlightthickness=0)
        sb = ttk.Scrollbar(mid, orient='vertical', command=canvas.yview)
        self.table = ttk.Frame(canvas)
        self.table.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.create_window((0, 0), window=self.table, anchor='nw')
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side='left', fill='both', expand=True, padx=8)
        sb.pack(side='right', fill='y')

        bot = ttk.Frame(self)
        bot.pack(fill='x', **pad)
        self.lbl_sum = ttk.Label(bot, text='')
        self.lbl_sum.pack(anchor='w')
        btns = ttk.Frame(bot)
        btns.pack(fill='x', pady=4)
        self.btn_apply = ttk.Button(btns, text=T('btn_add'), command=self._add)
        self.btn_apply.pack(side='left')
        self.btn_del = ttk.Button(btns, text=T('btn_remove'), command=self._remove_selected)
        self.btn_del.pack(side='left', padx=6)
        self.btn_clear = ttk.Button(btns, text=T('btn_clear'), command=self._clear)
        self.btn_clear.pack(side='left')
        ttk.Button(btns, text=T('btn_restore'), command=self._restore).pack(side='left', padx=6)
        ttk.Label(bot, text=T('help'), foreground='gray').pack(anchor='w')

    # ------------------------------------------------------------ reserve / table
    def _refresh_reserves(self, select=None):
        rids = core.cached_reserves()
        self.rids = rids
        self.cmb['values'] = [reserve_name(r) for r in rids]
        if not rids:
            self._clear_table(T('no_reserve'))
            return
        idx = rids.index(select) if select in rids else 0
        self.cmb.current(idx)
        self._load_reserve()

    def _clear_table(self, text=''):
        for w in self.table.winfo_children():
            w.destroy()
        self.vars.clear()
        self.counts.clear()
        self.present.clear()
        if text:
            ttk.Label(self.table, text=text).grid(row=0, column=0, padx=4, pady=8)
        self._update_sum()

    def _load_reserve(self):
        if not self.save_dir or self.cmb.current() < 0:
            return
        rid = self.rids[self.cmb.current()]
        try:
            self.reserve = core.Reserve(self.save_dir, rid)
            rows = self.reserve.overview()
        except Exception as e:  # noqa: BLE001
            self.reserve = None
            self._clear_table(T('error', e=e))
            return
        self._clear_table()
        bold = ('Segoe UI', 9, 'bold')
        ttk.Label(self.table, text=T('col_species'), font=bold).grid(row=0, column=0, sticky='w', padx=6, pady=2)
        for j, need in enumerate(NEEDS):
            ttk.Label(self.table, text=T('col_need', need=need_name(need)), font=bold).grid(
                row=0, column=1 + 2 * j, columnspan=2, sticky='w', padx=6, pady=2)
        ttk.Label(self.table, text=T('col_status'), font=bold).grid(row=0, column=7, sticky='w', padx=6, pady=2)
        for i, row in enumerate(rows, 1):
            ready = row['status'] == core.READY
            ttk.Label(self.table, text=row['name']).grid(row=i, column=0, sticky='w', padx=6)
            for j, need in enumerate(NEEDS):
                n = row['counts'].get(need, 0)          # addable by the tool
                have = row['present'].get(need, 0)      # of those already added
                own = row['own'].get(need, 0)           # discovered by the player
                missing = n - have
                v = tk.BooleanVar(value=False)
                cb = ttk.Checkbutton(self.table, text='%d/%d' % (own + have, own + n), variable=v,
                                     command=self._update_sum)
                if n == 0 or not ready:
                    cb.state(['disabled'])
                cb.grid(row=i, column=1 + 2 * j, sticky='w', padx=(6, 0))
                if own + n == 0:
                    detail, color = '', 'gray'
                elif missing == 0:
                    detail, color = T('complete'), 'green'
                else:
                    detail, color = T('missing', n=missing), '#b06000'
                if own and own + n:
                    detail += T('own', n=own)
                ttk.Label(self.table, text=detail, foreground=color).grid(row=i, column=2 + 2 * j, sticky='w',
                                                                         padx=(2, 12))
                self.vars[(row['sp'], need)] = v
                self.counts[(row['sp'], need)] = n
                self.present[(row['sp'], need)] = have
            ttk.Label(self.table, text=T('status_' + row['status']),
                      foreground='green' if ready else 'gray').grid(row=i, column=7, sticky='w', padx=6)
        self._update_sum()

    def _set_all(self, on):
        for key, v in self.vars.items():
            if self.counts[key] and self.reserve and key[0] not in self.reserve.why:
                v.set(on)
        self._update_sum()

    def _selection(self):
        sel = {}
        for (sp, need), v in self.vars.items():
            if v.get():
                sel.setdefault(sp, []).append(need)
        return sel

    def _update_sum(self):
        sel = [k for k, v in self.vars.items() if v.get()]
        new = sum(self.counts[k] - self.present[k] for k in sel)
        gone = sum(self.present[k] for k in sel)
        cur = self.reserve.tool_count if self.reserve else 0
        own = len(self.reserve.player_zones) if self.reserve else 0
        txt = T('sum', own=own, tool=cur, new=new, gone=gone)
        if own + cur + new > LAG_HINT:
            txt += '\n' + T('lag', n=LAG_HINT)
        self.lbl_sum.config(text=txt)

    # ------------------------------------------------------------ actions
    def _poll_game(self):
        running = core.game_running()
        self.lbl_game.config(text=T('game_running') if running else T('game_closed'))
        if not self.scanning:
            self.btn_scan.state(['!disabled'] if running else ['disabled'])
        for b in (self.btn_apply, self.btn_del, self.btn_clear):
            b.state(['disabled'] if running else ['!disabled'])
        self.after(2000, self._poll_game)

    def _scan(self):
        if not self.save_dir:
            self._error(T('err_no_save'))
            return
        self.scanning = True
        self.btn_scan.state(['disabled'])
        self.lbl_scan.config(text=T('scanning'))

        def work():
            try:
                res = core.scan(self.save_dir, lambda f: self.events.put(('progress', f)))
                self.events.put(('done', res))
            except Exception as e:  # noqa: BLE001
                self.events.put(('error', str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _drain_events(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == 'progress':
                    self.progress['value'] = val
                    self.lbl_scan.config(text=T('scanning_pct', p=val * 100))
                elif kind == 'done':
                    rid, found, total = val
                    self.scanning = False
                    self.progress['value'] = 1.0
                    self.lbl_scan.config(text=T('scan_done', rid=rid, found=found, total=total))
                    self._refresh_reserves(select=rid)
                elif kind == 'error':
                    self.scanning = False
                    self.progress['value'] = 0
                    self.lbl_scan.config(text=T('scan_failed'))
                    messagebox.showerror(T('scan_title'), val)
        except queue.Empty:
            pass
        self.after(150, self._drain_events)

    def _run_write(self, selection, mode):
        if not self.reserve:
            return
        try:
            n, bdir = core.apply(self.save_dir, self.reserve.rid, selection, mode)
        except Exception as e:  # noqa: BLE001
            self._error(str(e))
            return
        if n == 0:
            self._info(T('nothing'))
        else:
            self._info(T('done', what=T('done_' + mode), n=n, rid=self.reserve.rid, b=bdir))
        self._load_reserve()

    def _add(self):
        sel = self._selection()
        if not sel:
            self._info(T('tick_first'))
            return
        self._run_write(sel, 'add')

    def _remove_selected(self):
        sel = self._selection()
        if not sel:
            self._info(T('tick_first_del'))
            return
        if self._ask(T('ask_remove')):
            self._run_write(sel, 'remove')

    def _clear(self):
        if self._ask(T('ask_clear')):
            self._run_write({}, 'clear')

    def _restore(self):
        if not core.list_backups():
            self._info(T('no_backup_yet'))
            return
        if not self._ask(T('ask_restore', b=core.list_backups()[-1])):
            return
        try:
            src = core.restore_backup(self.save_dir)
        except Exception as e:  # noqa: BLE001
            self._error(str(e))
            return
        self._info(T('restored', p=src))
        self._load_reserve()


if __name__ == '__main__':
    App().mainloop()
