import os
import sys
import re
import datetime
import tempfile
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, font

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

APP_VERSION = "vB27.1.4"

DAYS_PL = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]

INTERACTIVE_EXTENSIONS = (".il_doc", ".il_odt")


def split_semicolon_args(raw_text):
    parts = []
    buf = []
    in_quotes = False
    quote_char = ""
    for ch in raw_text:
        if ch in ('"', "'"):
            if not in_quotes:
                in_quotes = True
                quote_char = ch
            elif ch == quote_char:
                in_quotes = False
            buf.append(ch)
        elif ch == ";" and not in_quotes:
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
        else:
            buf.append(ch)
    last = "".join(buf).strip()
    if last:
        parts.append(last)
    return parts


def extract_quoted_or_int(flag_name, raw_val):
    val = raw_val.strip()
    if not val:
        raise ValueError(f"Brak wartości dla argumentu {flag_name}")
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        if len(val) >= 2:
            return val[1:-1]
    if val.isdigit():
        return val
    raise ValueError(
        f"Błąd składni argumentu {flag_name}: wartość '{val}' zawiera znaki inne niż cyfry i MUSI być zapisana w cudzysłowie, np. {flag_name} \"{val}\""
    )


def parse_launch_args():
    raw_env = os.getenv("INFOLIGHT_ARGS", "").strip()
    raw_cli = " ".join(sys.argv[1:]).strip()

    raw_items = []
    if raw_env:
        raw_items.extend(split_semicolon_args(raw_env))
    if raw_cli:
        raw_items.extend(split_semicolon_args(raw_cli))

    opts = {
        "file": None,
        "encoding": None,
        "font_family": None,
        "font_size": None,
        "zoom": None,
        "cursor_char": None,
        "bg_color": None,
        "fg_color": None,
        "auto_timestamp": False,
        "hex": False,
        "readonly": False,
        "nowrap": False,
        "form_mode": False,
        "title": None,
        "parse_error": None,
    }

    try:
        for item in raw_items:
            item = item.strip()
            if not item:
                continue

            m = re.match(r"^(--?[a-zA-Z0-9_-]+)(?:=|\s+)(.+)$", item)
            if m:
                flag = m.group(1).lower()
                val_raw = m.group(2).strip()

                if flag in ("--encoding", "-e"):
                    opts["encoding"] = extract_quoted_or_int(flag, val_raw)
                elif flag in ("--font", "-f"):
                    opts["font_family"] = extract_quoted_or_int(flag, val_raw)
                elif flag in ("--cursor", "-c"):
                    opts["cursor_char"] = extract_quoted_or_int(flag, val_raw)
                elif flag in ("--title", "-t"):
                    opts["title"] = extract_quoted_or_int(flag, val_raw)
                elif flag in ("--bg", "--background"):
                    opts["bg_color"] = extract_quoted_or_int(flag, val_raw)
                elif flag in ("--fg", "--color"):
                    opts["fg_color"] = extract_quoted_or_int(flag, val_raw)
                elif flag in ("--file", "-o"):
                    opts["file"] = extract_quoted_or_int(flag, val_raw)
                elif flag in ("--size", "-s"):
                    opts["font_size"] = int(val_raw.strip('"').strip("'"))
                elif flag in ("--zoom", "-z"):
                    opts["zoom"] = int(val_raw.strip('"').strip("'"))
                else:
                    raise ValueError(f"Nieznany argument z wartością: {flag}")
                continue

            low = item.lower()
            if low in ("--hex", "-x"):
                opts["hex"] = True
            elif low in ("--readonly", "-r"):
                opts["readonly"] = True
            elif low in ("--nowrap", "-nw"):
                opts["nowrap"] = True
            elif low in ("--autotime", "--timestamp", "-at"):
                opts["auto_timestamp"] = True
            elif low in ("--form", "--interactive", "-fm"):
                opts["form_mode"] = True
            elif low in ("--dark", "-d"):
                opts["bg_color"] = "#1E1E1E"
                opts["fg_color"] = "#D4D4D4"
            elif not item.startswith("-") and opts["file"] is None:
                if (item.startswith('"') and item.endswith('"')) or (item.startswith("'") and item.endswith("'")):
                    opts["file"] = item[1:-1]
                else:
                    opts["file"] = item
            else:
                raise ValueError(f"Nieznany lub niepoprawny argument: {item}")

    except Exception as e:
        opts["parse_error"] = str(e)

    return opts


def convert_timezone_moment(dt_str, tz_name):
    dt_clean = dt_str.strip()
    parsed_naive = None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y %H:%M:%S"):
        try:
            parsed_naive = datetime.datetime.strptime(dt_clean, fmt)
            break
        except ValueError:
            continue

    if parsed_naive is None:
        return None, dt_clean, f"Nieznany format daty ({dt_clean})"

    src_tz = None
    tz_clean = tz_name.strip()
    if ZoneInfo is not None:
        try:
            src_tz = ZoneInfo(tz_clean)
        except Exception:
            src_tz = None

    if src_tz is None:
        m = re.match(r"^(?:UTC|GMT)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?$", tz_clean, re.IGNORECASE)
        if m:
            sign = 1 if m.group(1) == "+" else -1
            hrs = int(m.group(2))
            mins = int(m.group(3) or 0)
            src_tz = datetime.timezone(datetime.timedelta(hours=sign * hrs, minutes=sign * mins))
        elif tz_clean.upper() in ("UTC", "GMT", "Z"):
            src_tz = datetime.timezone.utc

    if src_tz is None:
        day_name = DAYS_PL[parsed_naive.weekday()]
        return parsed_naive, parsed_naive.strftime("%H:%M"), f"{parsed_naive.strftime('%Y-%m-%d')} ({day_name}) [nieznana strefa: {tz_clean}]"

    aware_src = parsed_naive.replace(tzinfo=src_tz)
    local_dt = aware_src.astimezone()
    day_name = DAYS_PL[local_dt.weekday()]
    time_part = local_dt.strftime("%H:%M")
    date_part = f"{local_dt.strftime('%Y-%m-%d')} ({day_name})"
    return local_dt, time_part, date_part


