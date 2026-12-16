import argparse
import base64
import datetime
import json
import os
import re
import shlex
import sys
import threading
import tkinter as tk
from tkinter import colorchooser, filedialog, font, messagebox, simpledialog, ttk
import urllib.error
import urllib.request

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

APP_TITLE = "InfoLight Notebook"
APP_VERSION = "vB27.1.5"
EASTER_EGG_GITHUB_API = "https://api.github.com/repos/InfoLight-pl/InfoLight/contents/esteregg"
EASTER_EGG_RAW_BASE = "https://raw.githubusercontent.com/InfoLight-pl/InfoLight/main/esteregg"


def _last_sunday_of_month(year: int, month: int) -> datetime.date:
    if month == 12:
        next_month = datetime.date(year + 1, 1, 1)
    else:
        next_month = datetime.date(year, month + 1, 1)
    last_day = next_month - datetime.timedelta(days=1)
    offset = (last_day.weekday() + 1) % 7
    return last_day - datetime.timedelta(days=offset)


def _is_eu_dst(utc_dt: datetime.datetime) -> bool:
    year = utc_dt.year
    start_dst = datetime.datetime.combine(_last_sunday_of_month(year, 3), datetime.time(1, 0), tzinfo=datetime.timezone.utc)
    end_dst = datetime.datetime.combine(_last_sunday_of_month(year, 10), datetime.time(1, 0), tzinfo=datetime.timezone.utc)
    return start_dst <= utc_dt < end_dst


def _get_fallback_tz(tz_name: str, ref_utc: datetime.datetime | None = None):
    if ref_utc is None:
        ref_utc = datetime.datetime.now(datetime.timezone.utc)
    key = tz_name.strip()
    eu_dst = _is_eu_dst(ref_utc)

    fixed_map = {
        "UTC": datetime.timezone.utc,
        "GMT": datetime.timezone.utc,
        "Europe/Warsaw": datetime.timezone(datetime.timedelta(hours=2 if eu_dst else 1), name="CEST" if eu_dst else "CET"),
        "Europe/Berlin": datetime.timezone(datetime.timedelta(hours=2 if eu_dst else 1), name="CEST" if eu_dst else "CET"),
        "Europe/Paris": datetime.timezone(datetime.timedelta(hours=2 if eu_dst else 1), name="CEST" if eu_dst else "CET"),
        "Europe/Rome": datetime.timezone(datetime.timedelta(hours=2 if eu_dst else 1), name="CEST" if eu_dst else "CET"),
        "Europe/Madrid": datetime.timezone(datetime.timedelta(hours=2 if eu_dst else 1), name="CEST" if eu_dst else "CET"),
        "Europe/London": datetime.timezone(datetime.timedelta(hours=1 if eu_dst else 0), name="BST" if eu_dst else "GMT"),
        "Europe/Kyiv": datetime.timezone(datetime.timedelta(hours=3 if eu_dst else 2), name="EEST" if eu_dst else "EET"),
        "America/New_York": datetime.timezone(datetime.timedelta(hours=-4 if eu_dst else -5), name="EDT" if eu_dst else "EST"),
        "America/Chicago": datetime.timezone(datetime.timedelta(hours=-5 if eu_dst else -6), name="CDT" if eu_dst else "CST"),
        "America/Denver": datetime.timezone(datetime.timedelta(hours=-6 if eu_dst else -7), name="MDT" if eu_dst else "MST"),
        "America/Los_Angeles": datetime.timezone(datetime.timedelta(hours=-7 if eu_dst else -8), name="PDT" if eu_dst else "PST"),
        "Asia/Tokyo": datetime.timezone(datetime.timedelta(hours=9), name="JST"),
        "Asia/Seoul": datetime.timezone(datetime.timedelta(hours=9), name="KST"),
        "Asia/Shanghai": datetime.timezone(datetime.timedelta(hours=8), name="CST"),
        "Australia/Sydney": datetime.timezone(datetime.timedelta(hours=10 if eu_dst else 11), name="AEST"),
    }
    return fixed_map.get(key)


def resolve_timezone(tz_name: str, ref_utc: datetime.datetime | None = None):
    if ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name)
        except Exception:
            pass
    return _get_fallback_tz(tz_name, ref_utc)


