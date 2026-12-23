import argparse
import ctypes
from datetime import datetime, timedelta, timezone
import os
import re
import struct
import sys
import tkinter as tk
from tkinter import filedialog, font, messagebox, simpledialog

APP_VERSION = "vB27.1.12"
APP_USER_MODEL_ID = "InfoLight.NoteBook.App.27"

FILE_TYPES = [
    ("Dokumenty InfoLight", "*.il_doc *.il_odt *.il_note"),
    ("Kod InfoLight (*.il_code)", "*.il_code"),
    ("Dane i konfiguracja InfoLight (*.il_data, *.il_conf)", "*.il_data *.il_conf"),
    ("Skrypty Python / PYE (*.pye, *.py, *.pyw, *.pyi)", "*.pye *.py *.pyw *.pyi"),
    ("Pliki tekstowe (*.txt)", "*.txt"),
    ("Wszystkie pliki (*.*)", "*.*"),
]

def get_base_dir():
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

def set_windows_app_id(app_id):
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass

def _render_icon_layer(size):
    pixels = bytearray()
    margin = max(2, size // 8)
    px = max(3, int(size * 0.22))
    py = max(3, int(size * 0.18))
    step = max(2, size // 7)
    lh = max(1, size // 16)

    for y in range(size - 1, -1, -1):
        for x in range(size):
            in_corner = (
                (x < margin and y < margin)
                or (x >= size - margin and y < margin)
                or (x < margin and y >= size - margin)
                or (x >= size - margin and y >= size - margin)
            )
            if in_corner:
                pixels.extend((0, 0, 0, 0))
            elif px <= x <= size - px - 1 and py <= y <= size - py - 1:
                ry = y - py
                is_line = (
                    ry >= step
                    and (ry % step) < lh
                    and (px + max(2, size // 10)) <= x <= (size - px - max(2, size // 10) - 1)
                )
                if is_line:
                    pixels.extend((210, 118, 25, 255))
                else:
                    pixels.extend((255, 255, 255, 255))
            else:
                pixels.extend((45, 192, 251, 255))

    and_row = ((size + 31) // 32) * 4
    and_mask = b"\x00" * (and_row * size)
    hdr = struct.pack(
        "<IIIHHIIIIII",
        40,
        size,
        size * 2,
        1,
        32,
        0,
        len(pixels) + len(and_mask),
        0,
        0,
        0,
        0,
    )
    return hdr + bytes(pixels) + and_mask

def ensure_multi_res_ico(ico_path):
    if os.path.exists(ico_path) and os.path.getsize(ico_path) > 100:
        return ico_path
    try:
        os.makedirs(os.path.dirname(os.path.abspath(ico_path)), exist_ok=True)
        sizes = [16, 32, 48, 64]
        layers = [_render_icon_layer(s) for s in sizes]
        header = struct.pack("<HHH", 0, 1, len(sizes))
        off = 6 + 16 * len(sizes)
        entries = bytearray()
        for s, d in zip(sizes, layers):
            entries.extend(struct.pack("<BBBBHHII", s, s, 0, 0, 1, 32, len(d), off))
            off += len(d)
        with open(ico_path, "wb") as f:
            f.write(header + bytes(entries) + b"".join(layers))
        return ico_path
    except Exception:
        return None

def normalize_color(val):
    v = val.strip().strip('"').strip("'")
    if v.startswith("#"):
        hex_part = re.sub(r"[^0-9a-fA-F]", "", v[1:])
        if len(hex_part) >= 6:
            return "#" + hex_part[:6]
        if len(hex_part) == 3:
            return "#" + "".join(c * 2 for c in hex_part)
    return v or None

def parse_style_tokens(raw_style):
    s = raw_style.strip().strip('"').strip("'")
    styles = set()
    up = s.upper()
    if "#B" in up:
        styles.add("bold")
    if "#I" in up:
        styles.add("italic")
    if "#U" in up:
        styles.add("underline")
    if "#S" in up:
        styles.add("overstrike")
    for part in re.split(r"[,;\s]+", s):
        p = part.strip().lower()
        if p in ("bold", "italic", "underline", "overstrike"):
            styles.add(p)
    return styles

def _last_sunday(year, month):
    if month == 12:
        nm = datetime(year + 1, 1, 1)
    else:
        nm = datetime(year, month + 1, 1)
    ld = nm - timedelta(days=1)
    return ld - timedelta(days=(ld.weekday() + 1) % 7)

def resolve_timezone(tz_name):
    clean = tz_name.strip()
    now_utc = datetime.now(timezone.utc)
    y = now_utc.year
    eu_start = _last_sunday(y, 3).replace(hour=1, tzinfo=timezone.utc)
    eu_end = _last_sunday(y, 10).replace(hour=1, tzinfo=timezone.utc)
    is_dst = eu_start <= now_utc < eu_end

    aliases = {
        "UTC": timezone.utc,
        "GMT": timezone.utc,
        "Europe/Warsaw": timezone(timedelta(hours=2 if is_dst else 1), name="CEST" if is_dst else "CET"),
        "Europe/Berlin": timezone(timedelta(hours=2 if is_dst else 1), name="CEST" if is_dst else "CET"),
        "Europe/London": timezone(timedelta(hours=1 if is_dst else 0), name="BST" if is_dst else "GMT"),
        "America/New_York": timezone(timedelta(hours=-4 if is_dst else -5), name="EDT" if is_dst else "EST"),
    }
    if clean in aliases:
        return aliases[clean]

    m = re.match(r"^(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?$", clean, re.IGNORECASE)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hrs = int(m.group(2))
        mins = int(m.group(3) or 0)
        return timezone(timedelta(hours=sign * hrs, minutes=sign * mins))
    return None

def convert_timezone_moment(spec):
    parts = [p.strip() for p in spec.split("|")]
    if len(parts) < 2:
        return f"[TZ:{spec}]"
    tz = resolve_timezone(parts[1])
    if not tz:
        return f"[TZ:{parts[1]}]"
    try:
        dt = datetime.fromisoformat(parts[0])
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=resolve_timezone("Europe/Warsaw") or timezone.utc)
        return dt.astimezone(tz).strftime("%Y-%m-%d %H:%M (%Z)")
    except Exception:
        return f"[TZ:{spec}]"

class NoteBookApp:
    TOKEN_RE = re.compile(
        r'(\[\[(?:CHECKBOX|ENTRY|BUTTON|TZ):[^\]]+\]\]|\{\{TZ:[^}]+\}\}|\{(?:front|color|size|style)=[^}]+\}|\{/(?:front|color|size|style)\})'
    )

    def __init__(self, root, args):
        self.root = root
        self.args = args
        self.current_file = args.file
        self.encoding = args.encoding or "utf-8"
        self.is_modified = False
        self.form_mode = bool(args.form)
        self.dark_mode = bool(args.dark)
        self.readonly_mode = bool(args.readonly)
        self.hex_mode = bool(args.hex)
        self.raw_source = ""
        self.embedded = []
        self._last_idx = "1.0"
        self._fmt_tags = {}

        self.root.title(f"InfoLight NoteBook {APP_VERSION}")
        self.root.geometry("960x640")

        ico = ensure_multi_res_ico(os.path.join(get_base_dir(), "icon.ico"))
        if ico and os.name == "nt":
            try:
                self.root.iconbitmap(default=ico)
            except Exception:
                pass

        self._build_menu()
        self._build_editor()
        self._build_statusbar()
        self._apply_theme()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        if self.current_file and os.path.isfile(self.current_file):
            self._load_file(self.current_file)
        else:
            if args.autotime:
                self.text.insert("1.0", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            if args.cursor:
                self.root.after(60, lambda: self._apply_initial_cursor(args.cursor))
            if self.form_mode:
                self._render_view()

    def _apply_initial_cursor(self, pos):
        try:
            self.text.focus_set()
            self.text.mark_set(tk.INSERT, pos)
            self.text.see(tk.INSERT)
            self._update_status()
        except Exception:
            pass

    def _build_menu(self):
        mb = tk.Menu(self.root)

        fm = tk.Menu(mb, tearoff=0)
        fm.add_command(label="Nowy", accelerator="Ctrl+N", command=self.new_file)
        fm.add_command(label="Otwórz...", accelerator="Ctrl+O", command=self.open_file)
        fm.add_command(label="Zapisz", accelerator="Ctrl+S", command=self.save_file)
        fm.add_command(label="Zapisz jako...", accelerator="Ctrl+Shift+S", command=self.save_file_as)
        fm.add_separator()
        fm.add_command(label="Zakończ", command=self._on_close)
        mb.add_cascade(label="Plik", menu=fm)

        em = tk.Menu(mb, tearoff=0)
        em.add_command(label="Cofnij", accelerator="Ctrl+Z", command=lambda: self.text.event_generate("<<Undo>>"))
        em.add_command(label="Ponów", accelerator="Ctrl+Y", command=lambda: self.text.event_generate("<<Redo>>"))
        em.add_separator()
        em.add_command(label="Wytnij", accelerator="Ctrl+X", command=lambda: self.text.event_generate("<<Cut>>"))
        em.add_command(label="Kopiuj", accelerator="Ctrl+C", command=lambda: self.text.event_generate("<<Copy>>"))
        em.add_command(label="Wklej", accelerator="Ctrl+V", command=lambda: self.text.event_generate("<<Paste>>"))
        mb.add_cascade(label="Edycja", menu=em)

        fmt = tk.Menu(mb, tearoff=0)
        fmt.add_command(label='Czcionka {front="Caladea"}', command=lambda: self._wrap_tag('front="Caladea"', "front"))
        fmt.add_command(label="Kolor {color=blue}", command=lambda: self._wrap_tag("color=blue", "color"))
        fmt.add_command(label="Kolor HEX {color=#ffffff}", command=lambda: self._wrap_tag("color=#ffffff", "color"))
        fmt.add_command(label="Rozmiar {size=16}", command=lambda: self._wrap_tag("size=16", "size"))
        fmt.add_command(label='Pogrubienie {style="Bold"}', command=lambda: self._wrap_tag('style="Bold"', "style"))
        fmt.add_command(label='Pogrubienie + Kursywa {style="#B#I"}', command=lambda: self._wrap_tag('style="#B#I"', "style"))
        mb.add_cascade(label="Formatowanie", menu=fmt)

        ins = tk.Menu(mb, tearoff=0)
        lists_sub = tk.Menu(ins, tearoff=0)
        lists_sub.add_command(label="Punktowana (•)", command=lambda: self._apply_list("bullet"))
        lists_sub.add_command(label="Własnym znakiem...", command=self._apply_custom_bullet_list)
        lists_sub.add_command(label="Lista z Checkboxem (☑)", command=lambda: self._apply_list("checkbox"))
        lists_sub.add_separator()
        lists_sub.add_command(label="Numerowana (1. 2. 3.)", command=lambda: self._apply_list("num"))
        lists_sub.add_command(label="Literowa (a. b. c.)", command=lambda: self._apply_list("alpha"))
        lists_sub.add_command(label="Wielkie litery (A. B. C.)", command=lambda: self._apply_list("ALPHA"))
        ins.add_cascade(label="Punkty i listy", menu=lists_sub)
        ins.add_separator()
        ins.add_command(label="Pole wyboru (Checkbox)", command=self._insert_checkbox)
        ins.add_command(label="Pole tekstowe (Entry)", command=self._insert_entry)
        ins.add_command(label="Przycisk (Button)", command=self._insert_button)
        ins.add_command(label="Data i czas (F5)", command=lambda: self._insert_snippet(datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        ins.add_command(label="Strefa czasowa (Europe/Warsaw)", command=lambda: self._insert_snippet(f"{{{{TZ:{datetime.now().strftime('%Y-%m-%d %H:%M')}|Europe/Warsaw}}}}"))
        mb.add_cascade(label="Wstaw (.il_odt / .il_doc)", menu=ins)

        vm = tk.Menu(mb, tearoff=0)
        vm.add_command(label="Przełącz Podgląd / Źródło (Ctrl+R)", command=self.toggle_form_mode)
        vm.add_command(label="Tryb ciemny", command=self.toggle_dark_mode)
        vm.add_command(label="Podgląd HEX", command=self.toggle_hex_mode)
        vm.add_command(label="Tylko do odczytu", command=self.toggle_readonly)
        mb.add_cascade(label="Widok", menu=vm)

        self.root.config(menu=mb)
        self.root.bind("<Control-n>", lambda e: self.new_file())
        self.root.bind("<Control-o>", lambda e: self.open_file())
        self.root.bind("<Control-s>", lambda e: self.save_file())
        self.root.bind("<Control-S>", lambda e: self.save_file_as())
        self.root.bind("<Control-r>", lambda e: self.toggle_form_mode())
        self.root.bind("<F5>", lambda e: self._insert_snippet(datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    def _build_editor(self):
        frame = tk.Frame(self.root)
        frame.pack(fill=tk.BOTH, expand=True)
        ys = tk.Scrollbar(frame, orient=tk.VERTICAL)
        ys.pack(side=tk.RIGHT, fill=tk.Y)

        self.base_family = self.args.font or "Consolas"
        self.base_size = 11
        self.text = tk.Text(
            frame,
            wrap=tk.WORD,
            undo=True,
            font=(self.base_family, self.base_size),
            yscrollcommand=ys.set,
            padx=12,
            pady=10,
            insertwidth=2,
            insertborderwidth=0,
        )
        self.text.pack(fill=tk.BOTH, expand=True)
        ys.config(command=self.text.yview)

        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<KeyRelease>", self._update_status)
        self.text.bind("<ButtonRelease-1>", self._update_status)
        self.text.bind("<FocusOut>", lambda e: setattr(self, "_last_idx", self.text.index(tk.INSERT)))
        self.text.bind("<Return>", self._on_enter)

    def _build_statusbar(self):
        self.sb = tk.Frame(self.root, bd=1, relief=tk.SUNKEN, padx=8, pady=2)
        self.sb.pack(side=tk.BOTTOM, fill=tk.X)
        self.lbl_st = tk.Label(self.sb, text="Gotowy", anchor=tk.W)
        self.lbl_st.pack(side=tk.LEFT)
        self.lbl_cur = tk.Label(self.sb, text="Linia 1, Kol 1 | UTF-8 | Źródło", anchor=tk.E)
        self.lbl_cur.pack(side=tk.RIGHT)

    def _apply_theme(self):
        if self.dark_mode:
            bg, fg, ins, bar = "#1e1e1e", "#e6e6e6", "#ffffff", "#2b2b2b"
        else:
            bg, fg, ins, bar = "#ffffff", "#111111", "#000000", "#f2f2f2"
        self.text.config(bg=bg, fg=fg, insertbackground=ins)
        self.sb.config(bg=bar)
        self.lbl_st.config(bg=bar, fg=fg)
        self.lbl_cur.config(bg=bar, fg=fg)

    def _on_modified(self, e=None):
        if self.text.edit_modified():
            self.is_modified = True
            self._update_title()
            self.text.edit_modified(False)

    def _update_title(self):
        n = os.path.basename(self.current_file) if self.current_file else "Bez tytułu"
        self.root.title(f"{'*' if self.is_modified else ''}{n} - InfoLight NoteBook {APP_VERSION}")

    def _update_status(self, e=None):
        try:
            self._last_idx = self.text.index(tk.INSERT)
            l, c = self._last_idx.split(".")
            m = "Podgląd/Formularz" if self.form_mode else ("HEX" if self.hex_mode else "Źródło")
            self.lbl_cur.config(text=f"Linia {l}, Kol {int(c) + 1} | {self.encoding.upper()} | {m}")
        except Exception:
            pass

    def _wrap_tag(self, open_attr, close_name):
        if self.form_mode:
            self.toggle_form_mode()
        try:
            sel = self.text.get(tk.SEL_FIRST, tk.SEL_LAST)
            self.text.delete(tk.SEL_FIRST, tk.SEL_LAST)
            self.text.insert(tk.INSERT, f"{{{open_attr}}}{sel}{{/{close_name}}}")
        except tk.TclError:
            self.text.insert(tk.INSERT, f"{{{open_attr}}}{{/{close_name}}}")
            self.text.mark_set(tk.INSERT, f"{tk.INSERT}-{len(close_name) + 3}c")

    def _apply_custom_bullet_list(self):
        sym = simpledialog.askstring("Własny znak listy", "Podaj znak lub symbol punktu (np. ★, ➔, ✓):", parent=self.root)
        if sym:
            self._apply_list("custom", sym.strip())

    def _apply_list(self, kind, custom_sym="•"):
        if self.form_mode:
            self.toggle_form_mode()
        try:
            s_line = int(self.text.index(tk.SEL_FIRST).split(".")[0])
            e_line = int(self.text.index(tk.SEL_LAST).split(".")[0])
        except tk.TclError:
            s_line = e_line = int(self.text.index(tk.INSERT).split(".")[0])

        for idx, ln in enumerate(range(s_line, e_line + 1)):
            txt = self.text.get(f"{ln}.0", f"{ln}.end")
            if kind == "bullet":
                pref = "• "
            elif kind == "custom":
                pref = f"{custom_sym} "
            elif kind == "checkbox":
                pref = f"[[CHECKBOX:{txt.strip()}|0]]"
            elif kind == "num":
                pref = f"{idx + 1}. "
            elif kind == "alpha":
                pref = f"{chr(97 + (idx % 26))}. "
            else:
                pref = f"{chr(65 + (idx % 26))}. "
            self.text.delete(f"{ln}.0", f"{ln}.end")
            self.text.insert(f"{ln}.0", pref if kind == "checkbox" else pref + txt)

    def _on_enter(self, event):
        if self.form_mode or self.readonly_mode or self.hex_mode:
            return None
        ln = int(self.text.index(tk.INSERT).split(".")[0])
        line_txt = self.text.get(f"{ln}.0", f"{ln}.end")

        m_cb = re.match(r"^(\s*)\[\[CHECKBOX:([^|]*)\|[01]\]\]\s*$", line_txt)
        if m_cb:
            if not m_cb.group(2).strip():
                self.text.delete(f"{ln}.0", f"{ln}.end")
                return "break"
            self.text.insert(tk.INSERT, f"\n{m_cb.group(1)}[[CHECKBOX:|0]]")
            self.text.mark_set(tk.INSERT, f"{ln + 1}.end-3c")
            return "break"

        m_sym = re.match(r"^(\s*)([^\w\s]{1,3}|[0-9]+\.|[a-zA-Z]\.)\s+(.*)$", line_txt)
        if m_sym:
            indent, tok, body = m_sym.groups()
            if not body.strip():
                self.text.delete(f"{ln}.0", f"{ln}.end")
                return "break"
            if tok[:-1].isdigit():
                nxt = f"{int(tok[:-1]) + 1}."
            elif len(tok) == 2 and tok[0].isalpha() and tok[1] == ".":
                nxt = f"{chr(ord(tok[0]) + 1)}."
            else:
                nxt = tok
            self.text.insert(tk.INSERT, f"\n{indent}{nxt} ")
            return "break"
        return None

    def _get_fmt_tag(self, family, size, color, styles):
        key = (family, size, color, tuple(sorted(styles)))
        if key not in self._fmt_tags:
            tname = f"fmt_{len(self._fmt_tags)}"
            fnt = font.Font(
                family=family or self.base_family,
                size=size or self.base_size,
                weight="bold" if "bold" in styles else "normal",
                slant="italic" if "italic" in styles else "roman",
                underline=1 if "underline" in styles else 0,
                overstrike=1 if "overstrike" in styles else 0,
            )
            cfg = {"font": fnt}
            if color:
                cfg["foreground"] = color
            self.text.tag_configure(tname, **cfg)
            self._fmt_tags[key] = tname
        return self._fmt_tags[key]

    def _sync_source(self):
        if self.hex_mode:
            return
        if not self.form_mode:
            self.raw_source = self.text.get("1.0", "end-1c")
            return

        wmap = {str(w["widget"]): w for w in self.embedded}
        out = []
        for kind, val, _ in self.text.dump("1.0", "end-1c", text=True, window=True):
            if kind == "text":
                out.append(val)
            elif kind == "window" and val in wmap:
                w = wmap[val]
                if w["type"] == "CHECKBOX":
                    out.append(f"[[CHECKBOX:{w['label']}|{'1' if w['var'].get() else '0'}]]")
                elif w["type"] == "ENTRY":
                    out.append(f"[[ENTRY:{w['label']}|{w['var'].get().replace(']', '')}]]")
                elif w["type"] == "BUTTON":
                    out.append(f"[[BUTTON:{w['label']}|{w['action']}]]")
                elif w["type"] == "TZ":
                    out.append(w["raw"])
        self.raw_source = "".join(out)

    def _insert_snippet(self, snip):
        if self.readonly_mode or self.hex_mode:
            return
        if self.form_mode:
            self.toggle_form_mode()
        self.text.insert(self._last_idx or tk.INSERT, snip)

    def _insert_checkbox(self):
        l = simpledialog.askstring("Checkbox", "Etykieta:", parent=self.root)
        if l is not None:
            self._insert_snippet(f"[[CHECKBOX:{l}|0]]")

    def _insert_entry(self):
        l = simpledialog.askstring("Pole tekstowe", "Nazwa pola:", parent=self.root)
        if l is not None:
            self._insert_snippet(f"[[ENTRY:{l}|]]")

    def _insert_button(self):
        l = simpledialog.askstring("Przycisk", "Tekst przycisku:", parent=self.root)
        if l is not None:
            a = simpledialog.askstring("Akcja", "Komunikat lub URL:", parent=self.root) or ""
            self._insert_snippet(f"[[BUTTON:{l}|{a}]]")

    def _render_view(self):
        self.text.config(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.embedded.clear()
        font_st, col_st, size_st, sty_st = [], [], [], []

        for part in self.TOKEN_RE.split(self.raw_source):
            if not part:
                continue
            if part.startswith("{front=") and part.endswith("}"):
                font_st.append(part[7:-1].strip().strip('"').strip("'"))
            elif part == "{/front}":
                if font_st:
                    font_st.pop()
            elif part.startswith("{color=") and part.endswith("}"):
                col_st.append(normalize_color(part[7:-1]))
            elif part == "{/color}":
                if col_st:
                    col_st.pop()
            elif part.startswith("{size=") and part.endswith("}"):
                try:
                    size_st.append(int(re.sub(r"[^\d]", "", part[6:-1])))
                except Exception:
                    pass
            elif part == "{/size}":
                if size_st:
                    size_st.pop()
            elif part.startswith("{style=") and part.endswith("}"):
                sty_st.append(parse_style_tokens(part[7:-1]))
            elif part == "{/style}":
                if sty_st:
                    sty_st.pop()
            elif part.startswith("[[CHECKBOX:") and part.endswith("]]"):
                lbl, _, st = part[11:-2].partition("|")
                v = tk.BooleanVar(value=(st.strip() == "1"))
                cb = tk.Checkbutton(self.text, text=lbl, variable=v, command=lambda: setattr(self, "is_modified", True))
                self.text.window_create(tk.END, window=cb)
                self.embedded.append({"type": "CHECKBOX", "label": lbl, "var": v, "widget": cb})
            elif part.startswith("[[ENTRY:") and part.endswith("]]"):
                lbl, _, val = part[8:-2].partition("|")
                v = tk.StringVar(value=val)
                fr = tk.Frame(self.text)
                if lbl:
                    tk.Label(fr, text=f"{lbl}: ").pack(side=tk.LEFT)
                tk.Entry(fr, textvariable=v, width=20).pack(side=tk.LEFT)
                self.text.window_create(tk.END, window=fr)
                self.embedded.append({"type": "ENTRY", "label": lbl, "var": v, "widget": fr})
            elif part.startswith("[[BUTTON:") and part.endswith("]]"):
                lbl, _, act = part[9:-2].partition("|")
                b = tk.Button(self.text, text=lbl or "Akcja", command=lambda a=act, l=lbl: messagebox.showinfo(l or "InfoLight", a))
                self.text.window_create(tk.END, window=b)
                self.embedded.append({"type": "BUTTON", "label": lbl, "action": act, "widget": b})
            elif (part.startswith("[[TZ:") and part.endswith("]]")) or (part.startswith("{{TZ:") and part.endswith("}}")):
                lbl = tk.Label(self.text, text=f"🕒 {convert_timezone_moment(part[5:-2])}", relief=tk.GROOVE, padx=4)
                self.text.window_create(tk.END, window=lbl)
                self.embedded.append({"type": "TZ", "raw": part, "widget": lbl})
            else:
                cur_styles = set().union(*sty_st) if sty_st else set()
                if font_st or col_st or size_st or cur_styles:
                    tag = self._get_fmt_tag(
                        font_st[-1] if font_st else None,
                        size_st[-1] if size_st else None,
                        col_st[-1] if col_st else None,
                        cur_styles,
                    )
                    self.text.insert(tk.END, part, (tag,))
                else:
                    self.text.insert(tk.END, part)

        if self.readonly_mode:
            self.text.config(state=tk.DISABLED)
        self.text.edit_modified(False)
        self._update_status()

    def toggle_form_mode(self):
        if self.hex_mode:
            self.hex_mode = False
        if not self.form_mode:
            self.raw_source = self.text.get("1.0", "end-1c")
            self.form_mode = True
            self._render_view()
        else:
            self._sync_source()
            self.form_mode = False
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", self.raw_source)
            if self.readonly_mode:
                self.text.config(state=tk.DISABLED)
            self.text.edit_modified(False)
            self._update_status()

    def toggle_dark_mode(self):
        self.dark_mode = not self.dark_mode
        self._apply_theme()

    def toggle_readonly(self):
        self.readonly_mode = not self.readonly_mode
        self.text.config(state=tk.DISABLED if self.readonly_mode else tk.NORMAL)

    def toggle_hex_mode(self):
        if not self.hex_mode:
            self._sync_source()
            rb = self.raw_source.encode(self.encoding, errors="replace")
            lines = [
                f"{i:08X}  {' '.join(f'{b:02X}' for b in rb[i:i + 16]):<47}  {''.join(chr(b) if 32 <= b < 127 else '.' for b in rb[i:i + 16])}"
                for i in range(0, len(rb), 16)
            ]
            self.hex_mode = True
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", "\n".join(lines))
            self.text.config(state=tk.DISABLED)
        else:
            self.hex_mode = False
            if self.form_mode:
                self._render_view()
            else:
                self.text.config(state=tk.NORMAL)
                self.text.delete("1.0", tk.END)
                self.text.insert("1.0", self.raw_source)
        self._update_status()

    def new_file(self):
        self.current_file = None
        self.raw_source = ""
        self.form_mode = False
        self.text.config(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.is_modified = False
        self._update_title()

    def open_file(self):
        path = filedialog.askopenfilename(
            title="Otwórz plik",
            filetypes=FILE_TYPES,
        )
        if path:
            self._load_file(path)

    def _load_file(self, path):
        with open(path, "r", encoding=self.encoding, errors="replace") as f:
            self.raw_source = f.read()
        self.current_file = path
        if os.path.splitext(path)[1].lower() in (".il_doc", ".il_odt") or self.TOKEN_RE.search(self.raw_source):
            self.form_mode = True
            self._render_view()
        else:
            self.form_mode = False
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", self.raw_source)
        self.is_modified = False
        self._update_title()

    def save_file(self):
        if not self.current_file:
            return self.save_file_as()
        self._sync_source()
        with open(self.current_file, "w", encoding=self.encoding) as f:
            f.write(self.raw_source)
        self.is_modified = False
        self._update_title()

    def save_file_as(self):
        path = filedialog.asksaveasfilename(
            title="Zapisz jako",
            defaultextension=".il_doc",
            filetypes=FILE_TYPES,
        )
        if path:
            self.current_file = path
            self.save_file()

    def _on_close(self):
        if self.is_modified:
            ans = messagebox.askyesnocancel("InfoLight NoteBook", "Zapisać zmiany przed zamknięciem?")
            if ans is None:
                return
            if ans:
                self.save_file()
        self.root.destroy()

def main():
    try:
        set_windows_app_id(APP_USER_MODEL_ID)
        raw = sys.argv[1:]
        env = os.environ.get("INFOLIGHT_ARGS", "").strip()
        if env:
            raw = env.split() + raw
        ap = argparse.ArgumentParser(add_help=False)
        ap.add_argument("file", nargs="?", default=None)
        ap.add_argument("--encoding", default="utf-8")
        ap.add_argument("--font", default="Consolas")
        ap.add_argument("--cursor", default=None)
        ap.add_argument("--autotime", action="store_true")
        ap.add_argument("--form", action="store_true")
        ap.add_argument("--dark", action="store_true")
        ap.add_argument("--hex", action="store_true")
        ap.add_argument("--readonly", action="store_true")
        args, _ = ap.parse_known_args(raw)
        root = tk.Tk()
        NoteBookApp(root, args)
        root.mainloop()
    except Exception as exc:
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("InfoLight NoteBook - Błąd", str(exc))
        except Exception:
            pass

if __name__ == "__main__":
    main()
