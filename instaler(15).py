import ctypes
import json
import os
import re
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.error
import urllib.request

try:
    import winreg
except ImportError:
    winreg = None

try:
    import win32com.client
    HAS_WIN32COM = True
except ImportError:
    HAS_WIN32COM = False


APP_ID = "InfoLight.Launcher.App.1"
DEFAULT_GH_USER = "InfoLight-pl"
DEFAULT_GH_REPO = "InfoLight"
DEFAULT_GH_BRANCH = "main"

APP_DATA_ROOT = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "InfoLight")
SETTINGS_PATH = os.path.join(APP_DATA_ROOT, "installer_settings.json")


def set_windows_app_id(app_id: str):
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def get_base_dir() -> str:
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def create_sharp_multi_ico(ico_path: str, bg_rgb=(16, 185, 129), accent_rgb=(255, 255, 255)) -> str | None:
    """Tworzy wielorozdzielczy plik .ico (16, 32, 48, 64 px) dla Launchera (ostry na pasku zadań Windows 11)."""
    if os.path.exists(ico_path) and os.path.getsize(ico_path) > 100:
        return ico_path

    try:
        os.makedirs(os.path.dirname(os.path.abspath(ico_path)), exist_ok=True)
        sizes = [16, 32, 48, 64]
        images_data = []
        r, g, b = bg_rgb
        ar, ag, ab = accent_rgb

        for size in sizes:
            pixels = bytearray()
            corner_r = max(2, size // 6)
            for y in range(size - 1, -1, -1):
                for x in range(size):
                    dx = 0
                    dy = 0
                    if x < corner_r:
                        dx = corner_r - x
                    elif x >= size - corner_r:
                        dx = x - (size - corner_r - 1)
                    if y < corner_r:
                        dy = corner_r - y
                    elif y >= size - corner_r:
                        dy = y - (size - corner_r - 1)

                    if dx * dx + dy * dy > corner_r * corner_r:
                        pixels.extend((0, 0, 0, 0))
                        continue

                    # Symbol trójkąta Play (Launcher) wewnątrz ikony
                    left_x = int(size * 0.34)
                    right_x = int(size * 0.74)
                    cy = size // 2
                    in_play = False
                    if left_x <= x <= right_x:
                        progress = (x - left_x) / max(1, (right_x - left_x))
                        half_h = (1.0 - progress) * (size * 0.28)
                        if abs(y - cy) <= half_h:
                            in_play = True

                    if in_play:
                        pixels.extend((ab, ag, ar, 255))
                    else:
                        pixels.extend((b, g, r, 255))

            row_bytes = ((size + 31) // 32) * 4
            and_mask = b"\x00" * (row_bytes * size)
            bmp_header = struct.pack(
                "<IIIHHIIIIII",
                40,
                size,
                size * 2,
                1,
                32,
                0,
                len(pixels) + len(and_mask),
                0, 0, 0, 0,
            )
            images_data.append((size, bmp_header + bytes(pixels) + and_mask))

        ico_header = struct.pack("<HHH", 0, 1, len(images_data))
        offset = 6 + 16 * len(images_data)
        dir_entries = bytearray()
        blob = bytearray()

        for size, img_bytes in images_data:
            w_byte = 0 if size >= 256 else size
            dir_entries.extend(
                struct.pack("<BBBBHHII", w_byte, w_byte, 0, 0, 1, 32, len(img_bytes), offset)
            )
            blob.extend(img_bytes)
            offset += len(img_bytes)

        with open(ico_path, "wb") as f:
            f.write(ico_header + bytes(dir_entries) + bytes(blob))
        return ico_path
    except Exception:
        return None


def parse_version_key(filename: str):
    lower = filename.lower()
    is_exe = 1 if lower.endswith(".exe") else 0
    m = re.search(r"v(b?)(\d+(?:\.\d+)*)", lower)
    if m:
        is_beta = 0 if m.group(1) == "b" else 1
        nums = tuple(int(p) for p in m.group(2).split("."))
        return (1, nums, is_beta, is_exe, lower)
    return (0, (0,), 0, is_exe, lower)


def extract_version_label(filename: str) -> str:
    lower = filename.lower()
    kind = "(exe)" if lower.endswith(".exe") else "(python)"
    m = re.search(r"(v[bB]?\d+(?:\.\d+)*)", filename)
    if m:
        return f"{m.group(1)} {kind}"
    stem = os.path.splitext(filename)[0]
    return f"{stem} {kind}"


def _open_url(url: str, timeout: int = 12) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "InfoLight-Launcher/1.0",
            "Accept": "application/vnd.github.v3+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(e):
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                return resp.read()
        raise


def fetch_json(url: str):
    raw = _open_url(url, timeout=12).decode("utf-8", errors="replace")
    return json.loads(raw)


class InfoLightLauncherApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("InfoLight Launcher")
        self.root.geometry("620x520")
        self.root.minsize(560, 460)

        ico_path = os.path.join(get_base_dir(), "launcher_icon.ico")
        if not os.path.exists(ico_path):
            ico_path = os.path.join(APP_DATA_ROOT, "launcher_icon.ico")
        valid_ico = create_sharp_multi_ico(ico_path)
        if valid_ico and os.name == "nt":
            try:
                self.root.iconbitmap(default=valid_ico)
            except Exception:
                pass

        self.settings = self._load_settings()
        self.catalog = {}
        self.selected_prog = None

        self.version_var = tk.StringVar()
        self.args_var = tk.StringVar()
        self.shortcut_var = tk.BooleanVar(value=True)
        self.autostart_var = tk.BooleanVar(value=False)
        self.autolaunch_var = tk.BooleanVar(value=True)
        self.launcher_autostart_var = tk.BooleanVar(value=self._is_launcher_autostart_enabled())

        self.gh_user = self.settings.get("gh_user", DEFAULT_GH_USER)
        self.gh_repo = self.settings.get("gh_repo", DEFAULT_GH_REPO)
        self.gh_branch = self.settings.get("gh_branch", DEFAULT_GH_BRANCH)

        self._build_ui()
        self._load_local_programs()
        self.refresh_github_catalog()

    # -------------------- USTAWIENIA --------------------

    def _load_settings(self) -> dict:
        os.makedirs(APP_DATA_ROOT, exist_ok=True)
        if os.path.exists(SETTINGS_PATH):
            try:
                with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "gh_user": DEFAULT_GH_USER,
            "gh_repo": DEFAULT_GH_REPO,
            "gh_branch": DEFAULT_GH_BRANCH,
            "programs": {},
        }

    def _save_settings(self):
        os.makedirs(APP_DATA_ROOT, exist_ok=True)
        try:
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _get_prog_dir(self, prog_name: str) -> str:
        return os.path.join(APP_DATA_ROOT, prog_name)

    def _get_installed_target(self, prog_name: str):
        pdir = self._get_prog_dir(prog_name)
        if not os.path.isdir(pdir):
            return None, False, False

        candidates = [
            (os.path.join(pdir, f"InfoLight_{prog_name}.exe"), True, True),
            (os.path.join(pdir, f"{prog_name}.exe"), True, True),
            (os.path.join(pdir, f"{prog_name}.pyw"), False, True),
            (os.path.join(pdir, f"{prog_name}.py"), False, False),
        ]
        for path, is_exe, is_gui in candidates:
            if os.path.isfile(path):
                return path, is_exe, is_gui

        for fn in os.listdir(pdir):
            low = fn.lower()
            full = os.path.join(pdir, fn)
            if low.endswith(".exe"):
                return full, True, True
            if low.endswith(".pyw"):
                return full, False, True
            if low.endswith(".py"):
                return full, False, False

        return None, False, False

    # -------------------- AUTOSTART WINDOWS (HKCU\...\Run) --------------------

    def _is_autostart_enabled(self, prog_name: str) -> bool:
        if winreg is None:
            return False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as k:
                winreg.QueryValueEx(k, f"InfoLight_{prog_name}")
                return True
        except Exception:
            return False

    def _set_autostart(self, prog_name: str, enable: bool, target_path: str = None, is_exe: bool = False, is_gui: bool = True):
        if winreg is None:
            return
        run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
        val_name = f"InfoLight_{prog_name}"
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, run_key) as k:
                if enable and target_path and os.path.exists(target_path):
                    user_args = self.args_var.get().strip()
                    if is_exe:
                        cmd = f'"{target_path}"'
                    else:
                        py_exe, pyw_exe = self._get_python_executables()
                        runner = pyw_exe if is_gui else py_exe
                        cmd = f'"{runner}" "{target_path}"'
                    if user_args:
                        cmd += f" {user_args}"
                    winreg.SetValueEx(k, val_name, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(k, val_name)
                    except FileNotFoundError:
                        pass
        except Exception as e:
            self._set_status(f"Błąd autostartu: {e}", is_error=True)

    def _is_launcher_autostart_enabled(self) -> bool:
        if winreg is None:
            return False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as k:
                winreg.QueryValueEx(k, "InfoLight_Launcher")
                return True
        except Exception:
            return False

    def _toggle_launcher_autostart(self):
        if winreg is None:
            return
        run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
        enable = self.launcher_autostart_var.get()
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, run_key) as k:
                if enable:
                    if getattr(sys, "frozen", False) or "__compiled__" in globals():
                        cmd = f'"{os.path.abspath(sys.executable)}"'
                    else:
                        _, pyw_exe = self._get_python_executables()
                        cmd = f'"{pyw_exe}" "{os.path.abspath(__file__)}"'
                    winreg.SetValueEx(k, "InfoLight_Launcher", 0, winreg.REG_SZ, cmd)
                    self._set_status("Dodano InfoLight Launcher do autostartu Windows.")
                else:
                    try:
                        winreg.DeleteValue(k, "InfoLight_Launcher")
                    except FileNotFoundError:
                        pass
                    self._set_status("Usunięto InfoLight Launcher z autostartu Windows.")
        except Exception as e:
            self._set_status(f"Błąd autostartu Launchera: {e}", is_error=True)

    # -------------------- GUI LAUNCHERA --------------------

    def _build_ui(self):
        root_frame = ttk.Frame(self.root, padding=12)
        root_frame.pack(fill=tk.BOTH, expand=True)

        # Nagłówek
        top_bar = ttk.Frame(root_frame)
        top_bar.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(top_bar, text="InfoLight Launcher", font=("Segoe UI", 15, "bold")).pack(side=tk.LEFT)
        ttk.Checkbutton(
            top_bar,
            text="Autostart Launchera z Windows",
            variable=self.launcher_autostart_var,
            command=self._toggle_launcher_autostart,
        ).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(top_bar, text="Odśwież", command=self.refresh_github_catalog).pack(side=tk.RIGHT)

        # Podział: lewa lista programów | prawa karta szczegółów i akcji
        panes = ttk.Frame(root_frame)
        panes.pack(fill=tk.BOTH, expand=True)

        left_box = ttk.LabelFrame(panes, text="Programy InfoLight", padding=8)
        left_box.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))

        self.prog_listbox = tk.Listbox(left_box, width=22, font=("Segoe UI", 10), exportselection=False)
        self.prog_listbox.pack(fill=tk.BOTH, expand=True)
        self.prog_listbox.bind("<<ListboxSelect>>", self._on_listbox_select)
        self.prog_listbox.bind("<Double-Button-1>", lambda e: self.launch_selected_program())

        right_box = ttk.LabelFrame(panes, text="Szczegóły i uruchamianie", padding=12)
        right_box.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        right_box.columnconfigure(1, weight=1)

        self.title_lbl = ttk.Label(right_box, text="Wybierz program", font=("Segoe UI", 13, "bold"))
        self.title_lbl.grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 2))

        self.state_lbl = ttk.Label(right_box, text="Status: —", foreground="#475569")
        self.state_lbl.grid(row=1, column=0, columnspan=2, sticky=tk.W, pady=(0, 10))

        ttk.Label(right_box, text="Wersja:").grid(row=2, column=0, sticky=tk.W, pady=4, padx=(0, 8))
        self.ver_combo = ttk.Combobox(right_box, textvariable=self.version_var, state="readonly")
        self.ver_combo.grid(row=2, column=1, sticky=tk.EW, pady=4)

        ttk.Label(right_box, text="Argumenty:").grid(row=3, column=0, sticky=tk.W, pady=4, padx=(0, 8))
        self.args_entry = ttk.Entry(right_box, textvariable=self.args_var)
        self.args_entry.grid(row=3, column=1, sticky=tk.EW, pady=4)
        self.args_entry.bind("<FocusOut>", lambda e: self._save_current_prefs())

        # Opcje autostartu i autouruchomienia
        opts_frame = ttk.LabelFrame(right_box, text="Automatyzacja i skróty", padding=8)
        opts_frame.grid(row=4, column=0, columnspan=2, sticky=tk.EW, pady=(10, 10))

        ttk.Checkbutton(
            opts_frame,
            text="Autostart wybranego programu z systemem Windows",
            variable=self.autostart_var,
            command=self._on_prog_autostart_toggled,
        ).pack(anchor=tk.W, pady=2)

        ttk.Checkbutton(
            opts_frame,
            text="Autouruchomienie programu po instalacji / aktualizacji",
            variable=self.autolaunch_var,
            command=self._save_current_prefs,
        ).pack(anchor=tk.W, pady=2)

        ttk.Checkbutton(
            opts_frame,
            text="Skrót na pulpit (Menu Start w C:\\ProgramData zawsze)",
            variable=self.shortcut_var,
            command=self._save_current_prefs,
        ).pack(anchor=tk.W, pady=2)

        # Główny przycisk URUCHOM
        self.launch_btn = ttk.Button(right_box, text="▶ URUCHOM PROGRAM", command=self.launch_selected_program)
        self.launch_btn.grid(row=5, column=0, columnspan=2, sticky=tk.EW, ipady=6, pady=(4, 6))

        # Przyciski instalacji / aktualizacji / folderu
        sub_btns = ttk.Frame(right_box)
        sub_btns.grid(row=6, column=0, columnspan=2, sticky=tk.EW)

        self.install_btn = ttk.Button(sub_btns, text="Zainstaluj / Aktualizuj", command=self.install_or_update_selected)
        self.install_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 4))

        self.folder_btn = ttk.Button(sub_btns, text="Folder", command=self._open_selected_folder)
        self.folder_btn.pack(side=tk.LEFT, padx=4)

        self.uninstall_btn = ttk.Button(sub_btns, text="Usuń", command=self.uninstall_selected)
        self.uninstall_btn.pack(side=tk.RIGHT, padx=(4, 0))

        # Status na dole
        self.status_lbl = ttk.Label(root_frame, text="Gotowy.", foreground="#1b5e20")
        self.status_lbl.pack(side=tk.BOTTOM, anchor=tk.W, fill=tk.X, pady=(8, 0))

    def _set_status(self, msg: str, is_error: bool = False):
        self.status_lbl.config(text=msg, foreground="#b71c1c" if is_error else "#1b5e20")
        self.root.update_idletasks()

    # -------------------- LISTA PROGRAMÓW I PREFERENCJE --------------------

    def _load_local_programs(self):
        """Wczytuje od razu lokalnie zainstalowane programy zanim odpowie GitHub."""
        if os.path.isdir(APP_DATA_ROOT):
            for name in sorted(os.listdir(APP_DATA_ROOT)):
                full = os.path.join(APP_DATA_ROOT, name)
                if os.path.isdir(full):
                    self.catalog.setdefault(name, [])
        self._refresh_listbox()

    def refresh_github_catalog(self):
        self._set_status("Synchronizacja katalogu z GitHub...")

        def worker():
            try:
                root_url = f"https://api.github.com/repos/{self.gh_user}/{self.gh_repo}/contents?ref={self.gh_branch}"
                items = fetch_json(root_url)
                ignored = {"esteregg", "easteregg", ".github", "docs", "assets", "icons"}
                new_cat = dict(self.catalog)

                for item in items:
                    if item.get("type") != "dir":
                        continue
                    dname = item.get("name", "")
                    if dname.startswith(".") or dname.lower() in ignored:
                        continue
                    sub_url = f"https://api.github.com/repos/{self.gh_user}/{self.gh_repo}/contents/{dname}?ref={self.gh_branch}"
                    try:
                        sub_items = fetch_json(sub_url)
                    except Exception:
                        sub_items = []

                    vers = []
                    for f in sub_items:
                        if f.get("type") != "file":
                            continue
                        fn = f.get("name", "")
                        low = fn.lower()
                        if low.endswith((".exe", ".pyw", ".py")):
                            vers.append({
                                "name": fn,
                                "label": extract_version_label(fn),
                                "download_url": f.get("download_url"),
                                "is_exe": low.endswith(".exe"),
                                "is_gui": low.endswith((".exe", ".pyw")),
                            })
                    vers.sort(key=lambda v: parse_version_key(v["name"]), reverse=True)
                    new_cat[dname] = vers

                self.root.after(0, lambda: self._on_catalog_ready(new_cat))
            except Exception as e:
                self.root.after(0, lambda: self._set_status(f"Tryb offline (błąd GitHub: {e})", is_error=True))

        threading.Thread(target=worker, daemon=True).start()

    def _on_catalog_ready(self, new_cat: dict):
        self.catalog = new_cat
        self._refresh_listbox()
        self._set_status(f"Zsynchronizowano {len(self.catalog)} program(y).")

    def _refresh_listbox(self):
        prev = self.selected_prog
        progs = sorted(self.catalog.keys(), key=lambda x: (0 if x.lower() == "notebook" else 1, x.lower()))
        self.prog_listbox.delete(0, tk.END)
        for p in progs:
            target, is_exe, _ = self._get_installed_target(p)
            badge = f" [{'EXE' if is_exe else 'PY'}]" if target else ""
            self.prog_listbox.insert(tk.END, f"{p}{badge}")

        if progs:
            idx = progs.index(prev) if prev in progs else 0
            self.prog_listbox.selection_clear(0, tk.END)
            self.prog_listbox.selection_set(idx)
            self._select_program(progs[idx])

    def _on_listbox_select(self, event=None):
        sel = self.prog_listbox.curselection()
        if not sel:
            return
        raw_text = self.prog_listbox.get(sel[0])
        prog_name = raw_text.split(" [")[0]
        self._select_program(prog_name)

    def _select_program(self, prog_name: str):
        self.selected_prog = prog_name
        self.title_lbl.config(text=f"InfoLight {prog_name}")

        prefs = self.settings.get("programs", {}).get(prog_name, {})
        self.args_var.set(prefs.get("args", ""))
        self.shortcut_var.set(prefs.get("shortcut", True))
        self.autolaunch_var.set(prefs.get("autolaunch", True))

        reg_auto = self._is_autostart_enabled(prog_name)
        self.autostart_var.set(reg_auto if winreg is not None else prefs.get("autostart", False))

        versions = self.catalog.get(prog_name, [])
        labels = [v["label"] for v in versions]
        self.ver_combo["values"] = labels
        if labels:
            self.version_var.set(labels[0])
            self.install_btn.config(state=tk.NORMAL)
        else:
            self.version_var.set("Brak na GitHub")
            self.install_btn.config(state=tk.DISABLED)

        target, is_exe, _ = self._get_installed_target(prog_name)
        if target:
            mode = "EXE" if is_exe else "Python"
            self.state_lbl.config(text=f"Status: Zainstalowano ({mode}) — {os.path.basename(target)}", foreground="#1b5e20")
            self.launch_btn.config(state=tk.NORMAL)
            self.uninstall_btn.config(state=tk.NORMAL)
        else:
            self.state_lbl.config(text="Status: Niezainstalowano", foreground="#b45309")
            self.launch_btn.config(state=tk.DISABLED)
            self.uninstall_btn.config(state=tk.DISABLED)

    def _save_current_prefs(self):
        prog = self.selected_prog
        if not prog:
            return
        self.settings.setdefault("programs", {})[prog] = {
            "args": self.args_var.get(),
            "shortcut": self.shortcut_var.get(),
            "autostart": self.autostart_var.get(),
            "autolaunch": self.autolaunch_var.get(),
        }
        self._save_settings()
        target, is_exe, is_gui = self._get_installed_target(prog)
        if target:
            self._set_autostart(prog, self.autostart_var.get(), target, is_exe, is_gui)

    def _on_prog_autostart_toggled(self):
        self._save_current_prefs()
        prog = self.selected_prog
        if not prog:
            return
        target, _, _ = self._get_installed_target(prog)
        if self.autostart_var.get():
            if target:
                self._set_status(f"Dodano {prog} do autostartu Windows.")
            else:
                self._set_status(f"Autostart dla {prog} zostanie aktywowany zaraz po instalacji.")
        else:
            self._set_status(f"Usunięto {prog} z autostartu Windows.")

    # -------------------- SKRÓTY I PYTHON --------------------

    def _get_python_executables(self):
        candidates = []
        if not (getattr(sys, "frozen", False) or "__compiled__" in globals()):
            candidates.append(sys.executable)
        for cmd in ("python", "python3"):
            found = shutil.which(cmd)
            if found:
                candidates.append(found)
        local_py = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python")
        if os.path.isdir(local_py):
            for sub in sorted(os.listdir(local_py), reverse=True):
                p = os.path.join(local_py, sub, "python.exe")
                if os.path.isfile(p):
                    candidates.append(p)
        for py in candidates:
            if os.path.isfile(py):
                bdir = os.path.dirname(py)
                py_exe = os.path.join(bdir, "python.exe")
                pyw_exe = os.path.join(bdir, "pythonw.exe")
                return (py_exe if os.path.isfile(py_exe) else py, pyw_exe if os.path.isfile(pyw_exe) else py)
        return "python.exe", "pythonw.exe"

    def _get_desktop_dir(self) -> str:
        if HAS_WIN32COM:
            try:
                shell = win32com.client.Dispatch("WScript.Shell")
                d = shell.SpecialFolders("Desktop")
                if d and os.path.isdir(d):
                    return d
            except Exception:
                pass
        up = os.environ.get("USERPROFILE", os.path.expanduser("~"))
        for cand in (os.path.join(up, "OneDrive", "Desktop"), os.path.join(up, "OneDrive", "Pulpit"), os.path.join(up, "Desktop")):
            if os.path.isdir(cand):
                return cand
        return os.path.join(up, "Desktop")

    def _get_start_menu_dirs(self) -> list[str]:
        dirs = []
        common = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs")
        user = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
        if os.path.isdir(common):
            dirs.append(common)
        if user:
            os.makedirs(user, exist_ok=True)
            dirs.append(user)
        return dirs

    def _write_lnk_file(self, lnk_path: str, target_path: str, arguments: str, working_dir: str, icon_path: str = None):
        os.makedirs(os.path.dirname(lnk_path), exist_ok=True)
        if HAS_WIN32COM:
            shell = win32com.client.Dispatch("WScript.Shell")
            s = shell.CreateShortCut(lnk_path)
            s.TargetPath = target_path
            if arguments:
                s.Arguments = arguments
            s.WorkingDirectory = working_dir
            if icon_path and os.path.exists(icon_path):
                s.IconLocation = icon_path
            s.save()
            return

        def esc(v: str) -> str:
            return v.replace('"', '""')

        lines = [
            'Set shell = CreateObject("WScript.Shell")',
            f'Set s = shell.CreateShortCut("{esc(lnk_path)}")',
            f's.TargetPath = "{esc(target_path)}"',
            f's.WorkingDirectory = "{esc(working_dir)}"',
        ]
        if arguments:
            lines.append(f's.Arguments = "{esc(arguments)}"')
        if icon_path and os.path.exists(icon_path):
            lines.append(f's.IconLocation = "{esc(icon_path)}"')
        lines.append("s.Save")

        fd, vbs = tempfile.mkstemp(suffix=".vbs")
        try:
            with os.fdopen(fd, "w", encoding="utf-16le") as f:
                f.write("\ufeff" + "\r\n".join(lines))
            subprocess.run(["cscript.exe", "//Nologo", vbs], check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        finally:
            if os.path.exists(vbs):
                os.remove(vbs)

    def _create_shortcuts(self, prog: str, target_file: str, is_exe: bool, is_gui: bool):
        pdir = os.path.dirname(target_file)
        lnk_name = f"InfoLight {prog}.lnk"
        user_args = self.args_var.get().strip()
        if is_exe:
            t_exe = target_file
            args = user_args
            ico = target_file
        else:
            py_exe, pyw_exe = self._get_python_executables()
            t_exe = pyw_exe if is_gui else py_exe
            args = f'"{target_file}"' + (f" {user_args}" if user_args else "")
            cand_ico = os.path.join(pdir, "icon.ico")
            ico = cand_ico if (prog.lower() == "notebook" and os.path.exists(cand_ico)) else None

        for sm_dir in self._get_start_menu_dirs():
            try:
                self._write_lnk_file(os.path.join(sm_dir, lnk_name), t_exe, args, pdir, ico)
                break
            except Exception:
                continue

        if self.shortcut_var.get():
            try:
                self._write_lnk_file(os.path.join(self._get_desktop_dir(), lnk_name), t_exe, args, pdir, ico)
            except Exception:
                pass

    # -------------------- AKCJE LAUNCHERA --------------------

    def launch_selected_program(self):
        prog = self.selected_prog
        if not prog:
            return
        target, is_exe, is_gui = self._get_installed_target(prog)
        if not target:
            self._set_status(f"{prog} nie jest jeszcze zainstalowany.", is_error=True)
            return

        self._save_current_prefs()
        user_args = self.args_var.get().strip()
        env = os.environ.copy()
        if user_args:
            env["INFOLIGHT_ARGS"] = user_args

        if is_exe:
            cmd = [target]
        else:
            py_exe, pyw_exe = self._get_python_executables()
            cmd = [pyw_exe if is_gui else py_exe, target]
        if user_args:
            cmd.extend(user_args.split())

        try:
            subprocess.Popen(cmd, cwd=os.path.dirname(target), env=env)
            self._set_status(f"Uruchomiono InfoLight {prog}.")
        except Exception as e:
            self._set_status(f"Błąd uruchamiania: {e}", is_error=True)

    def install_or_update_selected(self):
        prog = self.selected_prog
        if not prog:
            return
        label = self.version_var.get().strip()
        chosen = next((v for v in self.catalog.get(prog, []) if v["label"] == label), None)
        if not chosen or not chosen.get("download_url"):
            self._set_status("Wybierz poprawną wersję z listy.", is_error=True)
            return

        self._save_current_prefs()
        self._set_status(f"Pobieranie i instalacja {prog} ({chosen['label']})...")

        def worker():
            try:
                pdir = self._get_prog_dir(prog)
                os.makedirs(pdir, exist_ok=True)
                for old in os.listdir(pdir):
                    if old.lower().endswith((".exe", ".py", ".pyw", ".bat")):
                        try:
                            os.remove(os.path.join(pdir, old))
                        except Exception:
                            pass

                dest_name = f"InfoLight_{prog}.exe" if chosen["is_exe"] else f"{prog}{'.pyw' if chosen['is_gui'] else '.py'}"
                dest_path = os.path.join(pdir, dest_name)
                data = _open_url(chosen["download_url"], timeout=25)
                with open(dest_path, "wb") as f:
                    f.write(data)

                if prog.lower() == "notebook":
                    try:
                        ico_data = _open_url(f"https://raw.githubusercontent.com/{self.gh_user}/{self.gh_repo}/{self.gh_branch}/Notebook/icon.ico", timeout=10)
                        with open(os.path.join(pdir, "icon.ico"), "wb") as f:
                            f.write(ico_data)
                    except Exception:
                        pass

                self._create_shortcuts(prog, dest_path, chosen["is_exe"], chosen["is_gui"])
                self._set_autostart(prog, self.autostart_var.get(), dest_path, chosen["is_exe"], chosen["is_gui"])

                def done():
                    self._refresh_listbox()
                    self._set_status(f"Zainstalowano {prog} ({chosen['label']}).")
                    if self.autolaunch_var.get():
                        self.launch_selected_program()

                self.root.after(0, done)
            except Exception as e:
                self.root.after(0, lambda: self._set_status(f"Błąd instalacji: {e}", is_error=True))

        threading.Thread(target=worker, daemon=True).start()

    def _open_selected_folder(self):
        if not self.selected_prog:
            return
        pdir = self._get_prog_dir(self.selected_prog)
        os.makedirs(pdir, exist_ok=True)
        os.startfile(pdir)

    def uninstall_selected(self):
        prog = self.selected_prog
        if not prog:
            return
        if not messagebox.askyesno("Usuń program", f"Usunąć InfoLight {prog} wraz ze skrótami i autostartem?"):
            return

        self._set_autostart(prog, False)
        pdir = self._get_prog_dir(prog)
        if os.path.isdir(pdir):
            shutil.rmtree(pdir, ignore_errors=True)

        lnk_name = f"InfoLight {prog}.lnk"
        for path in [os.path.join(self._get_desktop_dir(), lnk_name)] + [os.path.join(d, lnk_name) for d in self._get_start_menu_dirs()]:
            if os.path.exists(path):
                try:
                    os.remove(path)
                except Exception:
                    pass

        self._refresh_listbox()
        self._set_status(f"Usunięto InfoLight {prog}.")


if __name__ == "__main__":
    set_windows_app_id(APP_ID)
    root = tk.Tk()
    app = InfoLightLauncherApp(root)
    root.mainloop()
