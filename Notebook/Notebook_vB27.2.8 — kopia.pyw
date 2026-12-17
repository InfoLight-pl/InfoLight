import argparse
import ctypes
from datetime import datetime, timedelta, timezone
import json
import math
import os
import random
import re
import ssl
import struct
import sys
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, font, messagebox, simpledialog
import urllib.error
import urllib.request
import webbrowser

try:
    import winsound
except ImportError:
    winsound = None

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None


APP_VERSION = "vB27.2.8"
APP_USER_MODEL_ID = "InfoLight.Notebook.App.27"
GITHUB_USER = "InfoLight-pl"
GITHUB_REPO = "InfoLight"
GITHUB_BRANCH = "main"
EASTEREGG_FOLDER = "esteregg"


def get_base_dir() -> str:
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def set_windows_app_id(app_id: str):
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def _render_icon_layer(size: int) -> bytes:
    pixels = bytearray()
    margin = max(2, size // 8)
    pad_x = max(3, int(size * 0.22))
    pad_y = max(3, int(size * 0.18))
    line_step = max(2, size // 7)
    line_h = max(1, size // 16)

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
            elif pad_x <= x <= size - pad_x - 1 and pad_y <= y <= size - pad_y - 1:
                rel_y = y - pad_y
                is_line = (
                    rel_y >= line_step
                    and (rel_y % line_step) < line_h
                    and (pad_x + max(2, size // 10)) <= x <= (size - pad_x - max(2, size // 10) - 1)
                )
                if is_line:
                    pixels.extend((210, 118, 25, 255))
                else:
                    pixels.extend((255, 255, 255, 255))
            else:
                pixels.extend((45, 192, 251, 255))

    and_row_bytes = ((size + 31) // 32) * 4
    and_mask = b"\x00" * (and_row_bytes * size)
    bmp_header = struct.pack(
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
    return bmp_header + bytes(pixels) + and_mask


def ensure_multi_res_ico(ico_path: str) -> str | None:
    if os.path.exists(ico_path) and os.path.getsize(ico_path) > 100:
        return ico_path
    try:
        os.makedirs(os.path.dirname(os.path.abspath(ico_path)), exist_ok=True)
        sizes = [16, 32, 48, 64]
        layers = [_render_icon_layer(s) for s in sizes]
        header = struct.pack("<HHH", 0, 1, len(sizes))
        offset = 6 + 16 * len(sizes)
        entries = bytearray()
        for s, data in zip(sizes, layers):
            entries.extend(
                struct.pack(
                    "<BBBBHHII",
                    s if s < 256 else 0,
                    s if s < 256 else 0,
                    0,
                    0,
                    1,
                    32,
                    len(data),
                    offset,
                )
            )
            offset += len(data)
        with open(ico_path, "wb") as f:
            f.write(header + bytes(entries) + b"".join(layers))
        return ico_path
    except Exception:
        return None


def fetch_url_bytes(url: str, timeout: float = 4.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"InfoLight-Notebook/{APP_VERSION}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.URLError:
        ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read()


def _last_sunday(year: int, month: int) -> datetime:
    if month == 12:
        next_m = datetime(year + 1, 1, 1)
    else:
        next_m = datetime(year, month + 1, 1)
    last_day = next_m - timedelta(days=1)
    offset = (last_day.weekday() + 1) % 7
    return last_day - timedelta(days=offset)


def resolve_timezone(tz_name: str):
    clean = tz_name.strip()
    if ZoneInfo is not None:
        try:
            return ZoneInfo(clean)
        except Exception:
            pass

    now_utc = datetime.now(timezone.utc)
    y = now_utc.year
    eu_start = _last_sunday(y, 3).replace(hour=1, tzinfo=timezone.utc)
    eu_end = _last_sunday(y, 10).replace(hour=1, tzinfo=timezone.utc)
    is_eu_dst = eu_start <= now_utc < eu_end

    aliases = {
        "UTC": timezone.utc,
        "GMT": timezone.utc,
        "Europe/Warsaw": timezone(timedelta(hours=2 if is_eu_dst else 1), name="CEST" if is_eu_dst else "CET"),
        "Europe/Berlin": timezone(timedelta(hours=2 if is_eu_dst else 1), name="CEST" if is_eu_dst else "CET"),
        "Europe/Paris": timezone(timedelta(hours=2 if is_eu_dst else 1), name="CEST" if is_eu_dst else "CET"),
        "Europe/London": timezone(timedelta(hours=1 if is_eu_dst else 0), name="BST" if is_eu_dst else "GMT"),
        "Europe/Kyiv": timezone(timedelta(hours=3 if is_eu_dst else 2), name="EEST" if is_eu_dst else "EET"),
        "America/New_York": timezone(timedelta(hours=-4 if is_eu_dst else -5), name="EDT" if is_eu_dst else "EST"),
        "America/Chicago": timezone(timedelta(hours=-5 if is_eu_dst else -6), name="CDT" if is_eu_dst else "CST"),
        "America/Los_Angeles": timezone(timedelta(hours=-7 if is_eu_dst else -8), name="PDT" if is_eu_dst else "PST"),
        "Asia/Tokyo": timezone(timedelta(hours=9), name="JST"),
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


def convert_timezone_moment(spec: str) -> str:
    parts = [p.strip() for p in spec.split("|")]
    if len(parts) < 2:
        return f"[błędny znacznik TZ: {spec}]"
    dt_str, target_tz_name = parts[0], parts[1]
    tz = resolve_timezone(target_tz_name)
    if tz is None:
        return f"[nieznana strefa: {target_tz_name}]"
    try:
        dt = datetime.fromisoformat(dt_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=resolve_timezone("Europe/Warsaw") or timezone.utc)
        converted = dt.astimezone(tz)
        return converted.strftime("%Y-%m-%d %H:%M (%Z)")
    except Exception:
        return f"[błąd daty TZ: {spec}]"


EASTEREGG_LINE_RE = re.compile(
    r"^\s*\(([^)]+)\)\s*-\s*\(([^)]*)\)(?:\s*\((.*)\))?\s*$"
)


def parse_easteregg_entries(raw_lines: list[str]) -> list[dict]:
    entries = []
    for line in raw_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = EASTEREGG_LINE_RE.match(stripped)
        if m:
            entries.append(
                {
                    "trigger": m.group(1).strip(),
                    "target_args": m.group(2).strip(),
                    "python_code": (m.group(3) or "").strip(),
                    "raw": stripped,
                }
            )
    return entries


def fetch_github_eastereggs() -> list[dict]:
    api_url = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/contents/{EASTEREGG_FOLDER}?ref={GITHUB_BRANCH}"
    collected_lines: list[str] = []
    try:
        data = json.loads(fetch_url_bytes(api_url, timeout=3.5).decode("utf-8"))
        if isinstance(data, list):
            for item in data:
                if item.get("type") == "file" and item.get("download_url"):
                    try:
                        txt = fetch_url_bytes(item["download_url"], timeout=3.5).decode("utf-8", errors="ignore")
                        collected_lines.extend(txt.splitlines())
                    except Exception:
                        pass
    except Exception:
        pass
    return parse_easteregg_entries(collected_lines)


def matches_date_trigger(trigger: str, today: datetime) -> bool:
    if not trigger.lower().startswith("date:"):
        return False
    val = trigger[5:].strip()
    dd_mm = f"{today.day:02d}.{today.month:02d}"
    dd_mm_dash = f"{today.day:02d}-{today.month:02d}"
    d_m = f"{today.day}.{today.month}"
    dd_mm_yyyy = f"{today.day:02d}.{today.month:02d}.{today.year}"
    yyyy_mm_dd = f"{today.year}-{today.month:02d}-{today.day:02d}"
    return val in {dd_mm, dd_mm_dash, d_m, dd_mm_yyyy, yyyy_mm_dd}


def _int_to_alpha(n: int, uppercase: bool = False) -> str:
    """Konwertuje 1 -> 'a', 2 -> 'b', ..., 26 -> 'z', 27 -> 'aa'."""
    chars = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        base = ord("A") if uppercase else ord("a")
        chars.append(chr(base + rem))
    return "".join(reversed(chars))


def _alpha_to_int(s: str) -> int:
    """Konwertuje 'a' -> 1, 'z' -> 26, 'aa' -> 27."""
    val = 0
    for ch in s.lower():
        if "a" <= ch <= "z":
            val = val * 26 + (ord(ch) - ord("a") + 1)
    return max(1, val)


class NotebookApp:
    TOKEN_PATTERN = re.compile(
        r"(\[\[(?:CHECKBOX|ENTRY|BUTTON|TZ):[^\]]+\]\]|\{\{TZ:[^}]+\}\})"
    )
    LIST_PREFIX_RE = re.compile(
        r"^(\s*)(?:([•\-\*])|(\d+)([.)])|([a-zA-Z]+)([.)]))\s+(.*)$"
    )

    def __init__(self, root: tk.Tk, cli_args: argparse.Namespace, triggered_eggs: list[dict]):
        self.root = root
        self.cli_args = cli_args
        self.triggered_eggs = triggered_eggs

        self.current_file: str | None = cli_args.file
        self.current_encoding: str = cli_args.encoding or "utf-8"
        self.is_modified: bool = False
        self.form_mode: bool = bool(cli_args.form)
        self.dark_mode: bool = bool(cli_args.dark)
        self.readonly_mode: bool = bool(cli_args.readonly)
        self.hex_mode: bool = bool(cli_args.hex)

        self.raw_source_text: str = ""
        self.embedded_widgets: list[dict] = []
        self._last_insert_index: str = "1.0"

        self.root.title(f"InfoLight Notebook {APP_VERSION}")
        self.root.geometry("1040x680")

        ico_path = ensure_multi_res_ico(os.path.join(get_base_dir(), "icon.ico"))
        if ico_path and os.name == "nt":
            try:
                self.root.iconbitmap(default=ico_path)
            except Exception:
                pass

        self._build_menu()
        self._build_toolbar()
        self._build_editor()
        self._build_statusbar()
        self._apply_theme()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        if self.current_file and os.path.isfile(self.current_file):
            self._load_file(self.current_file)
        else:
            if cli_args.autotime:
                self._insert_timestamp()
            if self.form_mode:
                self._render_form_view()

        if cli_args.cursor:
            self.root.after(50, lambda: self._apply_initial_cursor(cli_args.cursor))

        if self.triggered_eggs:
            self.root.after(250, self._run_triggered_eastereggs)

    def _apply_initial_cursor(self, cursor_spec: str):
        try:
            raw = cursor_spec.strip()
            if "." in raw:
                line_s, col_s = raw.split(".", 1)
                line_i = max(1, int(line_s))
                col_i = max(0, int(col_s))
                target_idx = f"{line_i}.{col_i}"
            elif raw.isdigit():
                target_idx = f"1.0+{max(0, int(raw))}c"
            else:
                target_idx = raw

            self.text.focus_set()
            self.text.mark_set(tk.INSERT, target_idx)
            self.text.see(tk.INSERT)
            self._last_insert_index = self.text.index(tk.INSERT)
            self._update_cursor_status()
        except Exception:
            pass

    def _build_menu(self):
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Nowy", accelerator="Ctrl+N", command=self.new_file)
        file_menu.add_command(label="Otwórz...", accelerator="Ctrl+O", command=self.open_file)
        file_menu.add_command(label="Zapisz", accelerator="Ctrl+S", command=self.save_file)
        file_menu.add_command(label="Zapisz jako...", accelerator="Ctrl+Shift+S", command=self.save_file_as)
        file_menu.add_separator()
        file_menu.add_command(label="Zakończ", command=self._on_close)
        menubar.add_cascade(label="Plik", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Cofnij", accelerator="Ctrl+Z", command=lambda: self.text.event_generate("<<Undo>>"))
        edit_menu.add_command(label="Ponów", accelerator="Ctrl+Y", command=lambda: self.text.event_generate("<<Redo>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Wytnij", accelerator="Ctrl+X", command=lambda: self.text.event_generate("<<Cut>>"))
        edit_menu.add_command(label="Kopiuj", accelerator="Ctrl+C", command=lambda: self.text.event_generate("<<Copy>>"))
        edit_menu.add_command(label="Wklej", accelerator="Ctrl+V", command=lambda: self.text.event_generate("<<Paste>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Zwiększ wcięcie", accelerator="Tab", command=self.indent_selection)
        edit_menu.add_command(label="Zmniejsz wcięcie", accelerator="Shift+Tab", command=self.outdent_selection)
        edit_menu.add_separator()
        edit_menu.add_command(label="Znajdź...", accelerator="Ctrl+F", command=self.find_text)
        menubar.add_cascade(label="Edycja", menu=edit_menu)

        insert_menu = tk.Menu(menubar, tearoff=0)
        insert_menu.add_command(label="Lista punktowana (•)", accelerator="Ctrl+Shift+L", command=lambda: self.apply_list_format("bullet"))
        insert_menu.add_command(label="Lista numerowana (1. 2. 3.)", accelerator="Ctrl+Shift+N", command=lambda: self.apply_list_format("number"))
        insert_menu.add_command(label="Lista literowa (a. b. c.)", accelerator="Ctrl+Shift+A", command=lambda: self.apply_list_format("alpha_lower"))
        insert_menu.add_command(label="Lista literowa wielka (A. B. C.)", command=lambda: self.apply_list_format("alpha_upper"))
        insert_menu.add_separator()
        insert_menu.add_command(label="Pole wyboru (Checkbox)", command=self.insert_checkbox_dialog)
        insert_menu.add_command(label="Pole tekstowe (Input)", command=self.insert_entry_dialog)
        insert_menu.add_command(label="Przycisk akcji (Button)", command=self.insert_button_dialog)
        insert_menu.add_separator()
        insert_menu.add_command(label="Data i godzina", accelerator="F5", command=self._insert_timestamp)
        insert_menu.add_command(label="Strefa czasowa (Europe/Warsaw)", command=self.insert_timezone_dialog)
        menubar.add_cascade(label="Wstaw (.il_odt / .il_doc)", menu=insert_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="Przełącz tryb formularza / źródła", accelerator="Ctrl+R", command=self.toggle_form_mode)
        view_menu.add_command(label="Przełącz tryb ciemny", command=self.toggle_dark_mode)
        view_menu.add_command(label="Podgląd HEX", command=self.toggle_hex_mode)
        view_menu.add_command(label="Tylko do odczytu", command=self.toggle_readonly_mode)
        menubar.add_cascade(label="Widok", menu=view_menu)

        tools_menu = tk.Menu(menubar, tearoff=0)
        tools_menu.add_command(label="Sprawdź bazę Easter Eggów (GitHub)...", command=self.show_eastereggs_dialog)
        tools_menu.add_command(label="O programie", command=self.show_about)
        menubar.add_cascade(label="Narzędzia", menu=tools_menu)

        self.root.config(menu=menubar)

        self.root.bind("<Control-n>", lambda e: self.new_file())
        self.root.bind("<Control-o>", lambda e: self.open_file())
        self.root.bind("<Control-s>", lambda e: self.save_file())
        self.root.bind("<Control-S>", lambda e: self.save_file_as())
        self.root.bind("<Control-r>", lambda e: self.toggle_form_mode())
        self.root.bind("<Control-f>", lambda e: self.find_text())
        self.root.bind("<Control-L>", lambda e: self.apply_list_format("bullet"))
        self.root.bind("<Control-N>", lambda e: self.apply_list_format("number"))
        self.root.bind("<Control-A>", lambda e: self.apply_list_format("alpha_lower"))
        self.root.bind("<F5>", lambda e: self._insert_timestamp())

    def _build_toolbar(self):
        self.toolbar = tk.Frame(self.root, bd=1, relief=tk.RAISED, padx=4, pady=3)
        self.toolbar.pack(side=tk.TOP, fill=tk.X)

        tk.Button(self.toolbar, text="Nowy", command=self.new_file, relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="Otwórz", command=self.open_file, relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="Zapisz", command=self.save_file, relief=tk.FLAT, padx=5).pack(side=tk.LEFT)

        tk.Frame(self.toolbar, width=8).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="• Lista", command=lambda: self.apply_list_format("bullet"), relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="1.2.3.", command=lambda: self.apply_list_format("number"), relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="a.b.c.", command=lambda: self.apply_list_format("alpha_lower"), relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="⇥", command=self.indent_selection, relief=tk.FLAT, padx=4).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="⇤", command=self.outdent_selection, relief=tk.FLAT, padx=4).pack(side=tk.LEFT)

        tk.Frame(self.toolbar, width=8).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="☑ Checkbox", command=self.insert_checkbox_dialog, relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="▭ Pole", command=self.insert_entry_dialog, relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="🔘 Przycisk", command=self.insert_button_dialog, relief=tk.FLAT, padx=5).pack(side=tk.LEFT)
        tk.Button(self.toolbar, text="🕒 Strefa TZ", command=self.insert_timezone_dialog, relief=tk.FLAT, padx=5).pack(side=tk.LEFT)

        self.btn_mode = tk.Button(
            self.toolbar,
            text="Tryb: Źródło",
            command=self.toggle_form_mode,
            relief=tk.GROOVE,
            padx=8,
        )
        self.btn_mode.pack(side=tk.RIGHT, padx=4)

    def _build_editor(self):
        container = tk.Frame(self.root)
        container.pack(fill=tk.BOTH, expand=True)

        y_scroll = tk.Scrollbar(container, orient=tk.VERTICAL)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        editor_font = font.Font(family=self.cli_args.font or "Consolas", size=11)
        self.text = tk.Text(
            container,
            wrap=tk.WORD,
            undo=True,
            font=editor_font,
            yscrollcommand=y_scroll.set,
            padx=12,
            pady=10,
            insertwidth=2,
            insertborderwidth=0,
            insertontime=600,
            insertofftime=300,
        )
        self.text.pack(fill=tk.BOTH, expand=True)
        y_scroll.config(command=self.text.yview)

        self.text.bind("<<Modified>>", self._on_text_modified)
        self.text.bind("<KeyRelease>", self._update_cursor_status)
        self.text.bind("<ButtonRelease-1>", self._update_cursor_status)
        self.text.bind("<FocusOut>", self._remember_cursor_index)
        self.text.bind("<Return>", self._on_enter_key)
        self.text.bind("<Tab>", self._on_tab_key)
        self.text.bind("<Shift-Tab>", self._on_shift_tab_key)
        self.text.bind("<ISO_Left_Tab>", self._on_shift_tab_key)

    def _build_statusbar(self):
        self.statusbar = tk.Frame(self.root, bd=1, relief=tk.SUNKEN, padx=8, pady=2)
        self.statusbar.pack(side=tk.BOTTOM, fill=tk.X)

        self.lbl_status = tk.Label(self.statusbar, text="Gotowy", anchor=tk.W)
        self.lbl_status.pack(side=tk.LEFT)

        self.lbl_cursor = tk.Label(self.statusbar, text="Linia 1, Kol 1 | UTF-8", anchor=tk.E)
        self.lbl_cursor.pack(side=tk.RIGHT)

    def _apply_theme(self):
        if self.dark_mode:
            bg, fg, ins = "#1e1e1e", "#e6e6e6", "#ffffff"
            bar_bg = "#2b2b2b"
        else:
            bg, fg, ins = "#ffffff", "#111111", "#000000"
            bar_bg = "#f2f2f2"

        self.text.config(
            bg=bg,
            fg=fg,
            insertbackground=ins,
            insertwidth=2,
            insertborderwidth=0,
            insertofftime=300,
            insertontime=600,
        )
        self.toolbar.config(bg=bar_bg)
        self.statusbar.config(bg=bar_bg)
        self.lbl_status.config(bg=bar_bg, fg=fg)
        self.lbl_cursor.config(bg=bar_bg, fg=fg)

    def _remember_cursor_index(self, event=None):
        try:
            self._last_insert_index = self.text.index(tk.INSERT)
        except Exception:
            pass

    def _get_selected_line_range(self) -> tuple[int, int]:
        if self.text.tag_ranges(tk.SEL):
            start_line = int(self.text.index(tk.SEL_FIRST).split(".")[0])
            end_idx = self.text.index(tk.SEL_LAST)
            end_line = int(end_idx.split(".")[0])
            if end_idx.endswith(".0") and end_line > start_line:
                end_line -= 1
            return start_line, end_line
        cur_line = int((self._last_insert_index or self.text.index(tk.INSERT)).split(".")[0])
        return cur_line, cur_line

    def _on_tab_key(self, event=None):
        if self.readonly_mode or self.hex_mode:
            return "break"
        self.indent_selection()
        return "break"

    def _on_shift_tab_key(self, event=None):
        if self.readonly_mode or self.hex_mode:
            return "break"
        self.outdent_selection()
        return "break"

    def indent_selection(self):
        if self.readonly_mode or self.hex_mode:
            return
        try:
            start_line, end_line = self._get_selected_line_range()
            for ln in range(start_line, end_line + 1):
                self.text.insert(f"{ln}.0", "    ")
            self.text.focus_set()
            self._last_insert_index = self.text.index(tk.INSERT)
            self._update_cursor_status()
        except Exception:
            pass

    def outdent_selection(self):
        if self.readonly_mode or self.hex_mode:
            return
        try:
            start_line, end_line = self._get_selected_line_range()
            for ln in range(start_line, end_line + 1):
                line_txt = self.text.get(f"{ln}.0", f"{ln}.end")
                if line_txt.startswith("    "):
                    self.text.delete(f"{ln}.0", f"{ln}.4")
                elif line_txt.startswith("\t"):
                    self.text.delete(f"{ln}.0", f"{ln}.1")
                else:
                    leading = len(line_txt) - len(line_txt.lstrip(" "))
                    if leading > 0:
                        self.text.delete(f"{ln}.0", f"{ln}.{min(4, leading)}")
            self.text.focus_set()
            self._last_insert_index = self.text.index(tk.INSERT)
            self._update_cursor_status()
        except Exception:
            pass

    def _on_enter_key(self, event=None):
        if self.readonly_mode or self.hex_mode:
            return None
        try:
            idx = self.text.index(tk.INSERT)
            line_num = idx.split(".")[0]
            line_start = f"{line_num}.0"
            line_text = self.text.get(line_start, f"{line_num}.end")
            m = self.LIST_PREFIX_RE.match(line_text)
            if m:
                indent = m.group(1)
                bullet = m.group(2)
                num_s, num_sep = m.group(3), m.group(4)
                alpha_s, alpha_sep = m.group(5), m.group(6)
                content = m.group(7)

                if not content.strip():
                    self.text.delete(line_start, f"{line_num}.end")
                    return "break"

                if bullet:
                    next_prefix = f"{indent}{bullet} "
                elif num_s:
                    next_prefix = f"{indent}{int(num_s) + 1}{num_sep} "
                else:
                    is_upper = alpha_s.isupper()
                    next_alpha = _int_to_alpha(_alpha_to_int(alpha_s) + 1, uppercase=is_upper)
                    next_prefix = f"{indent}{next_alpha}{alpha_sep} "

                self.text.insert(tk.INSERT, f"\n{next_prefix}")
                self.text.see(tk.INSERT)
                self._update_cursor_status()
                return "break"
        except Exception:
            pass
        return None

    def apply_list_format(self, style: str = "bullet"):
        """
        style:
          - 'bullet'      -> •
          - 'number'      -> 1. 2. 3.
          - 'alpha_lower' -> a. b. c.
          - 'alpha_upper' -> A. B. C.
        """
        if self.readonly_mode or self.hex_mode:
            return
        try:
            start_line, end_line = self._get_selected_line_range()
            lines_range = list(range(start_line, end_line + 1))

            def _matches_target_style(txt: str) -> bool:
                m = self.LIST_PREFIX_RE.match(txt)
                if not m:
                    return False
                if style == "bullet":
                    return m.group(2) == "•"
                if style == "number":
                    return m.group(3) is not None
                if style == "alpha_lower":
                    return m.group(5) is not None and m.group(5).islower()
                if style == "alpha_upper":
                    return m.group(5) is not None and m.group(5).isupper()
                return False

            all_same = all(_matches_target_style(self.text.get(f"{ln}.0", f"{ln}.end")) for ln in lines_range)

            counter = 1
            for ln in lines_range:
                l_start = f"{ln}.0"
                l_end = f"{ln}.end"
                txt = self.text.get(l_start, l_end)
                m = self.LIST_PREFIX_RE.match(txt)

                if all_same and m:
                    # Wyłączenie listy
                    indent, content = m.group(1), m.group(7)
                    self.text.delete(l_start, l_end)
                    self.text.insert(l_start, f"{indent}{content}")
                else:
                    if m:
                        indent, content = m.group(1), m.group(7)
                    else:
                        m_ind = re.match(r"^(\s*)(.*)$", txt)
                        indent = m_ind.group(1) if m_ind else ""
                        content = m_ind.group(2) if m_ind else txt

                    if style == "bullet":
                        prefix = "• "
                    elif style == "number":
                        prefix = f"{counter}. "
                    elif style == "alpha_lower":
                        prefix = f"{_int_to_alpha(counter, uppercase=False)}. "
                    else:
                        prefix = f"{_int_to_alpha(counter, uppercase=True)}. "

                    self.text.delete(l_start, l_end)
                    self.text.insert(l_start, f"{indent}{prefix}{content}")
                    counter += 1

            self.text.focus_set()
            self._last_insert_index = self.text.index(tk.INSERT)
            self._update_cursor_status()
        except Exception:
            pass

    def _on_text_modified(self, event=None):
        if self.text.edit_modified():
            self.is_modified = True
            self._update_title()
            self.text.edit_modified(False)

    def _update_cursor_status(self, event=None):
        self._remember_cursor_index()
        try:
            idx = self.text.index(tk.INSERT)
            line, col = idx.split(".")
            mode_str = "Formularz" if self.form_mode else ("HEX" if self.hex_mode else "Źródło")
            self.lbl_cursor.config(
                text=f"Linia {line}, Kol {int(col) + 1} | {self.current_encoding.upper()} | {mode_str}"
            )
        except Exception:
            pass

    def _update_title(self):
        name = os.path.basename(self.current_file) if self.current_file else "Bez tytułu"
        star = "*" if self.is_modified else ""
        self.root.title(f"{star}{name} - InfoLight Notebook {APP_VERSION}")

    def _sync_source_from_view(self):
        if self.hex_mode:
            return
        if not self.form_mode:
            self.raw_source_text = self.text.get("1.0", "end-1c")
            return

        dump_items = self.text.dump("1.0", "end-1c", text=True, window=True)
        widget_map = {str(w["widget"]): w for w in self.embedded_widgets}
        out_parts: list[str] = []
        for kind, value, _ in dump_items:
            if kind == "text":
                out_parts.append(value)
            elif kind == "window" and value in widget_map:
                info = widget_map[value]
                wtype = info["type"]
                if wtype == "CHECKBOX":
                    state = "1" if info["var"].get() else "0"
                    out_parts.append(f"[[CHECKBOX:{info['label']}|{state}]]")
                elif wtype == "ENTRY":
                    val = info["var"].get().replace("]", "")
                    out_parts.append(f"[[ENTRY:{info['label']}|{val}]]")
                elif wtype == "BUTTON":
                    out_parts.append(f"[[BUTTON:{info['label']}|{info['action']}]]")
                elif wtype == "TZ":
                    out_parts.append(info["raw_token"])
        self.raw_source_text = "".join(out_parts)

    def _get_source_cursor_offset(self) -> int:
        if not self.form_mode:
            idx = self._last_insert_index or self.text.index(tk.INSERT)
            return len(self.text.get("1.0", idx))

        target_idx = self._last_insert_index or self.text.index(tk.INSERT)
        dump_items = self.text.dump("1.0", target_idx, text=True, window=True)
        widget_map = {str(w["widget"]): w for w in self.embedded_widgets}
        offset = 0
        for kind, value, _ in dump_items:
            if kind == "text":
                offset += len(value)
            elif kind == "window" and value in widget_map:
                info = widget_map[value]
                wtype = info["type"]
                if wtype == "CHECKBOX":
                    state = "1" if info["var"].get() else "0"
                    offset += len(f"[[CHECKBOX:{info['label']}|{state}]]")
                elif wtype == "ENTRY":
                    val = info["var"].get().replace("]", "")
                    offset += len(f"[[ENTRY:{info['label']}|{val}]]")
                elif wtype == "BUTTON":
                    offset += len(f"[[BUTTON:{info['label']}|{info['action']}]]")
                elif wtype == "TZ":
                    offset += len(info["raw_token"])
        return offset

    def _insert_snippet(self, snippet: str):
        if self.readonly_mode or self.hex_mode:
            messagebox.showinfo("InfoLight Notebook", "Wyłącz tryb tylko do odczytu / HEX, aby wstawić element.")
            return

        if not self.form_mode:
            idx = self._last_insert_index or self.text.index(tk.INSERT)
            self.text.insert(idx, snippet)
            self.text.focus_set()
            self._last_insert_index = self.text.index(tk.INSERT)
            self._update_cursor_status()
            return

        self._sync_source_from_view()
        offset = self._get_source_cursor_offset()
        self.raw_source_text = (
            self.raw_source_text[:offset] + snippet + self.raw_source_text[offset:]
        )
        self.is_modified = True
        self._update_title()
        self._render_form_view(target_source_offset=offset + len(snippet))

    def _render_form_view(self, target_source_offset: int | None = None):
        self.text.config(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.embedded_widgets.clear()

        pos_in_source = 0
        cursor_placed = False

        for part in self.TOKEN_PATTERN.split(self.raw_source_text):
            if not part:
                continue

            if target_source_offset is not None and not cursor_placed:
                if pos_in_source <= target_source_offset <= pos_in_source + len(part):
                    if not self.TOKEN_PATTERN.match(part):
                        before = part[: target_source_offset - pos_in_source]
                        after = part[target_source_offset - pos_in_source :]
                        self.text.insert(tk.END, before)
                        self.text.mark_set("saved_pos", tk.INSERT)
                        self.text.insert(tk.END, after)
                        cursor_placed = True
                        pos_in_source += len(part)
                        continue

            if part.startswith("[[CHECKBOX:") and part.endswith("]]"):
                inner = part[11:-2]
                label, _, state = inner.partition("|")
                var = tk.BooleanVar(value=(state.strip() == "1"))
                cb = tk.Checkbutton(
                    self.text,
                    text=label,
                    variable=var,
                    command=self._mark_form_dirty,
                    cursor="hand2",
                )
                self.text.window_create(tk.END, window=cb)
                self.embedded_widgets.append({"type": "CHECKBOX", "label": label, "var": var, "widget": cb})

            elif part.startswith("[[ENTRY:") and part.endswith("]]"):
                inner = part[8:-2]
                label, _, val = inner.partition("|")
                var = tk.StringVar(value=val)
                var.trace_add("write", lambda *_: self._mark_form_dirty())
                frame = tk.Frame(self.text)
                if label:
                    tk.Label(frame, text=f"{label}: ").pack(side=tk.LEFT)
                ent = tk.Entry(frame, textvariable=var, width=22)
                ent.pack(side=tk.LEFT)
                self.text.window_create(tk.END, window=frame)
                self.embedded_widgets.append({"type": "ENTRY", "label": label, "var": var, "widget": frame})

            elif part.startswith("[[BUTTON:") and part.endswith("]]"):
                inner = part[9:-2]
                label, _, action = inner.partition("|")
                btn = tk.Button(
                    self.text,
                    text=label or "Akcja",
                    command=lambda a=action, l=label: self._on_embedded_button(l, a),
                    cursor="hand2",
                )
                self.text.window_create(tk.END, window=btn)
                self.embedded_widgets.append({"type": "BUTTON", "label": label, "action": action, "widget": btn})

            elif (part.startswith("[[TZ:") and part.endswith("]]")) or (part.startswith("{{TZ:") and part.endswith("}}")):
                spec = part[5:-2]
                converted = convert_timezone_moment(spec)
                lbl = tk.Label(self.text, text=f"🕒 {converted}", relief=tk.GROOVE, padx=4)
                self.text.window_create(tk.END, window=lbl)
                self.embedded_widgets.append({"type": "TZ", "raw_token": part, "widget": lbl})
            else:
                self.text.insert(tk.END, part)

            if target_source_offset is not None and not cursor_placed:
                if pos_in_source + len(part) >= target_source_offset:
                    self.text.mark_set("saved_pos", tk.INSERT)
                    cursor_placed = True

            pos_in_source += len(part)

        if cursor_placed:
            self.text.mark_set(tk.INSERT, "saved_pos")
            self.text.see(tk.INSERT)
            self._last_insert_index = self.text.index(tk.INSERT)

        if self.readonly_mode:
            self.text.config(state=tk.DISABLED)
        self.text.edit_modified(False)
        self._update_cursor_status()

    def _mark_form_dirty(self):
        self.is_modified = True
        self._update_title()

    def _on_embedded_button(self, label: str, action: str):
        if action.startswith("http://") or action.startswith("https://"):
            webbrowser.open(action)
        else:
            messagebox.showinfo(label or "InfoLight Notebook", action or "Kliknięto przycisk formularza.")

    def toggle_form_mode(self):
        if self.hex_mode:
            self.hex_mode = False
        if not self.form_mode:
            self.raw_source_text = self.text.get("1.0", "end-1c")
            offset = self._get_source_cursor_offset()
            self.form_mode = True
            self.btn_mode.config(text="Tryb: Formularz")
            self._render_form_view(target_source_offset=offset)
        else:
            offset = self._get_source_cursor_offset()
            self._sync_source_from_view()
            self.form_mode = False
            self.btn_mode.config(text="Tryb: Źródło")
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", self.raw_source_text)
            self.text.mark_set(tk.INSERT, f"1.0+{offset}c")
            self.text.see(tk.INSERT)
            self._last_insert_index = self.text.index(tk.INSERT)
            if self.readonly_mode:
                self.text.config(state=tk.DISABLED)
        self.text.edit_modified(False)
        self._update_cursor_status()

    def toggle_dark_mode(self):
        self.dark_mode = not self.dark_mode
        self._apply_theme()

    def toggle_readonly_mode(self):
        self.readonly_mode = not self.readonly_mode
        self.text.config(state=tk.DISABLED if self.readonly_mode else tk.NORMAL)
        self.lbl_status.config(text="Tryb tylko do odczytu" if self.readonly_mode else "Tryb edycji")

    def toggle_hex_mode(self):
        if not self.hex_mode:
            self._sync_source_from_view()
            raw_bytes = self.raw_source_text.encode(self.current_encoding, errors="replace")
            hex_lines = []
            for i in range(0, len(raw_bytes), 16):
                chunk = raw_bytes[i : i + 16]
                hex_part = " ".join(f"{b:02X}" for b in chunk)
                ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
                hex_lines.append(f"{i:08X}  {hex_part:<47}  {ascii_part}")
            self.hex_mode = True
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", "\n".join(hex_lines))
            self.text.config(state=tk.DISABLED)
        else:
            self.hex_mode = False
            if self.form_mode:
                self._render_form_view()
            else:
                self.text.config(state=tk.NORMAL)
                self.text.delete("1.0", tk.END)
                self.text.insert("1.0", self.raw_source_text)
                if self.readonly_mode:
                    self.text.config(state=tk.DISABLED)
        self._update_cursor_status()

    def insert_checkbox_dialog(self):
        label = simpledialog.askstring("Wstaw Checkbox", "Etykieta pola wyboru:", parent=self.root)
        if label is not None:
            self._insert_snippet(f"[[CHECKBOX:{label}|0]]")

    def insert_entry_dialog(self):
        label = simpledialog.askstring("Wstaw Pole tekstowe", "Nazwa pola:", parent=self.root)
        if label is not None:
            self._insert_snippet(f"[[ENTRY:{label}|]]")

    def insert_button_dialog(self):
        label = simpledialog.askstring("Wstaw Przycisk", "Tekst na przycisku:", parent=self.root)
        if label is None:
            return
        action = simpledialog.askstring("Akcja przycisku", "Komunikat lub link URL (https://...):", parent=self.root) or ""
        self._insert_snippet(f"[[BUTTON:{label}|{action}]]")

    def insert_timezone_dialog(self):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        self._insert_snippet(f"{{{{TZ:{now_str}|Europe/Warsaw}}}}")

    def _insert_timestamp(self):
        self._insert_snippet(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def find_text(self):
        query = simpledialog.askstring("Znajdź", "Szukany tekst:", parent=self.root)
        if not query:
            return
        self.text.tag_remove("search_hit", "1.0", tk.END)
        start = "1.0"
        count = 0
        while True:
            pos = self.text.search(query, start, stopindex=tk.END, nocase=True)
            if not pos:
                break
            end = f"{pos}+{len(query)}c"
            self.text.tag_add("search_hit", pos, end)
            start = end
            count += 1
        self.text.tag_config("search_hit", background="#ffe066", foreground="#000000")
        self.lbl_status.config(text=f"Znaleziono dopasowań: {count}")

    def new_file(self):
        if not self._confirm_discard():
            return
        self.current_file = None
        self.raw_source_text = ""
        self.form_mode = False
        self.hex_mode = False
        self.btn_mode.config(text="Tryb: Źródło")
        self.text.config(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.is_modified = False
        self._update_title()

    def open_file(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="Otwórz dokument InfoLight",
            filetypes=[
                ("Dokumenty InfoLight", "*.il_doc *.il_odt *.il_note *.txt"),
                ("Wszystkie pliki", "*.*"),
            ],
        )
        if path:
            self._load_file(path)

    def _load_file(self, path: str):
        try:
            with open(path, "r", encoding=self.current_encoding, errors="replace") as f:
                content = f.read()
            self.current_file = path
            self.raw_source_text = content
            ext = os.path.splitext(path)[1].lower()
            if ext in (".il_doc", ".il_odt") or self.TOKEN_PATTERN.search(content):
                self.form_mode = True
                self.btn_mode.config(text="Tryb: Formularz")
                self._render_form_view()
            else:
                self.form_mode = False
                self.btn_mode.config(text="Tryb: Źródło")
                self.text.config(state=tk.NORMAL)
                self.text.delete("1.0", tk.END)
                self.text.insert("1.0", content)
                if self.readonly_mode:
                    self.text.config(state=tk.DISABLED)
            self.is_modified = False
            self._update_title()
            self.lbl_status.config(text=f"Otwarto: {path}")
        except Exception as e:
            messagebox.showerror("Błąd odczytu", str(e))

    def save_file(self):
        if not self.current_file:
            return self.save_file_as()
        try:
            self._sync_source_from_view()
            with open(self.current_file, "w", encoding=self.current_encoding) as f:
                f.write(self.raw_source_text)
            self.is_modified = False
            self._update_title()
            self.lbl_status.config(text=f"Zapisano: {self.current_file}")
        except Exception as e:
            messagebox.showerror("Błąd zapisu", str(e))

    def save_file_as(self):
        path = filedialog.asksaveasfilename(
            title="Zapisz dokument jako",
            defaultextension=".il_doc",
            filetypes=[
                ("InfoLight Document (*.il_doc)", "*.il_doc"),
                ("InfoLight ODT (*.il_odt)", "*.il_odt"),
                ("InfoLight Note (*.il_note)", "*.il_note"),
                ("Plik tekstowy (*.txt)", "*.txt"),
            ],
        )
        if path:
            self.current_file = path
            self.save_file()

    def _confirm_discard(self) -> bool:
        if not self.is_modified:
            return True
        ans = messagebox.askyesnocancel("Niezapisane zmiany", "Zapisać zmiany przed zamknięciem dokumentu?")
        if ans is None:
            return False
        if ans:
            self.save_file()
        return True

    def _on_close(self):
        if self._confirm_discard():
            self.root.destroy()

    def _run_triggered_eastereggs(self):
        for egg in self.triggered_eggs:
            code = egg.get("python_code", "")
            if code:
                try:
                    exec(
                        code,
                        {
                            "__builtins__": __builtins__,
                            "tk": tk,
                            "messagebox": messagebox,
                            "root": self.root,
                            "app": self,
                            "random": random,
                            "math": math,
                            "time": time,
                            "datetime": datetime,
                            "webbrowser": webbrowser,
                            "winsound": winsound,
                        },
                    )
                except Exception as e:
                    self.lbl_status.config(text=f"Błąd Easter Egg: {e}")
            else:
                self.lbl_status.config(text=f"Aktywowano Easter Egg: {egg['trigger']}")

    def show_eastereggs_dialog(self):
        entries = fetch_github_eastereggs()
        if not entries:
            messagebox.showinfo(
                "Easter Eggs (GitHub)",
                f"Brak aktywnych wpisów w {GITHUB_USER}/{GITHUB_REPO}/{EASTEREGG_FOLDER} (lub brak połączenia).",
            )
            return
        lines = [f"• ({e['trigger']}) -> ({e['target_args']})" for e in entries]
        messagebox.showinfo("Baza Easter Eggs (GitHub)", "\n".join(lines))

    def show_about(self):
        messagebox.showinfo(
            "O programie",
            f"InfoLight Notebook {APP_VERSION}\nEdytor dokumentów interaktywnych (.il_doc / .il_odt / .il_note)",
        )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("file", nargs="?", default=None)
    parser.add_argument("--encoding", default="utf-8")
    parser.add_argument("--font", default="Consolas")
    parser.add_argument("--cursor", default=None)
    parser.add_argument("--autotime", action="store_true")
    parser.add_argument("--form", action="store_true")
    parser.add_argument("--dark", action="store_true")
    parser.add_argument("--hex", action="store_true")
    parser.add_argument("--readonly", action="store_true")
    return parser


def main():
    set_windows_app_id(APP_USER_MODEL_ID)

    raw_argv = sys.argv[1:]
    env_args = os.environ.get("INFOLIGHT_ARGS", "").strip()
    if env_args:
        raw_argv = env_args.split() + raw_argv

    all_eggs = fetch_github_eastereggs()
    today = datetime.now()
    triggered_eggs: list[dict] = []
    injected_tokens: list[str] = []

    for egg in all_eggs:
        trig = egg["trigger"]
        if trig in raw_argv or matches_date_trigger(trig, today):
            triggered_eggs.append(egg)
            if egg["target_args"]:
                injected_tokens.extend(egg["target_args"].split())

    merged_argv = [a for a in raw_argv if a not in {e["trigger"] for e in triggered_eggs}] + injected_tokens
    parser = build_arg_parser()
    cli_args, _ = parser.parse_known_args(merged_argv)

    root = tk.Tk()
    NotebookApp(root, cli_args, triggered_eggs)
    root.mainloop()


if __name__ == "__main__":
    main()