def convert_timezone_moment(moment_str: str, tz_name: str) -> str:
    try:
        dt_naive = datetime.datetime.strptime(moment_str.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        try:
            dt_naive = datetime.datetime.strptime(moment_str.strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return f"[błędna data: {moment_str}]"

    local_tz = datetime.datetime.now().astimezone().tzinfo
    dt_local = dt_naive.replace(tzinfo=local_tz)
    dt_utc = dt_local.astimezone(datetime.timezone.utc)

    target_tz = resolve_timezone(tz_name, dt_utc)
    if target_tz is None:
        return f"[nieznana strefa: {tz_name}]"

    converted = dt_utc.astimezone(target_tz)
    return converted.strftime("%Y-%m-%d %H:%M (%Z)")


def parse_easter_egg_line(line: str):
    """
    Parsuje wpis z bazy esteregg w formacie:
    (argument uruchamiający esteregg) - (argumenty które uruchamia esteregg) (opcjonalny kod w python)
    """
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None

    m = re.match(
        r"^\((?P<trigger>[^)]+)\)\s*-\s*\((?P<launched>[^)]*)\)(?:\s*\((?P<pycode>.*)\))?$",
        stripped,
    )
    if not m:
        return None

    trigger = m.group("trigger").strip()
    launched = m.group("launched").strip()
    pycode = (m.group("pycode") or "").strip()
    return {
        "trigger": trigger,
        "launched": launched,
        "pycode": pycode,
        "raw": stripped,
    }


def fetch_easter_eggs_from_github(timeout: float = 5.0) -> list[dict]:
    """Pobiera i parsuje wpisy easteregg z repozytorium InfoLight-pl/InfoLight/esteregg."""
    entries = []
    req = urllib.request.Request(
        EASTER_EGG_GITHUB_API,
        headers={"User-Agent": f"InfoLight-Notebook/{APP_VERSION}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8", errors="replace"))

    files_to_read = []
    if isinstance(payload, dict) and payload.get("type") == "file":
        files_to_read.append(payload)
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict) and item.get("type") == "file":
                files_to_read.append(item)

    for f_info in files_to_read:
        dl_url = f_info.get("download_url")
        if not dl_url:
            continue
        f_req = urllib.request.Request(
            dl_url,
            headers={"User-Agent": f"InfoLight-Notebook/{APP_VERSION}"},
        )
        with urllib.request.urlopen(f_req, timeout=timeout) as f_resp:
            content = f_resp.read().decode("utf-8", errors="replace")
        for line in content.splitlines():
            parsed = parse_easter_egg_line(line)
            if parsed:
                parsed["source_file"] = f_info.get("name", "esteregg")
                entries.append(parsed)

    return entries


def split_cli_tokens(raw_args: list[str]) -> list[str]:
    tokens = []
    for item in raw_args:
        if " " in item and not os.path.exists(item):
            try:
                tokens.extend(shlex.split(item))
            except ValueError:
                tokens.extend(item.split())
        else:
            tokens.append(item)
    return tokens


def collect_active_cli_args() -> list[str]:
    cli = list(sys.argv[1:])
    env_args = os.environ.get("INFOLIGHT_ARGS", "").strip()
    if env_args and not cli:
        cli = split_cli_tokens([env_args])
    else:
        cli = split_cli_tokens(cli)
    return cli


class NotebookApp:
    TAG_PATTERN = re.compile(
        r"\{\{(?P<kind>CHECKBOX|INPUT|RADIO|SELECT|DATE|TIME|TZ|BTN|COUNTER|RATING|PROGRESS|NOTE|LINE)(?::(?P<body1>[^}]*))?\}\}"
        r"|\[\[IL_(?P<il_kind>[A-Z_]+)(?::(?P<body2>[^\]]*))?\]\]"
    )

    def __init__(self, root: tk.Tk, cli_options: dict | None = None, matched_eggs: list[dict] | None = None):
        self.root = root
        self.cli_options = cli_options or {}
        self.matched_eggs = matched_eggs or []

        self.current_file: str | None = None
        self.current_encoding: str = self.cli_options.get("encoding") or "utf-8"
        self.is_modified: bool = False
        self.form_mode: bool = bool(self.cli_options.get("form", False))
        self.hex_mode: bool = bool(self.cli_options.get("hex", False))
        self.dark_mode: bool = bool(self.cli_options.get("dark", False))
        self.readonly_mode: bool = bool(self.cli_options.get("readonly", False))

        self.raw_source_text: str = ""
        self._last_insert_index: str = "1.0"
        self.embedded_widgets: list[dict] = []
        self.radio_groups: dict[str, tk.StringVar] = {}
        self.active_easter_eggs: list[dict] = []

        self.font_family = self.cli_options.get("font_family") or "Consolas"
        self.font_size = int(self.cli_options.get("font_size") or 11)
        self.text_font = font.Font(family=self.font_family, size=self.font_size)

        self.root.title(f"{APP_TITLE} ({APP_VERSION}) - Nowy dokument")
        self.root.geometry("980x660")

        self._build_menu()
        self._build_toolbar()
        self._build_editor()
        self._build_statusbar()
        self._apply_theme()

        if self.cli_options.get("autotime"):
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            self.text.insert("1.0", f"{now_str}\n")

        initial_file = self.cli_options.get("file")
        if initial_file and os.path.isfile(initial_file):
            self.load_file(initial_file)
        elif self.form_mode:
            self.toggle_form_mode(force=True)

        cursor_pos = self.cli_options.get("cursor")
        if cursor_pos and not self.form_mode:
            try:
                self.text.mark_set(tk.INSERT, cursor_pos)
                self.text.see(tk.INSERT)
            except tk.TclError:
                pass

        if self.readonly_mode:
            self.text.configure(state=tk.DISABLED)

        self.root.protocol("WM_DELETE_WINDOW", self.on_exit)

        if self.matched_eggs:
            self.root.after(150, lambda: self._run_matched_easter_eggs(self.matched_eggs))

    def _build_menu(self):
        self.menubar = tk.Menu(self.root)

        file_menu = tk.Menu(self.menubar, tearoff=0)
        file_menu.add_command(label="Nowy", accelerator="Ctrl+N", command=self.new_file)
        file_menu.add_command(label="Otwórz...", accelerator="Ctrl+O", command=self.open_file)
        file_menu.add_command(label="Zapisz", accelerator="Ctrl+S", command=self.save_file)
        file_menu.add_command(label="Zapisz jako...", accelerator="Ctrl+Shift+S", command=self.save_file_as)
        file_menu.add_separator()
        file_menu.add_command(label="Kodowanie znaków...", command=self.choose_encoding)
        file_menu.add_separator()
        file_menu.add_command(label="Zakończ", accelerator="Alt+F4", command=self.on_exit)
        self.menubar.add_cascade(label="Plik", menu=file_menu)

        edit_menu = tk.Menu(self.menubar, tearoff=0)
        edit_menu.add_command(label="Cofnij", accelerator="Ctrl+Z", command=lambda: self._safe_edit("edit_undo"))
        edit_menu.add_command(label="Ponów", accelerator="Ctrl+Y", command=lambda: self._safe_edit("edit_redo"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Wytnij", accelerator="Ctrl+X", command=lambda: self.text.event_generate("<<Cut>>"))
        edit_menu.add_command(label="Kopiuj", accelerator="Ctrl+C", command=lambda: self.text.event_generate("<<Copy>>"))
        edit_menu.add_command(label="Wklej", accelerator="Ctrl+V", command=lambda: self.text.event_generate("<<Paste>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Znajdź...", accelerator="Ctrl+F", command=self.find_text)
        edit_menu.add_command(label="Zaznacz wszystko", accelerator="Ctrl+A", command=self.select_all)
        self.menubar.add_cascade(label="Edycja", menu=edit_menu)

        insert_menu = tk.Menu(self.menubar, tearoff=0)
        insert_menu.add_command(label="Pole wyboru (Checkbox)", command=self.insert_checkbox)
        insert_menu.add_command(label="Pole tekstowe (Input)", command=self.insert_input)
        insert_menu.add_command(label="Przycisk wyboru (Radio)", command=self.insert_radio)
        insert_menu.add_command(label="Lista rozwijana (Select)", command=self.insert_select)
        insert_menu.add_separator()
        insert_menu.add_command(label="Przycisk akcji (Button)", command=self.insert_button)
        insert_menu.add_command(label="Licznik (+/- Counter)", command=self.insert_counter)
        insert_menu.add_command(label="Ocena (Gwiazdki 1-5)", command=self.insert_rating)
        insert_menu.add_command(label="Pasek postępu (Progress)", command=self.insert_progress)
        insert_menu.add_separator()
        insert_menu.add_command(label="Aktualna data", command=self.insert_date)
        insert_menu.add_command(label="Aktualny czas", command=self.insert_time)
        insert_menu.add_command(label="Znacznik strefy czasowej (TZ)", command=self.insert_timezone_tag)
        insert_menu.add_command(label="Notatka / komentarz", command=self.insert_note)
        insert_menu.add_command(label="Linia oddzielająca", command=self.insert_line)
        self.menubar.add_cascade(label="Wstaw (.il_odt / .il_doc)", menu=insert_menu)

        view_menu = tk.Menu(self.menubar, tearoff=0)
        view_menu.add_command(label="Przełącz tryb formularza / źródła", accelerator="Ctrl+R", command=self.toggle_form_mode)
        view_menu.add_command(label="Podgląd HEX", accelerator="Ctrl+H", command=self.toggle_hex_mode)
        view_menu.add_separator()
        view_menu.add_command(label="Tryb ciemny / jasny", command=self.toggle_dark_mode)
        view_menu.add_command(label="Czcionka i rozmiar...", command=self.choose_font)
        self.menubar.add_cascade(label="Widok", menu=view_menu)

        tools_menu = tk.Menu(self.menubar, tearoff=0)
        tools_menu.add_command(label="Sprawdź bazę Easter Eggów (GitHub)...", command=self.check_easter_eggs_dialog)
        tools_menu.add_command(label="Statystyki dokumentu", command=self.show_stats)
        self.menubar.add_cascade(label="Narzędzia", menu=tools_menu)

        self.root.config(menu=self.menubar)

        self.root.bind("<Control-n>", lambda e: self.new_file())
        self.root.bind("<Control-o>", lambda e: self.open_file())
        self.root.bind("<Control-s>", lambda e: self.save_file())
        self.root.bind("<Control-S>", lambda e: self.save_file_as())
        self.root.bind("<Control-f>", lambda e: self.find_text())
        self.root.bind("<Control-r>", lambda e: self.toggle_form_mode())
        self.root.bind("<Control-h>", lambda e: self.toggle_hex_mode())

    def _build_toolbar(self):
        self.toolbar = ttk.Frame(self.root, padding=(6, 4))
        self.toolbar.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(self.toolbar, text="Nowy", width=7, command=self.new_file).pack(side=tk.LEFT, padx=2)
        ttk.Button(self.toolbar, text="Otwórz", width=8, command=self.open_file).pack(side=tk.LEFT, padx=2)
        ttk.Button(self.toolbar, text="Zapisz", width=8, command=self.save_file).pack(side=tk.LEFT, padx=2)

        ttk.Separator(self.toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=6)

        self.btn_form = ttk.Button(self.toolbar, text="Tryb formularza (Ctrl+R)", command=self.toggle_form_mode)
        self.btn_form.pack(side=tk.LEFT, padx=2)

        self.btn_hex = ttk.Button(self.toolbar, text="HEX", width=6, command=self.toggle_hex_mode)
        self.btn_hex.pack(side=tk.LEFT, padx=2)

        ttk.Separator(self.toolbar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=6)

        ttk.Button(self.toolbar, text="+ Checkbox", command=self.insert_checkbox).pack(side=tk.LEFT, padx=2)
        ttk.Button(self.toolbar, text="+ Input", command=self.insert_input).pack(side=tk.LEFT, padx=2)
        ttk.Button(self.toolbar, text="+ Data/Czas", command=self.insert_timezone_tag).pack(side=tk.LEFT, padx=2)

    def _build_editor(self):
        self.editor_frame = ttk.Frame(self.root)
        self.editor_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.scrollbar_y = ttk.Scrollbar(self.editor_frame, orient=tk.VERTICAL)
        self.scrollbar_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.text = tk.Text(
            self.editor_frame,
            wrap=tk.WORD,
            undo=True,
            font=self.text_font,
            yscrollcommand=self.scrollbar_y.set,
            padx=10,
            pady=8,
        )
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar_y.config(command=self.text.yview)

        self.text.bind("<<Modified>>", self._on_text_modified)
        self.text.bind("<KeyRelease>", self._update_cursor_status)
        self.text.bind("<ButtonRelease-1>", self._update_cursor_status)
        self.text.bind("<FocusOut>", self._remember_cursor_index)

    def _build_statusbar(self):
        self.statusbar = ttk.Frame(self.root, padding=(8, 3))
        self.statusbar.pack(side=tk.BOTTOM, fill=tk.X)

        self.status_left = ttk.Label(self.statusbar, text="Gotowy | Tryb: Edytor tekstu")
        self.status_left.pack(side=tk.LEFT)

        self.status_right = ttk.Label(self.statusbar, text=f"Kodowanie: {self.current_encoding.upper()} | Wiersz: 1, Kol: 1")
        self.status_right.pack(side=tk.RIGHT)

    def _apply_theme(self):
        if self.dark_mode:
            bg, fg, ins = "#1e1e1e", "#e6e6e6", "#ffffff"
        else:
            bg, fg, ins = "#ffffff", "#111111", "#000000"
        self.text.configure(bg=bg, fg=fg, insertbackground=ins)

    def toggle_dark_mode(self):
        self.dark_mode = not self.dark_mode
        self._apply_theme()

    def _remember_cursor_index(self, event=None):
        try:
            self._last_insert_index = self.text.index(tk.INSERT)
        except tk.TclError:
            pass

    def _update_cursor_status(self, event=None):
        self._remember_cursor_index()
        try:
            idx = self.text.index(tk.INSERT)
            line, col = idx.split(".")
            mode_label = "HEX" if self.hex_mode else ("Formularz (.il_doc)" if self.form_mode else "Edytor źródła")
            egg_suffix = f" | Egg: {len(self.active_easter_eggs)}" if self.active_easter_eggs else ""
            self.status_left.config(text=f"Tryb: {mode_label}{egg_suffix}")
            self.status_right.config(text=f"Kodowanie: {self.current_encoding.upper()} | Wiersz: {line}, Kol: {int(col) + 1}")
        except tk.TclError:
            pass

    def _on_text_modified(self, event=None):
        if self.text.edit_modified():
            self.is_modified = True
            self._update_title()
            self.text.edit_modified(False)

    def _update_title(self):
        name = os.path.basename(self.current_file) if self.current_file else "Nowy dokument"
        star = "*" if self.is_modified else ""
        self.root.title(f"{APP_TITLE} ({APP_VERSION}) - {star}{name}")

    def _safe_edit(self, method_name: str):
        try:
            getattr(self.text, method_name)()
        except tk.TclError:
            pass

    def _get_source_cursor_offset(self) -> int:
        if not self.form_mode:
            idx = self.text.index(tk.INSERT) if self.text.focus_get() == self.text else self._last_insert_index
            try:
                prefix = self.text.get("1.0", idx)
                return len(prefix)
            except tk.TclError:
                return len(self.text.get("1.0", "end-1c"))

        # W trybie formularza przeliczamy pozycję kursora względem osadzonych widgetów
        idx = self.text.index(tk.INSERT) if self.text.focus_get() == self.text else self._last_insert_index
        try:
            dump_items = self.text.dump("1.0", idx, text=True, window=True)
        except tk.TclError:
            return len(self.raw_source_text)

        widget_map = {str(w["widget"]): w["tag_text"] for w in self.embedded_widgets}
        reconstructed = []
        for key, val, _pos in dump_items:
            if key == "text":
                reconstructed.append(val)
            elif key == "window" and val in widget_map:
                reconstructed.append(widget_map[val])
        return len("".join(reconstructed))

    def _serialize_form_to_source(self) -> str:
        if not self.form_mode:
            return self.text.get("1.0", "end-1c")

        dump_items = self.text.dump("1.0", "end-1c", text=True, window=True)
        widget_map = {str(w["widget"]): w for w in self.embedded_widgets}
        parts = []
        for key, val, _pos in dump_items:
            if key == "text":
                parts.append(val)
            elif key == "window" and val in widget_map:
                info = widget_map[val]
                parts.append(self._format_widget_tag(info))
        self.raw_source_text = "".join(parts)
        return self.raw_source_text

    def _format_widget_tag(self, info: dict) -> str:
        kind = info["kind"]
        if kind == "CHECKBOX":
            state = "1" if info["var"].get() else "0"
            return f"{{{{CHECKBOX:{info['label']}|{state}}}}}"
        if kind == "INPUT":
            return f"{{{{INPUT:{info['label']}|{info['var'].get()}}}}}"
        if kind == "RADIO":
            selected = "1" if info["group_var"].get() == info["label"] else "0"
            return f"{{{{RADIO:{info['group']}|{info['label']}|{selected}}}}}"
        if kind == "SELECT":
            opts = ",".join(info["options"])
            return f"{{{{SELECT:{info['label']}|{opts}|{info['var'].get()}}}}}"
        if kind == "COUNTER":
            return f"{{{{COUNTER:{info['label']}|{info['var'].get()}}}}}"
        if kind == "RATING":
            return f"{{{{RATING:{info['label']}|{info['var'].get()}}}}}"
        if kind == "PROGRESS":
            return f"{{{{PROGRESS:{info['label']}|{info['var'].get()}}}}}"
        return info.get("tag_text", "")

    def _insert_snippet(self, snippet: str):
        if self.readonly_mode:
            messagebox.showinfo(APP_TITLE, "Dokument jest otwarty w trybie tylko do odczytu.")
            return
        if self.hex_mode:
            messagebox.showinfo(APP_TITLE, "Wyłącz podgląd HEX przed wstawieniem elementu.")
            return

        if self.form_mode:
            offset = self._get_source_cursor_offset()
            current_src = self._serialize_form_to_source()
            new_src = current_src[:offset] + snippet + current_src[offset:]
            self.raw_source_text = new_src
            self._render_form_view(new_src, target_offset=offset + len(snippet))
        else:
            idx = self.text.index(tk.INSERT) if self.text.focus_get() == self.text else self._last_insert_index
            self.text.insert(idx, snippet)
            self.text.mark_set(tk.INSERT, f"{idx}+{len(snippet)}c")
            self.text.see(tk.INSERT)
            self._remember_cursor_index()

        self.is_modified = True
        self._update_title()
        self._update_cursor_status()

    def _create_widget_for_match(self, kind: str, body: str, full_tag: str):
        parts = [p.strip() for p in (body or "").split("|")]

        if kind in ("CHECKBOX", "IL_CHECKBOX"):
            label = parts[0] if parts and parts[0] else "Opcja"
            checked = (len(parts) > 1 and parts[1] in ("1", "true", "True", "tak", "x"))
            var = tk.BooleanVar(value=checked)
            cb = tk.Checkbutton(self.text, text=label, variable=var, cursor="hand2")
            return cb, {"widget": cb, "kind": "CHECKBOX", "label": label, "var": var, "tag_text": full_tag}

        if kind in ("INPUT", "IL_INPUT"):
            label = parts[0] if parts and parts[0] else ""
            val = parts[1] if len(parts) > 1 else ""
            frame = tk.Frame(self.text)
            if label:
                tk.Label(frame, text=f"{label}: ").pack(side=tk.LEFT)
            var = tk.StringVar(value=val)
            entry = tk.Entry(frame, textvariable=var, width=22)
            entry.pack(side=tk.LEFT)
            return frame, {"widget": frame, "kind": "INPUT", "label": label, "var": var, "tag_text": full_tag}

        if kind == "RADIO":
            group = parts[0] if parts and parts[0] else "grupa1"
            label = parts[1] if len(parts) > 1 else "Wybór"
            selected = len(parts) > 2 and parts[2] in ("1", "true", "True")
            if group not in self.radio_groups:
                self.radio_groups[group] = tk.StringVar(value=label if selected else "")
            elif selected:
                self.radio_groups[group].set(label)
            rb = tk.Radiobutton(self.text, text=label, variable=self.radio_groups[group], value=label, cursor="hand2")
            return rb, {"widget": rb, "kind": "RADIO", "group": group, "label": label, "group_var": self.radio_groups[group], "tag_text": full_tag}

        if kind == "SELECT":
            label = parts[0] if parts and parts[0] else ""
            options = [o.strip() for o in (parts[1] if len(parts) > 1 else "Opcja 1,Opcja 2").split(",") if o.strip()]
            current = parts[2] if len(parts) > 2 and parts[2] in options else (options[0] if options else "")
            frame = tk.Frame(self.text)
            if label:
                tk.Label(frame, text=f"{label}: ").pack(side=tk.LEFT)
            var = tk.StringVar(value=current)
            combo = ttk.Combobox(frame, textvariable=var, values=options, state="readonly", width=18)
            combo.pack(side=tk.LEFT)
            return frame, {"widget": frame, "kind": "SELECT", "label": label, "options": options, "var": var, "tag_text": full_tag}

        if kind in ("BTN", "IL_BUTTON"):
            label = parts[0] if parts and parts[0] else "Kliknij"
            msg = parts[1] if len(parts) > 1 else f"Kliknięto przycisk: {label}"
            btn = tk.Button(self.text, text=label, command=lambda m=msg: messagebox.showinfo(APP_TITLE, m), cursor="hand2")
            return btn, {"widget": btn, "kind": "BTN", "label": label, "tag_text": full_tag}

        if kind == "COUNTER":
            label = parts[0] if parts and parts[0] else "Licznik"
            try:
                init_val = int(parts[1]) if len(parts) > 1 else 0
            except ValueError:
                init_val = 0
            frame = tk.Frame(self.text, bd=1, relief=tk.GROOVE, padx=4, pady=1)
            tk.Label(frame, text=f"{label}: ").pack(side=tk.LEFT)
            var = tk.IntVar(value=init_val)
            tk.Button(frame, text="-", width=2, command=lambda v=var: v.set(v.get() - 1)).pack(side=tk.LEFT)
            tk.Label(frame, textvariable=var, width=4).pack(side=tk.LEFT)
            tk.Button(frame, text="+", width=2, command=lambda v=var: v.set(v.get() + 1)).pack(side=tk.LEFT)
            return frame, {"widget": frame, "kind": "COUNTER", "label": label, "var": var, "tag_text": full_tag}

        if kind == "RATING":
            label = parts[0] if parts and parts[0] else "Ocena"
            try:
                stars = max(0, min(5, int(parts[1]))) if len(parts) > 1 else 3
            except ValueError:
                stars = 3
            var = tk.IntVar(value=stars)
            frame = tk.Frame(self.text)
            tk.Label(frame, text=f"{label}: ").pack(side=tk.LEFT)
            star_btns = []

            def refresh_stars(val=var, btns=star_btns):
                cur = val.get()
                for idx_s, b in enumerate(btns, start=1):
                    b.config(text="★" if idx_s <= cur else "☆")

            for i in range(1, 6):
                b = tk.Button(frame, text="★" if i <= stars else "☆", bd=0, command=lambda n=i: (var.set(n), refresh_stars()))
                b.pack(side=tk.LEFT)
                star_btns.append(b)
            return frame, {"widget": frame, "kind": "RATING", "label": label, "var": var, "tag_text": full_tag}

        if kind == "PROGRESS":
            label = parts[0] if parts and parts[0] else "Postęp"
            try:
                pct = max(0, min(100, int(parts[1]))) if len(parts) > 1 else 50
            except ValueError:
                pct = 50
            var = tk.IntVar(value=pct)
            frame = tk.Frame(self.text)
            tk.Label(frame, text=f"{label}: ").pack(side=tk.LEFT)
            pb = ttk.Progressbar(frame, variable=var, maximum=100, length=120)
            pb.pack(side=tk.LEFT, padx=4)
            tk.Label(frame, text=f"{pct}%").pack(side=tk.LEFT)
            return frame, {"widget": frame, "kind": "PROGRESS", "label": label, "var": var, "tag_text": full_tag}

        if kind == "DATE":
            val = parts[0] if parts and parts[0] else datetime.date.today().isoformat()
            lbl = tk.Label(self.text, text=f"📅 {val}", bg="#eef6ff", fg="#0b4f8a", padx=4)
            return lbl, {"widget": lbl, "kind": "DATE", "tag_text": full_tag}

        if kind == "TIME":
            val = parts[0] if parts and parts[0] else datetime.datetime.now().strftime("%H:%M")
            lbl = tk.Label(self.text, text=f"🕒 {val}", bg="#eef6ff", fg="#0b4f8a", padx=4)
            return lbl, {"widget": lbl, "kind": "TIME", "tag_text": full_tag}

        if kind == "TZ":
            moment = parts[0] if parts and parts[0] else datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            tz_name = parts[1] if len(parts) > 1 and parts[1] else "Europe/Warsaw"
            converted = convert_timezone_moment(moment, tz_name)
            lbl = tk.Label(self.text, text=f"🌐 {converted}", bg="#eef6ff", fg="#0b4f8a", padx=4)
            return lbl, {"widget": lbl, "kind": "TZ", "tag_text": full_tag}

        if kind == "NOTE":
            note_txt = parts[0] if parts else ""
            lbl = tk.Label(self.text, text=f"📝 {note_txt}", bg="#fff8dc", fg="#5c4800", padx=6, pady=1)
            return lbl, {"widget": lbl, "kind": "NOTE", "tag_text": full_tag}

        if kind == "LINE":
            sep = ttk.Separator(self.text, orient=tk.HORIZONTAL)
            sep.configure(width=520)
            return sep, {"widget": sep, "kind": "LINE", "tag_text": full_tag}

        return None, None

    def _render_form_view(self, source_text: str, target_offset: int | None = None):
        self.text.configure(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.embedded_widgets.clear()
        self.radio_groups.clear()

        pos = 0
        cursor_tk_index = "end-1c"
        cursor_placed = False

        for match in self.TAG_PATTERN.finditer(source_text):
            start, end = match.span()
            if start > pos:
                chunk = source_text[pos:start]
                if target_offset is not None and not cursor_placed and pos <= target_offset <= start:
                    rel = target_offset - pos
                    self.text.insert(tk.END, chunk[:rel])
                    cursor_tk_index = self.text.index("end-1c")
                    self.text.insert(tk.END, chunk[rel:])
                    cursor_placed = True
                else:
                    self.text.insert(tk.END, chunk)

            kind = match.group("kind") or match.group("il_kind")
            body = match.group("body1") if match.group("kind") else match.group("body2")
            full_tag = match.group(0)

            widget, meta = self._create_widget_for_match(kind, body or "", full_tag)
            if widget is not None and meta is not None:
                self.text.window_create(tk.END, window=widget)
                self.embedded_widgets.append(meta)
            else:
                self.text.insert(tk.END, full_tag)

            if target_offset is not None and not cursor_placed and start < target_offset <= end:
                cursor_tk_index = self.text.index("end-1c")
                cursor_placed = True

            pos = end

        if pos < len(source_text):
            tail = source_text[pos:]
            if target_offset is not None and not cursor_placed and pos <= target_offset <= len(source_text):
                rel = target_offset - pos
                self.text.insert(tk.END, tail[:rel])
                cursor_tk_index = self.text.index("end-1c")
                self.text.insert(tk.END, tail[rel:])
                cursor_placed = True
            else:
                self.text.insert(tk.END, tail)

        if target_offset is not None:
            self.text.mark_set(tk.INSERT, cursor_tk_index)
            self.text.see(tk.INSERT)
            self._last_insert_index = cursor_tk_index

        if self.readonly_mode:
            self.text.configure(state=tk.DISABLED)

    def toggle_form_mode(self, force: bool | None = None):
        if self.hex_mode:
            self.toggle_hex_mode()

        new_state = (not self.form_mode) if force is None else force
        if new_state:
            offset = self._get_source_cursor_offset()
            self.raw_source_text = self.text.get("1.0", "end-1c")
            self.form_mode = True
            self._render_form_view(self.raw_source_text, target_offset=offset)
            self.btn_form.config(text="Edytor źródła (Ctrl+R)")
        else:
            offset = self._get_source_cursor_offset()
            src = self._serialize_form_to_source()
            self.form_mode = False
            self.text.configure(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.embedded_widgets.clear()
            self.text.insert("1.0", src)
            target_idx = f"1.0+{offset}c"
            self.text.mark_set(tk.INSERT, target_idx)
            self.text.see(tk.INSERT)
            self._last_insert_index = target_idx
            if self.readonly_mode:
                self.text.configure(state=tk.DISABLED)
            self.btn_form.config(text="Tryb formularza (Ctrl+R)")

        self._update_cursor_status()

    def toggle_hex_mode(self):
        if not self.hex_mode:
            if self.form_mode:
                self.toggle_form_mode(force=False)
            self.raw_source_text = self.text.get("1.0", "end-1c")
            raw_bytes = self.raw_source_text.encode(self.current_encoding, errors="replace")
            lines = []
            for i in range(0, len(raw_bytes), 16):
                chunk = raw_bytes[i : i + 16]
                hex_part = " ".join(f"{b:02X}" for b in chunk)
                ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
                lines.append(f"{i:08X}  {hex_part:<47}  |{ascii_part}|")
            self.hex_mode = True
            self.text.configure(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", "\n".join(lines))
            self.text.configure(state=tk.DISABLED)
            self.btn_hex.config(text="Tekst")
        else:
            self.hex_mode = False
            self.text.configure(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", self.raw_source_text)
            if self.readonly_mode:
                self.text.configure(state=tk.DISABLED)
            self.btn_hex.config(text="HEX")
        self._update_cursor_status()

    # --- Wstawianie znaczników ---
    def insert_checkbox(self):
        label = simpledialog.askstring(APP_TITLE, "Etykieta pola wyboru (Checkbox):", initialvalue="Zadanie", parent=self.root)
        if label is not None:
            self._insert_snippet(f"{{{{CHECKBOX:{label}|0}}}}")

    def insert_input(self):
        label = simpledialog.askstring(APP_TITLE, "Etykieta pola tekstowego:", initialvalue="Pole", parent=self.root)
        if label is not None:
            self._insert_snippet(f"{{{{INPUT:{label}|}}}}")

    def insert_radio(self):
        group = simpledialog.askstring(APP_TITLE, "Nazwa grupy opcji (Radio):", initialvalue="grupa1", parent=self.root)
        if not group:
            return
        label = simpledialog.askstring(APP_TITLE, "Etykieta przycisku wyboru:", initialvalue="Opcja A", parent=self.root)
        if label is not None:
            self._insert_snippet(f"{{{{RADIO:{group}|{label}|0}}}}")

    def insert_select(self):
        label = simpledialog.askstring(APP_TITLE, "Etykieta listy rozwijanej:", initialvalue="Wybierz", parent=self.root)
        if label is None:
            return
        opts = simpledialog.askstring(APP_TITLE, "Opcje oddzielone przecinkiem:", initialvalue="Opcja 1,Opcja 2,Opcja 3", parent=self.root)
        if opts:
            first = opts.split(",")[0].strip()
            self._insert_snippet(f"{{{{SELECT:{label}|{opts}|{first}}}}}")

    def insert_button(self):
        label = simpledialog.askstring(APP_TITLE, "Tekst na przycisku:", initialvalue="Zatwierdź", parent=self.root)
        if label is not None:
            msg = simpledialog.askstring(APP_TITLE, "Komunikat po kliknięciu:", initialvalue="Zatwierdzono!", parent=self.root)
            self._insert_snippet(f"{{{{BTN:{label}|{msg or ''}}}}}")

    def insert_counter(self):
        label = simpledialog.askstring(APP_TITLE, "Nazwa licznika:", initialvalue="Licznik", parent=self.root)
        if label is not None:
            self._insert_snippet(f"{{{{COUNTER:{label}|0}}}}")

    def insert_rating(self):
        label = simpledialog.askstring(APP_TITLE, "Etykieta oceny (1-5):", initialvalue="Ocena", parent=self.root)
        if label is not None:
            self._insert_snippet(f"{{{{RATING:{label}|3}}}}")

    def insert_progress(self):
        label = simpledialog.askstring(APP_TITLE, "Etykieta paska postępu:", initialvalue="Postęp", parent=self.root)
        if label is not None:
            val = simpledialog.askinteger(APP_TITLE, "Wartość procentowa (0-100):", initialvalue=50, minvalue=0, maxvalue=100, parent=self.root)
            if val is not None:
                self._insert_snippet(f"{{{{PROGRESS:{label}|{val}}}}}")

    def insert_date(self):
        self._insert_snippet(f"{{{{DATE:{datetime.date.today().isoformat()}}}}}")

    def insert_time(self):
        self._insert_snippet(f"{{{{TIME:{datetime.datetime.now().strftime('%H:%M')}}}}}")

    def insert_timezone_tag(self):
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        tz = simpledialog.askstring(APP_TITLE, "Strefa czasowa (np. Europe/Warsaw, America/New_York, Asia/Tokyo):", initialvalue="Europe/Warsaw", parent=self.root)
        if tz:
            self._insert_snippet(f"{{{{TZ:{now_str}|{tz.strip()}}}}}")

    def insert_note(self):
        txt = simpledialog.askstring(APP_TITLE, "Treść notatki / komentarza:", parent=self.root)
        if txt:
            self._insert_snippet(f"{{{{NOTE:{txt}}}}}")

    def insert_line(self):
        self._insert_snippet("\n{{LINE}}\n")

    # --- Operacje na plikach ---
    def _confirm_discard(self) -> bool:
        if not self.is_modified:
            return True
        ans = messagebox.askyesnocancel(APP_TITLE, "Dokument zawiera niezapisane zmiany. Zapisać przed kontynuowaniem?")
        if ans is None:
            return False
        if ans:
            return self.save_file()
        return True

    def new_file(self):
        if not self._confirm_discard():
            return
        if self.hex_mode:
            self.toggle_hex_mode()
        self.form_mode = False
        self.btn_form.config(text="Tryb formularza (Ctrl+R)")
        self.text.configure(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.embedded_widgets.clear()
        self.raw_source_text = ""
        self.current_file = None
        self.is_modified = False
        self._update_title()
        self._update_cursor_status()

    def open_file(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="Otwórz dokument",
            filetypes=[
                ("Dokumenty InfoLight", "*.il_doc *.il_odt *.il_note"),
                ("Pliki tekstowe", "*.txt"),
                ("Wszystkie pliki", "*.*"),
            ],
        )
        if path:
            self.load_file(path)

    def load_file(self, path: str):
        try:
            with open(path, "r", encoding=self.current_encoding, errors="replace") as f:
                content = f.read()
        except OSError as e:
            messagebox.showerror(APP_TITLE, f"Nie udało się otworzyć pliku:\n{e}")
            return

        if self.hex_mode:
            self.toggle_hex_mode()

        self.current_file = path
        self.raw_source_text = content
        ext = os.path.splitext(path)[1].lower()
        should_form = ext in (".il_doc", ".il_odt") or bool(self.TAG_PATTERN.search(content))

        if should_form:
            self.form_mode = True
            self.btn_form.config(text="Edytor źródła (Ctrl+R)")
            self._render_form_view(content, target_offset=0)
        else:
            self.form_mode = False
            self.btn_form.config(text="Tryb formularza (Ctrl+R)")
            self.text.configure(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.embedded_widgets.clear()
            self.text.insert("1.0", content)

        if self.readonly_mode:
            self.text.configure(state=tk.DISABLED)

        self.is_modified = False
        self._update_title()
        self._update_cursor_status()

    def save_file(self) -> bool:
        if not self.current_file:
            return self.save_file_as()
        return self._write_to_path(self.current_file)

    def save_file_as(self) -> bool:
        path = filedialog.asksaveasfilename(
            title="Zapisz dokument jako",
            defaultextension=".il_doc",
            filetypes=[
                ("Dokument InfoLight (.il_doc)", "*.il_doc"),
                ("Dokument tekstowy ODT InfoLight (.il_odt)", "*.il_odt"),
                ("Notatka InfoLight (.il_note)", "*.il_note"),
                ("Plik tekstowy (.txt)", "*.txt"),
                ("Wszystkie pliki", "*.*"),
            ],
        )
        if not path:
            return False
        self.current_file = path
        return self._write_to_path(path)

    def _write_to_path(self, path: str) -> bool:
        content = self._serialize_form_to_source() if self.form_mode else (
            self.raw_source_text if self.hex_mode else self.text.get("1.0", "end-1c")
        )
        try:
            with open(path, "w", encoding=self.current_encoding, errors="replace") as f:
                f.write(content)
        except OSError as e:
            messagebox.showerror(APP_TITLE, f"Błąd zapisu pliku:\n{e}")
            return False

        self.is_modified = False
        self._update_title()
        self.status_left.config(text=f"Zapisano: {os.path.basename(path)}")
        return True

    def choose_encoding(self):
        enc = simpledialog.askstring(APP_TITLE, "Podaj kodowanie (np. utf-8, cp1250, latin-1):", initialvalue=self.current_encoding, parent=self.root)
        if enc:
            try:
                "test".encode(enc.strip())
                self.current_encoding = enc.strip()
                self._update_cursor_status()
            except LookupError:
                messagebox.showerror(APP_TITLE, f"Nieznane kodowanie: {enc}")

    def choose_font(self):
        fam = simpledialog.askstring(APP_TITLE, "Nazwa czcionki:", initialvalue=self.font_family, parent=self.root)
        if fam:
            sz = simpledialog.askinteger(APP_TITLE, "Rozmiar czcionki:", initialvalue=self.font_size, minvalue=6, maxvalue=72, parent=self.root)
            if sz:
                self.font_family = fam.strip()
                self.font_size = sz
                self.text_font.configure(family=self.font_family, size=self.font_size)

    def find_text(self):
        query = simpledialog.askstring(APP_TITLE, "Szukaj tekstu:", parent=self.root)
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
        self.status_left.config(text=f"Znaleziono wystąpień '{query}': {count}")

    def select_all(self):
        self.text.tag_add(tk.SEL, "1.0", tk.END)
        self.text.mark_set(tk.INSERT, tk.END)

    def show_stats(self):
        src = self._serialize_form_to_source() if self.form_mode else (
            self.raw_source_text if self.hex_mode else self.text.get("1.0", "end-1c")
        )
        chars = len(src)
        words = len(src.split())
        lines = src.count("\n") + 1 if src else 0
        widgets_cnt = len(self.TAG_PATTERN.findall(src))
        messagebox.showinfo(
            APP_TITLE,
            f"Statystyki dokumentu:\n• Znaki: {chars}\n• Słowa: {words}\n• Wiersze: {lines}\n• Kontrolki interaktywne: {widgets_cnt}",
        )

    # --- Obsługa Easter Eggów z bazy InfoLight-pl/InfoLight/esteregg ---
    def _run_matched_easter_eggs(self, eggs: list[dict]):
        self.active_easter_eggs.extend(eggs)
        self._update_cursor_status()
        for egg in eggs:
            trig = egg["trigger"]
            launched = egg["launched"]
            pycode = egg["pycode"]
            if pycode:
                try:
                    exec_globals = {
                        "__builtins__": __builtins__,
                        "tk": tk,
                        "ttk": ttk,
                        "messagebox": messagebox,
                        "simpledialog": simpledialog,
                        "datetime": datetime,
                        "os": os,
                        "sys": sys,
                        "root": self.root,
                        "app": self,
                        "egg": egg,
                    }
                    exec(pycode, exec_globals)
                except Exception as exc:
                    messagebox.showerror(APP_TITLE, f"Błąd wykonania kodu Easter Egg ({trig}):\n{exc}")
            else:
                info_line = f"Aktywowano sekretny argument: {trig}"
                if launched:
                    info_line += f"\nUruchomione parametry: {launched}"
                messagebox.showinfo(f"{APP_TITLE} — Easter Egg", info_line)

    def check_easter_eggs_dialog(self):
        def worker():
            try:
                eggs = fetch_easter_eggs_from_github(timeout=6.0)
            except Exception as e:
                self.root.after(0, lambda err=e: messagebox.showerror(APP_TITLE, f"Nie udało się pobrać bazy esteregg z GitHub:\n{err}"))
                return

            def show_list():
                if not eggs:
                    messagebox.showinfo(APP_TITLE, "Baza esteregg na GitHub jest pusta lub nie zawiera poprawnych wpisów.")
                    return
                summary = "\n".join(
                    f"• ({e['trigger']}) -> ({e['launched'] or 'brak'})" + (" [kod Python]" if e["pycode"] else "")
                    for e in eggs
                )
                messagebox.showinfo(f"{APP_TITLE} — Baza esteregg ({len(eggs)})", summary)

            self.root.after(0, show_list)

        threading.Thread(target=worker, daemon=True).start()

    def on_exit(self):
        if self._confirm_discard():
            self.root.destroy()


def resolve_startup_easter_eggs(raw_tokens: list[str]) -> tuple[list[str], list[dict]]:
    """
    Sprawdza na GitHubie InfoLight-pl/InfoLight/esteregg, czy wśród argumentów startowych
    znajduje się argument uruchamiający easteregg. Jeśli tak — dopisuje zdefiniowane
    argumenty docelowe do listy argumentów startowych i zwraca dopasowane wpisy.
    """
    if not raw_tokens:
        return raw_tokens, []

    try:
        eggs = fetch_easter_eggs_from_github(timeout=4.0)
    except Exception:
        return raw_tokens, []

    if not eggs:
        return raw_tokens, []

    matched = []
    expanded_tokens = []
    eggs_by_trigger = {e["trigger"]: e for e in eggs}

    for tok in raw_tokens:
        if tok in eggs_by_trigger:
            egg = eggs_by_trigger[tok]
            matched.append(egg)
            if egg["launched"]:
                expanded_tokens.extend(split_cli_tokens([egg["launched"]]))
        else:
            expanded_tokens.append(tok)

    return expanded_tokens, matched


def parse_cli_arguments(tokens: list[str]) -> dict:
    parser = argparse.ArgumentParser(prog="Notebook", add_help=False)
    parser.add_argument("file", nargs="?", default=None)
    parser.add_argument("--encoding", default="utf-8")
    parser.add_argument("--font", dest="font_spec", default=None)
    parser.add_argument("--cursor", default=None)
    parser.add_argument("--autotime", action="store_true")
    parser.add_argument("--form", action="store_true")
    parser.add_argument("--dark", action="store_true")
    parser.add_argument("--hex", action="store_true")
    parser.add_argument("--readonly", action="store_true")

    known, _unknown = parser.parse_known_args(tokens)
    font_family, font_size = "Consolas", 11
    if known.font_spec:
        if ":" in known.font_spec:
            parts = known.font_spec.split(":", 1)
            font_family = parts[0] or "Consolas"
            try:
                font_size = int(parts[1])
            except ValueError:
                font_size = 11
        else:
            font_family = known.font_spec

    return {
        "file": known.file,
        "encoding": known.encoding,
        "font_family": font_family,
        "font_size": font_size,
        "cursor": known.cursor,
        "autotime": known.autotime,
        "form": known.form,
        "dark": known.dark,
        "hex": known.hex,
        "readonly": known.readonly,
    }


def main():
    raw_tokens = collect_active_cli_args()
    expanded_tokens, matched_eggs = resolve_startup_easter_eggs(raw_tokens)
    cli_opts = parse_cli_arguments(expanded_tokens)

    root = tk.Tk()
    NotebookApp(root, cli_options=cli_opts, matched_eggs=matched_eggs)
    root.mainloop()


if __name__ == "__main__":
    main()