def open_windows_clock():
    try:
        if os.name == "nt":
            os.startfile("ms-settings:dateandtime")
        else:
            messagebox.showinfo("Zegar systemowy", f"Aktualny czas lokalny:\n{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    except Exception as e:
        messagebox.showerror("Zegar Windows", f"Nie udało się otworzyć ustawień czasu:\n{e}")


def open_event_in_outlook(local_dt, summary_title="Wydarzenie InfoLight"):
    if local_dt is None:
        messagebox.showwarning("Outlook / Kalendarz", "Nieprawidłowy format daty — nie można utworzyć wydarzenia.")
        return
    try:
        if local_dt.tzinfo is None:
            local_dt = local_dt.astimezone()
        utc_start = local_dt.astimezone(datetime.timezone.utc)
        utc_end = utc_start + datetime.timedelta(hours=1)
        dt_stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dt_start_str = utc_start.strftime("%Y%m%dT%H%M%SZ")
        dt_end_str = utc_end.strftime("%Y%m%dT%H%M%SZ")
        uid = f"infolight-{dt_start_str}-{os.getpid()}@infolight.local"

        ics_content = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "PRODID:-//InfoLight-pl//Notebook//PL\r\n"
            "BEGIN:VEVENT\r\n"
            f"UID:{uid}\r\n"
            f"DTSTAMP:{dt_stamp}\r\n"
            f"DTSTART:{dt_start_str}\r\n"
            f"DTEND:{dt_end_str}\r\n"
            f"SUMMARY:{summary_title}\r\n"
            "DESCRIPTION:Utworzono z dokumentu InfoLight Notebook\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )

        fd, temp_ics = tempfile.mkstemp(prefix="il_event_", suffix=".ics")
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(ics_content)

        if os.name == "nt":
            os.startfile(temp_ics)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", temp_ics])
        else:
            subprocess.Popen(["xdg-open", temp_ics])
    except Exception as e:
        messagebox.showerror("Kalendarz / Outlook", f"Nie udało się otworzyć wydarzenia w kalendarzu:\n{e}")


class NotebookApp:
    # Obsługuje:
    # 1) [checkbox=True] / [checkbox=False] / [checkbox="True"]
    # 2) [text="wartość" flag="..."] (także z odwrotną kolejnością atrybutów)
    # 3) [time="2027-01-15 17:00" tz="America/New_York"] (także z odwrotną kolejnością atrybutów)
    # 4) [akcja] / [akcja="..."] / [action="..."] -> interaktywny przycisk akcji w dokumencie!
    TAG_PATTERN = re.compile(
        r'\[checkbox\s*=\s*"?(True|False)"?\]'
        r'|\[text\s*=\s*"((?:\\.|[^"\\])*)"(?:\s+flag\s*=\s*"([^"]*)")?\]'
        r'|\[flag\s*=\s*"([^"]*)"\s+text\s*=\s*"((?:\\.|[^"\\])*)"\]'
        r'|\[time\s*=\s*"([^"]+)"\s+tz\s*=\s*"([^"]+)"\]'
        r'|\[tz\s*=\s*"([^"]+)"\s+time\s*=\s*"([^"]+)"\]'
        r'|\[(akcja|action)(?:\s*=\s*"((?:\\.|[^"\\])*)")?(?:\s+cmd\s*=\s*"((?:\\.|[^"\\])*)")?\]',
        re.IGNORECASE,
    )

    def __init__(self, root, launch_opts):
        self.root = root
        self.opts = launch_opts
        self.file_path = None
        self.forced_encoding = launch_opts.get("encoding")
        self.encoding = self.forced_encoding if self.forced_encoding else "UTF-8"
        self.line_ending = "Windows (CRLF)"
        self.zoom = launch_opts.get("zoom") if launch_opts.get("zoom") else 100
        self.base_font_size = launch_opts.get("font_size") if launch_opts.get("font_size") else 11
        self.font_family = launch_opts.get("font_family") if launch_opts.get("font_family") else "Consolas"
        self.cursor_char = launch_opts.get("cursor_char")
        self.auto_timestamp = tk.BooleanVar(value=launch_opts.get("auto_timestamp", False))
        self.word_wrap = tk.BooleanVar(value=not launch_opts.get("nowrap", False))
        self.show_status_bar = tk.BooleanVar(value=True)
        self.form_mode = tk.BooleanVar(value=launch_opts.get("form_mode", False))
        self.hex_mode = False
        self.read_only = launch_opts.get("readonly", False)
        self.raw_bytes = None
        self.raw_source_text = ""
        self.form_tokens = []
        self.text_changed = False

        self.root.geometry("920x580")
        self._load_icon()

        actual_size = max(6, int(self.base_font_size * (self.zoom / 100)))
        self.text_font = font.Font(family=self.font_family, size=actual_size)

        self._build_menu()
        self._build_editor()
        self._build_status_bar()
        self._bind_shortcuts()

        if launch_opts.get("parse_error"):
            messagebox.showerror("Notebook — Błąd argumentów uruchamiania", launch_opts["parse_error"])

        if not self.word_wrap.get():
            self.toggle_wrap()

        target_file = launch_opts.get("file")
        if target_file:
            self.load_file(target_file)
        else:
            if self.form_mode.get():
                self.render_form_view()
            self._update_title()

        if launch_opts.get("hex"):
            self.toggle_hex_mode()

        if self.read_only and not self.form_mode.get():
            self.text.config(state=tk.DISABLED)

        self.root.protocol("WM_DELETE_WINDOW", self.exit_app)
        self.update_status()
        self._refresh_custom_cursor()

    def _load_icon(self):
        candidates = []
        try:
            candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico"))
        except Exception:
            pass
        appdata = os.getenv("APPDATA")
        if appdata:
            candidates.append(os.path.join(appdata, "InfoLight", "Notebook", "icon.ico"))
        for ico in candidates:
            if os.path.exists(ico):
                try:
                    self.root.iconbitmap(ico)
                    break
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
        file_menu.add_command(label="Zakończ", command=self.exit_app)
        menubar.add_cascade(label="Plik", menu=file_menu)

        edit_menu = tk.Menu(menubar, tearoff=0)
        edit_menu.add_command(label="Cofnij", accelerator="Ctrl+Z", command=lambda: self.text.event_generate("<<Undo>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Wytnij", accelerator="Ctrl+X", command=lambda: self.text.event_generate("<<Cut>>"))
        edit_menu.add_command(label="Kopiuj", accelerator="Ctrl+C", command=lambda: self.text.event_generate("<<Copy>>"))
        edit_menu.add_command(label="Wklej", accelerator="Ctrl+V", command=lambda: self.text.event_generate("<<Paste>>"))
        edit_menu.add_command(label="Usuń", accelerator="Del", command=lambda: self.text.event_generate("<<Clear>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Znajdź...", accelerator="Ctrl+F", command=self.find_text)
        edit_menu.add_separator()
        edit_menu.add_command(label="Zaznacz wszystko", accelerator="Ctrl+A", command=self.select_all)
        edit_menu.add_command(label="Godzina/Data", accelerator="F5", command=self.insert_datetime)
        edit_menu.add_checkbutton(label="Auto data/czas po Enter (Raport)", variable=self.auto_timestamp, command=self.update_status)
        menubar.add_cascade(label="Edycja", menu=edit_menu)

        insert_menu = tk.Menu(menubar, tearoff=0)
        insert_menu.add_command(label="Wstaw [checkbox=False]", command=lambda: self._insert_snippet("[checkbox=False]"))
        insert_menu.add_command(label='Wstaw [akcja="Zapisz" cmd="save"]', command=lambda: self._insert_snippet('[akcja="Zapisz" cmd="save"]'))
        insert_menu.add_command(label='Wstaw pole tekstowe (dowolne)', command=lambda: self._insert_snippet('[text="" flag="any"]'))
        insert_menu.add_command(label='Wstaw pole tekstowe (tylko cyfry)', command=lambda: self._insert_snippet('[text="" flag="number-only"]'))
        insert_menu.add_command(label='Wstaw pole tekstowe (bez znaków spec.)', command=lambda: self._insert_snippet('[text="" flag="no-special"]'))
        insert_menu.add_command(label="Wstaw znacznik czasu ze strefą (teraz)", command=self._insert_current_tz_tag)
        menubar.add_cascade(label="Wstaw (.il_odt / .il_doc)", menu=insert_menu)

        format_menu = tk.Menu(menubar, tearoff=0)
        format_menu.add_checkbutton(label="Zawijanie wierszy", variable=self.word_wrap, command=self.toggle_wrap)
        format_menu.add_command(label="Czcionka...", command=self.choose_font)
        format_menu.add_command(label="Znak kursora edycji...", command=self.choose_cursor_char)
        format_menu.add_command(label="Wymuś kodowanie...", command=self.prompt_force_encoding)
        menubar.add_cascade(label="Format", menu=format_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_checkbutton(
            label="Tryb interaktywny .il_odt / .il_doc (Formularz)",
            accelerator="Ctrl+R",
            variable=self.form_mode,
            command=self.toggle_form_mode,
        )
        view_menu.add_separator()
        zoom_menu = tk.Menu(view_menu, tearoff=0)
        zoom_menu.add_command(label="Powiększ", accelerator="Ctrl+Plus", command=lambda: self.change_zoom(10))
        zoom_menu.add_command(label="Pomniejsz", accelerator="Ctrl+Minus", command=lambda: self.change_zoom(-10))
        zoom_menu.add_command(label="Przywróć powiększenie domyślne", accelerator="Ctrl+0", command=self.reset_zoom)
        view_menu.add_cascade(label="Powiększenie", menu=zoom_menu)
        view_menu.add_checkbutton(label="Pasek stanu", variable=self.show_status_bar, command=self.toggle_status_bar)
        view_menu.add_separator()
        view_menu.add_command(label="Podgląd szesnastkowy (HEX)", accelerator="Ctrl+E", command=self.toggle_hex_mode)
        menubar.add_cascade(label="Widok", menu=view_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Składnia znaczników .il_odt / .il_doc", command=self.show_ildoc_help)
        help_menu.add_command(label="Argumenty uruchamiania (CLI)", command=self.show_cli_help)
        help_menu.add_command(label="Notebook — informacje", command=self.show_about)
        menubar.add_cascade(label="Pomoc", menu=help_menu)

        self.root.config(menu=menubar)

    def _build_editor(self):
        self.editor_frame = tk.Frame(self.root)
        self.editor_frame.pack(fill=tk.BOTH, expand=True)

        self.v_scroll = ttk.Scrollbar(self.editor_frame, orient=tk.VERTICAL)
        self.h_scroll = ttk.Scrollbar(self.editor_frame, orient=tk.HORIZONTAL)

        bg = self.opts.get("bg_color") or "#FFFFFF"
        fg = self.opts.get("fg_color") or "#000000"
        insert_width = 0 if self.cursor_char else 2

        self.text = tk.Text(
            self.editor_frame,
            wrap=tk.WORD,
            undo=True,
            font=self.text_font,
            bg=bg,
            fg=fg,
            insertbackground=fg,
            insertwidth=insert_width,
            borderwidth=0,
            padx=8,
            pady=6,
            yscrollcommand=self.v_scroll.set,
            xscrollcommand=self.h_scroll.set,
        )
        self.v_scroll.config(command=self.text.yview)
        self.h_scroll.config(command=self.text.xview)

        self.v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.custom_cursor_lbl = tk.Label(
            self.text,
            text=self.cursor_char or "",
            font=self.text_font,
            bg=bg,
            fg="#0078D7" if bg.upper() == "#FFFFFF" else "#4FC1FF",
            bd=0,
            padx=0,
            pady=0,
        )

        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<Return>", self._on_enter_pressed)
        self.text.bind("<KeyRelease>", self._on_cursor_or_key)
        self.text.bind("<ButtonRelease-1>", self._on_cursor_or_key)
        self.text.bind("<FocusOut>", lambda e: self.custom_cursor_lbl.place_forget())
        self.text.bind("<FocusIn>", lambda e: self._refresh_custom_cursor())

    def _build_status_bar(self):
        self.status_frame = tk.Frame(self.root, relief=tk.SUNKEN, bd=1, bg="#f0f0f0")
        self.status_frame.pack(side=tk.BOTTOM, fill=tk.X)

        self.lbl_encoding = tk.Label(self.status_frame, text="UTF-8", width=22, anchor="w", bg="#f0f0f0", padx=6)
        self.lbl_encoding.pack(side=tk.RIGHT)

        self.lbl_eol = tk.Label(self.status_frame, text="Windows (CRLF)", width=15, anchor="w", bg="#f0f0f0", padx=6)
        self.lbl_eol.pack(side=tk.RIGHT)

        self.lbl_zoom = tk.Label(self.status_frame, text="100%", width=7, anchor="w", bg="#f0f0f0", padx=6)
        self.lbl_zoom.pack(side=tk.RIGHT)

        self.lbl_font = tk.Label(self.status_frame, text=f"{self.font_family} {self.base_font_size}", width=18, anchor="w", bg="#f0f0f0", padx=6)
        self.lbl_font.pack(side=tk.RIGHT)

        self.lbl_mode = tk.Label(self.status_frame, text="", width=16, anchor="w", bg="#f0f0f0", padx=6)
        self.lbl_mode.pack(side=tk.RIGHT)

        self.lbl_pos = tk.Label(self.status_frame, text="Ln 1, Kol 1", width=15, anchor="w", bg="#f0f0f0", padx=6)
        self.lbl_pos.pack(side=tk.RIGHT)

    def _bind_shortcuts(self):
        self.root.bind("<Control-n>", lambda e: self.new_file())
        self.root.bind("<Control-o>", lambda e: self.open_file())
        self.root.bind("<Control-s>", lambda e: self.save_file())
        self.root.bind("<Control-S>", lambda e: self.save_file_as())
        self.root.bind("<Control-f>", lambda e: self.find_text())
        self.root.bind("<Control-a>", lambda e: self.select_all())
        self.root.bind("<F5>", lambda e: self.insert_datetime())
        self.root.bind("<Control-plus>", lambda e: self.change_zoom(10))
        self.root.bind("<Control-equal>", lambda e: self.change_zoom(10))
        self.root.bind("<Control-minus>", lambda e: self.change_zoom(-10))
        self.root.bind("<Control-0>", lambda e: self.reset_zoom())
        self.root.bind("<Control-e>", lambda e: self.toggle_hex_mode())
        self.root.bind("<Control-r>", lambda e: self._shortcut_toggle_form())

    def _shortcut_toggle_form(self):
        self.form_mode.set(not self.form_mode.get())
        self.toggle_form_mode()

    def _insert_snippet(self, snippet):
        if self.hex_mode or self.read_only:
            return
        if self.form_mode.get():
            self.form_mode.set(False)
            self.toggle_form_mode()
        self.text.insert(tk.INSERT, snippet)
        self._refresh_custom_cursor()

    def _insert_current_tz_tag(self):
        now_local = datetime.datetime.now().astimezone()
        tz_label = str(now_local.tzinfo) if now_local.tzinfo else "Europe/Warsaw"
        if tz_label.startswith("UTC") or len(tz_label) > 25:
            tz_label = "Europe/Warsaw"
        snippet = f'[time="{now_local.strftime("%Y-%m-%d %H:%M")}" tz="{tz_label}"]'
        self._insert_snippet(snippet)

    def _validate_entry_input(self, proposed_text, flag):
        flag = (flag or "any").strip().lower()
        if '"' in proposed_text:
            return False
        if flag == "number-only":
            return proposed_text.isdigit() or proposed_text == ""
        if flag == "no-special":
            return all(ch.isalnum() or ch == " " for ch in proposed_text)
        if flag == "letters-only":
            return all(ch.isalpha() or ch == " " for ch in proposed_text)
        return True

    def _execute_action_tag(self, label_text, cmd_str):
        cmd_clean = (cmd_str or label_text or "").strip()
        low = cmd_clean.lower()

        if low in ("", "save", "zapisz"):
            if self.save_file():
                messagebox.showinfo("Akcja", "Zapisano zmiany w dokumencie.")
        elif low in ("reset", "wyczysc", "wyczyść", "clear"):
            for tok in self.form_tokens:
                if tok["kind"] == "checkbox":
                    tok["var"].set(False)
                elif tok["kind"] == "text":
                    tok["var"].set("")
            self._on_form_widget_changed()
        elif low in ("check_all", "zaznacz_wszystkie"):
            for tok in self.form_tokens:
                if tok["kind"] == "checkbox":
                    tok["var"].set(True)
            self._on_form_widget_changed()
        elif low in ("clock", "zegar", "time"):
            open_windows_clock()
        elif low in ("source", "kod", "edit"):
            self.form_mode.set(False)
            self.toggle_form_mode()
        elif low.startswith("msg:"):
            messagebox.showinfo(label_text or "Akcja", cmd_clean[4:].strip())
        elif low.startswith("open:"):
            target = cmd_clean[5:].strip().strip('"')
            if target:
                try:
                    if os.name == "nt":
                        os.startfile(os.path.expandvars(target))
                    else:
                        subprocess.Popen(["xdg-open", os.path.expandvars(target)])
                except Exception as e:
                    messagebox.showerror("Akcja — Błąd", f"Nie można otworzyć '{target}':\n{e}")
        else:
            messagebox.showinfo(f"Akcja: {label_text or 'Wykonano'}", f"Wykonano akcję: {cmd_clean}")

    def _reconstruct_source_from_form(self):
        out = []
        for tok in self.form_tokens:
            kind = tok["kind"]
            if kind == "literal":
                out.append(tok["text"])
            elif kind == "checkbox":
                val = "True" if tok["var"].get() else "False"
                out.append(f"[checkbox={val}]")
            elif kind == "text":
                val = tok["var"].get().replace('"', "'")
                flag = tok["flag"]
                if flag:
                    out.append(f'[text="{val}" flag="{flag}"]')
                else:
                    out.append(f'[text="{val}"]')
            elif kind in ("time", "action"):
                out.append(tok["raw"])
        return "".join(out)

    def _on_form_widget_changed(self):
        self.raw_source_text = self._reconstruct_source_from_form()
        self.text_changed = True
        self._update_title()

    def toggle_form_mode(self):
        if self.hex_mode:
            self.form_mode.set(False)
            messagebox.showinfo("Notebook", "Wyłącz najpierw podgląd HEX (Ctrl+E).")
            return

        if self.form_mode.get():
            self.raw_source_text = self.text.get("1.0", "end-1c")
            self.render_form_view()
        else:
            rebuilt = self._reconstruct_source_from_form()
            self.form_tokens = []
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", rebuilt)
            self.text.edit_modified(False)
            if self.read_only:
                self.text.config(state=tk.DISABLED)
        self._update_title()
        self.update_status()
        self._refresh_custom_cursor()

    def render_form_view(self):
        self.form_tokens = []
        src = self.raw_source_text
        self.text.config(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)

        bg = self.opts.get("bg_color") or "#FFFFFF"
        fg = self.opts.get("fg_color") or "#000000"
        last_idx = 0

        for m in self.TAG_PATTERN.finditer(src):
            start, end = m.span()
            if start > last_idx:
                lit = src[last_idx:start]
                self.text.insert(tk.END, lit)
                self.form_tokens.append({"kind": "literal", "text": lit})

            if m.group(1) is not None:
                # [checkbox=True/False]
                checked = m.group(1).lower() == "true"
                var = tk.BooleanVar(value=checked)
                cb = tk.Checkbutton(
                    self.text,
                    variable=var,
                    bg=bg,
                    activebackground=bg,
                    selectcolor="#FFFFFF" if bg.upper() == "#FFFFFF" else "#2D2D2D",
                    cursor="hand2",
                    bd=0,
                    padx=2,
                    pady=0,
                    command=self._on_form_widget_changed,
                )
                self.text.window_create(tk.END, window=cb, align=tk.CENTER)
                self.form_tokens.append({"kind": "checkbox", "var": var})

            elif m.group(2) is not None or m.group(5) is not None:
                # [text="..." flag="..."] lub [flag="..." text="..."]
                initial_val = m.group(2) if m.group(2) is not None else m.group(5)
                raw_flag = m.group(3) if m.group(2) is not None else m.group(4)
                flag = (raw_flag or "any").strip()
                var = tk.StringVar(value=initial_val)
                var.trace_add("write", lambda *_: self._on_form_widget_changed())

                vcmd = (self.root.register(lambda P, fl=flag: self._validate_entry_input(P, fl)), "%P")
                width_chars = max(14, len(initial_val) + 4)
                ent = tk.Entry(
                    self.text,
                    textvariable=var,
                    font=self.text_font,
                    width=width_chars,
                    validate="key",
                    validatecommand=vcmd,
                    relief=tk.SOLID,
                    bd=1,
                    bg="#F8FAFC" if bg.upper() == "#FFFFFF" else "#2A2D2E",
                    fg=fg,
                    insertbackground=fg,
                )
                self.text.window_create(tk.END, window=ent, align=tk.CENTER)
                self.form_tokens.append({"kind": "text", "var": var, "flag": flag})

            elif m.group(6) is not None or m.group(9) is not None:
                # [time="..." tz="..."] lub [tz="..." time="..."]
                dt_str = m.group(6) if m.group(6) is not None else m.group(9)
                tz_str = m.group(7) if m.group(6) is not None else m.group(8)
                local_dt, time_part, date_part = convert_timezone_moment(dt_str, tz_str)

                holder = tk.Frame(self.text, bg=bg)
                lbl_time = tk.Label(
                    holder,
                    text=f"🕒 {time_part}",
                    font=self.text_font,
                    fg="#0066CC" if bg.upper() == "#FFFFFF" else "#4FC1FF",
                    bg=bg,
                    cursor="hand2",
                )
                lbl_time.pack(side=tk.LEFT)
                lbl_time.bind("<Button-1>", lambda e: open_windows_clock())

                lbl_sep = tk.Label(holder, text=" | ", font=self.text_font, fg="#888888", bg=bg)
                lbl_sep.pack(side=tk.LEFT)

                lbl_date = tk.Label(
                    holder,
                    text=f"📅 {date_part}",
                    font=self.text_font,
                    fg="#15803D" if bg.upper() == "#FFFFFF" else "#4EC9B0",
                    bg=bg,
                    cursor="hand2",
                )
                lbl_date.pack(side=tk.LEFT)
                doc_title = os.path.basename(self.file_path) if self.file_path else "Spotkanie InfoLight"
                lbl_date.bind("<Button-1>", lambda e, dt=local_dt, t=doc_title: open_event_in_outlook(dt, t))

                self.text.window_create(tk.END, window=holder, align=tk.CENTER)
                self.form_tokens.append({"kind": "time", "raw": m.group(0)})

            elif m.group(10) is not None:
                # [akcja] / [akcja="Etykieta"] / [akcja="Etykieta" cmd="komenda"]
                btn_label = (m.group(11) or "Akcja").strip()
                btn_cmd = (m.group(12) or btn_label).strip()
                btn = tk.Button(
                    self.text,
                    text=btn_label,
                    font=self.text_font,
                    cursor="hand2",
                    relief=tk.RAISED,
                    bd=1,
                    padx=8,
                    pady=0,
                    bg="#E2E8F0" if bg.upper() == "#FFFFFF" else "#3C3C3C",
                    fg=fg,
                    command=lambda l=btn_label, c=btn_cmd: self._execute_action_tag(l, c),
                )
                self.text.window_create(tk.END, window=btn, align=tk.CENTER)
                self.form_tokens.append({"kind": "action", "raw": m.group(0)})

            last_idx = end

        if last_idx < len(src):
            lit = src[last_idx:]
            self.text.insert(tk.END, lit)
            self.form_tokens.append({"kind": "literal", "text": lit})

        self.text.edit_modified(False)
        self.text.config(state=tk.DISABLED)

    def _on_enter_pressed(self, event=None):
        if self.form_mode.get():
            return "break"
        if self.auto_timestamp.get() and not self.hex_mode and not self.read_only:
            now_str = datetime.datetime.now().strftime("[%Y-%m-%d %H:%M:%S] ")
            self.text.insert(tk.INSERT, "\n" + now_str)
            self.text.see(tk.INSERT)
            self.update_status()
            self._refresh_custom_cursor()
            return "break"
        return None

    def _on_cursor_or_key(self, event=None):
        self.update_status()
        self._refresh_custom_cursor()

    def _refresh_custom_cursor(self):
        if not self.cursor_char or self.form_mode.get():
            self.custom_cursor_lbl.place_forget()
            self.text.config(insertwidth=2)
            return

        self.text.config(insertwidth=0)
        self.custom_cursor_lbl.config(text=self.cursor_char, font=self.text_font)
        bbox = self.text.bbox(tk.INSERT)
        if bbox:
            x, y, _, _ = bbox
            self.custom_cursor_lbl.place(x=x, y=y)
        else:
            self.custom_cursor_lbl.place_forget()

    def _on_modified(self, event=None):
        if self.text.edit_modified():
            if not self.hex_mode and not self.read_only and not self.form_mode.get():
                self.text_changed = True
                self._update_title()
            self.text.edit_modified(False)
            self.update_status()
            self._refresh_custom_cursor()

    def _update_title(self):
        if self.opts.get("title"):
            base = self.opts["title"]
        else:
            base = os.path.basename(self.file_path) if self.file_path else "Bez tytułu"
        prefix = "*" if self.text_changed else ""
        flags = []
        if self.form_mode.get():
            ext_lbl = os.path.splitext(self.file_path)[1] if self.file_path else ".il_odt"
            flags.append(f"FORMULARZ {ext_lbl}")
        if self.hex_mode:
            flags.append("HEX")
        if self.read_only:
            flags.append("Tylko do odczytu")
        if self.forced_encoding:
            flags.append(f"ENC:{self.forced_encoding}")
        if self.auto_timestamp.get():
            flags.append("RAPORT-TIME")
        suffix = f" [{' | '.join(flags)}]" if flags else ""
        self.root.title(f"{prefix}{base}{suffix} - Notebook {APP_VERSION}")

    def update_status(self):
        pos = self.text.index(tk.INSERT).split(".")
        self.lbl_pos.config(text=f"Ln {pos[0]}, Kol {int(pos[1]) + 1}")
        if self.form_mode.get():
            self.lbl_mode.config(text="TRYB .IL_ODT")
        elif self.auto_timestamp.get():
            self.lbl_mode.config(text="AUTO-CZAS")
        else:
            self.lbl_mode.config(text="")
        self.lbl_font.config(text=f"{self.font_family} {self.base_font_size}")
        self.lbl_zoom.config(text=f"{self.zoom}%")
        self.lbl_eol.config(text=self.line_ending)
        enc_txt = f"{self.encoding} [WYMUSZONE]" if self.forced_encoding else self.encoding
        self.lbl_encoding.config(text=enc_txt)

    def confirm_discard(self):
        if not self.text_changed:
            return True
        name = os.path.basename(self.file_path) if self.file_path else "Bez tytułu"
        ans = messagebox.askyesnocancel("Notebook", f"Czy chcesz zapisać zmiany w pliku {name}?")
        if ans is None:
            return False
        if ans:
            return self.save_file()
        return True

    def new_file(self):
        if not self.confirm_discard():
            return
        self.hex_mode = False
        self.form_mode.set(False)
        self.form_tokens = []
        self.raw_bytes = None
        self.raw_source_text = ""
        self.text.config(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self.file_path = None
        self.encoding = self.forced_encoding if self.forced_encoding else "UTF-8"
        self.text_changed = False
        self.text.edit_modified(False)
        if self.read_only:
            self.text.config(state=tk.DISABLED)
        self._update_title()
        self.update_status()
        self._refresh_custom_cursor()

    def open_file(self):
        if not self.confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="Otwórz",
            filetypes=[
                ("Wszystkie pliki (*.*)", "*.*"),
                ("Dokumenty interaktywne InfoLight (*.il_odt;*.il_doc)", "*.il_odt *.il_doc"),
                ("Notatki InfoLight (*.il_note)", "*.il_note"),
                ("Dokumenty tekstowe (*.txt)", "*.txt"),
            ],
        )
        if path:
            self.load_file(path)

    def choose_cursor_char(self):
        val = simpledialog.askstring(
            "Znak kursora edycji",
            "Wpisz dowolny znak/ciąg znaków jako kursor (np. █, >, _, <=):\n(Puste = przywróć standardowy kursor Windows)",
            initialvalue=self.cursor_char or "",
            parent=self.root,
        )
        if val is None:
            return
        self.cursor_char = val if val != "" else None
        self._refresh_custom_cursor()

    def prompt_force_encoding(self):
        enc = simpledialog.askstring(
            "Wymuś kodowanie",
            "Podaj nazwę kodowania (np. utf-8, cp1250, ascii):\n(Puste = przywróć autodetekcję)",
            initialvalue=self.forced_encoding or "",
            parent=self.root,
        )
        if enc is None:
            return
        enc = enc.strip()
        self.forced_encoding = enc if enc else None
        if self.file_path and os.path.exists(self.file_path):
            self.load_file(self.file_path)
        else:
            self.encoding = self.forced_encoding if self.forced_encoding else "UTF-8"
            self._update_title()
            self.update_status()

    def load_file(self, path):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception as e:
            messagebox.showerror("Notebook — Błąd odczytu", f"Nie można otworzyć pliku:\n{e}")
            return

        self.raw_bytes = data
        self.hex_mode = False
        self.text.config(state=tk.NORMAL)
        self.line_ending = "Windows (CRLF)" if b"\r\n" in data else "Unix (LF)"

        decoded = None
        if self.forced_encoding:
            try:
                decoded = data.decode(self.forced_encoding)
                self.encoding = self.forced_encoding
            except LookupError as e:
                messagebox.showerror(
                    "Notebook — Błąd kodowania (LookupError)",
                    f"Wymuszone kodowanie '{self.forced_encoding}' NIE ISTNIEJE w Pythonie!\n\nSzczegóły:\n{e}",
                )
                raise
            except UnicodeDecodeError as e:
                messagebox.showerror(
                    "Notebook — Błąd dekodowania (UnicodeDecodeError)",
                    f"Plik nie może zostać zdekodowany przy użyciu wymuszonego kodowania '{self.forced_encoding}':\n\n{e}",
                )
                raise
        else:
            for enc, label in [("utf-8-sig", "UTF-8 BOM"), ("utf-8", "UTF-8"), ("utf-16", "UTF-16"), ("cp1250", "Windows-1250")]:
                try:
                    if b"\x00" in data and enc != "utf-16":
                        continue
                    decoded = data.decode(enc)
                    self.encoding = label
                    break
                except UnicodeDecodeError:
                    continue

            if decoded is None:
                self.encoding = "Binarny (ANSI)"
                decoded = data.replace(b"\x00", b" ").decode("latin-1", errors="replace")

        self.raw_source_text = decoded
        self.file_path = path
        self.text_changed = False

        # Automatyczne przełączenie w tryb interaktywny dla plików .il_odt i .il_doc (lub z flagą --form)
        if path.lower().endswith(INTERACTIVE_EXTENSIONS) or self.opts.get("form_mode"):
            self.form_mode.set(True)
            self.render_form_view()
        else:
            self.form_mode.set(False)
            self.form_tokens = []
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", decoded)
            self.text.edit_modified(False)
            if self.read_only:
                self.text.config(state=tk.DISABLED)

        self._update_title()
        self.update_status()
        self._refresh_custom_cursor()

    def save_file(self):
        if self.read_only and not self.form_mode.get():
            messagebox.showwarning("Notebook", "Plik otwarty w trybie tylko do odczytu (--readonly).")
            return False
        if self.hex_mode:
            messagebox.showinfo("Notebook", "Wyłącz podgląd HEX (Ctrl+E), aby zapisać plik.")
            return False
        if not self.file_path:
            return self.save_file_as()
        try:
            if self.form_mode.get():
                content = self._reconstruct_source_from_form()
                self.raw_source_text = content
            else:
                content = self.text.get("1.0", "end-1c")
                self.raw_source_text = content

            if self.forced_encoding:
                enc = self.forced_encoding
            else:
                enc = "cp1250" if "1250" in self.encoding else "utf-8"
            raw = content.encode(enc)
            with open(self.file_path, "wb") as f:
                f.write(raw)
            self.raw_bytes = raw
            self.text_changed = False
            self.text.edit_modified(False)
            self._update_title()
            return True
        except Exception as e:
            messagebox.showerror("Notebook — Błąd zapisu", f"Błąd zapisu pliku (kodowanie: {self.encoding}):\n{e}")
            return False

    def save_file_as(self):
        default_ext = ".il_odt" if self.form_mode.get() else ".txt"
        path = filedialog.asksaveasfilename(
            title="Zapisz jako",
            defaultextension=default_ext,
            filetypes=[
                ("Dokumenty interaktywne InfoLight (*.il_odt)", "*.il_odt"),
                ("Dokumenty interaktywne (*.il_doc)", "*.il_doc"),
                ("Dokumenty tekstowe (*.txt)", "*.txt"),
                ("Notatki InfoLight (*.il_note)", "*.il_note"),
                ("Wszystkie pliki (*.*)", "*.*"),
            ],
        )
        if not path:
            return False
        self.file_path = path
        return self.save_file()

    def toggle_hex_mode(self):
        if not self.hex_mode:
            if self.form_mode.get():
                self.raw_source_text = self._reconstruct_source_from_form()
                self.form_mode.set(False)
                self.form_tokens = []
                data = self.raw_source_text.encode("utf-8")
            else:
                data = self.raw_bytes if self.raw_bytes is not None else self.text.get("1.0", "end-1c").encode("utf-8")
            lines = []
            for offset in range(0, min(len(data), 65536), 16):
                chunk = data[offset : offset + 16]
                hex_part = " ".join(f"{b:02X}" for b in chunk)
                ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
                lines.append(f"{offset:08X}  {hex_part:<47}  {ascii_part}")
            if len(data) > 65536:
                lines.append(f"\n... (wyświetlono pierwsze 64 KB z {len(data)} bajtów)")
            self.hex_mode = True
            self.text.config(state=tk.NORMAL)
            self.text.delete("1.0", tk.END)
            self.text.insert("1.0", "\n".join(lines))
            self.text.config(state=tk.DISABLED)
        else:
            self.hex_mode = False
            self.text.config(state=tk.NORMAL)
            if self.file_path and os.path.exists(self.file_path):
                self.load_file(self.file_path)
            else:
                decoded = (self.raw_bytes or b"").decode("utf-8", errors="replace")
                self.text.delete("1.0", tk.END)
                self.text.insert("1.0", decoded)
            if self.read_only and not self.form_mode.get():
                self.text.config(state=tk.DISABLED)
        self._update_title()
        self._refresh_custom_cursor()

    def find_text(self):
        if self.form_mode.get():
            messagebox.showinfo("Notebook", "Przełącz na widok kodu (Ctrl+R), aby użyć wyszukiwania.")
            return
        query = simpledialog.askstring("Znajdź", "Znajdź tekst:", parent=self.root)
        if not query:
            return
        self.text.tag_remove("search_hit", "1.0", tk.END)
        start = self.text.index(tk.INSERT)
        idx = self.text.search(query, start, stopindex=tk.END, nocase=True)
        if not idx:
            idx = self.text.search(query, "1.0", stopindex=tk.END, nocase=True)
        if idx:
            end = f"{idx}+{len(query)}c"
            self.text.tag_add("search_hit", idx, end)
            self.text.tag_config("search_hit", background="#0078D7", foreground="white")
            self.text.mark_set(tk.INSERT, end)
            self.text.see(idx)
            self._refresh_custom_cursor()
        else:
            messagebox.showinfo("Notebook", f'Nie można odnaleźć "{query}".')

    def select_all(self):
        self.text.tag_add(tk.SEL, "1.0", tk.END)
        self.text.mark_set(tk.INSERT, "1.0")
        self._refresh_custom_cursor()
        return "break"

    def insert_datetime(self):
        if not self.hex_mode and not self.read_only and not self.form_mode.get():
            now = datetime.datetime.now().strftime("%H:%M %d.%m.%Y")
            self.text.insert(tk.INSERT, now)
            self._refresh_custom_cursor()

    def toggle_wrap(self):
        if self.word_wrap.get():
            self.text.config(wrap=tk.WORD)
            self.h_scroll.pack_forget()
        else:
            self.text.config(wrap=tk.NONE)
            self.h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self._refresh_custom_cursor()

    def toggle_status_bar(self):
        if self.show_status_bar.get():
            self.status_frame.pack(side=tk.BOTTOM, fill=tk.X)
        else:
            self.status_frame.pack_forget()

    def choose_font(self):
        fam = simpledialog.askstring("Czcionka", "Nazwa czcionki (np. Consolas, Arial, Courier New):", initialvalue=self.font_family, parent=self.root)
        if fam and fam.strip():
            self.font_family = fam.strip()
        size = simpledialog.askinteger("Czcionka", "Rozmiar czcionki (6-72):", initialvalue=self.base_font_size, minvalue=6, maxvalue=72, parent=self.root)
        if size:
            self.base_font_size = size
            self.zoom = 100
        self.text_font.configure(family=self.font_family, size=self.base_font_size)
        self.update_status()
        self._refresh_custom_cursor()

    def change_zoom(self, delta):
        self.zoom = max(50, min(300, self.zoom + delta))
        new_size = max(6, int(self.base_font_size * (self.zoom / 100)))
        self.text_font.configure(size=new_size)
        self.update_status()
        self._refresh_custom_cursor()

    def reset_zoom(self):
        self.zoom = 100
        self.text_font.configure(size=self.base_font_size)
        self.update_status()
        self._refresh_custom_cursor()

    def show_ildoc_help(self):
        msg = (
            f"Format interaktywny .il_odt / .il_doc (Notebook {APP_VERSION}):\n\n"
            "Plik .il_odt jest zwykłym plikiem tekstowym ze znacznikami,\n"
            "które w trybie formularza (Ctrl+R) zamieniają się w żywe kontrolki\n"
            "(działają nawet w trybie --readonly!):\n\n"
            "1. Checkbox:\n"
            "   [checkbox=True]  lub  [checkbox=False]\n\n"
            "2. Przycisk akcji:\n"
            '   [akcja]  lub  [akcja="Zapisz" cmd="save"]\n'
            '   Dostępne cmd: "save", "reset", "check_all", "clock", "source",\n'
            '   "msg:Treść komunikatu", "open:C:\\ścieżka"\n\n'
            "3. Pole tekstowe z filtrami znaków:\n"
            '   [text="tekst" flag="number-only"]   -> tylko cyfry (0-9)\n'
            '   [text="tekst" flag="no-special"]    -> bez znaków specjalnych\n'
            '   [text="tekst" flag="letters-only"]  -> tylko litery\n'
            '   [text="tekst" flag="any"]           -> dowolne znaki\n\n'
            "4. Czas ze strefą czasową (przelicza na lokalny czas czytelnika):\n"
            '   [time="2027-01-15 17:00" tz="America/New_York"]'
        )
        messagebox.showinfo("Składnia .il_odt", msg)

    def show_cli_help(self):
        msg = (
            f"InfoLight Notebook {APP_VERSION} — Składnia argumentów:\n\n"
            "• Oddzielaj kolejne argumenty średnikiem (;)\n"
            "• Wartości zawierające litery/znaki MUSZĄ być w cudzysłowie \"...\"\n\n"
            "Dostępne flagi:\n"
            '• --encoding "<kodowanie>"   Wymusza kodowanie (błąd przy braku)\n'
            '• --font "<czcionka>"        Wymusza krój czcionki\n'
            '• --size <liczba>            Rozmiar czcionki\n'
            '• --cursor "<znaki>"         Własny znak kursora edycji (np. ">", "█")\n'
            '• --autotime                 Auto data/czas w nowej linii po Enter\n'
            '• --form                     Otwiera dokument w trybie formularza\n'
            '• --dark / --bg "#..." / --fg "#..."   Kolory edytora\n'
            '• --hex / --readonly / --nowrap / --title "<tytuł>"'
        )
        messagebox.showinfo("Argumenty uruchamiania", msg)

    def show_about(self):
        messagebox.showinfo(
            "Notebook — informacje",
            f"InfoLight Notebook {APP_VERSION}\nEdytor tekstu oraz interaktywnych dokumentów .il_odt / .il_doc\nCopyright (c) 2026-2027 InfoLight-pl",
        )

    def exit_app(self):
        if self.confirm_discard():
            self.root.destroy()


if __name__ == "__main__":
    opts = parse_launch_args()
    root = tk.Tk()
    app = NotebookApp(root, opts)
    root.mainloop()
