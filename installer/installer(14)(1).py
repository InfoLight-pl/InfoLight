import os
import re
import sys
import json
import shutil
import tempfile
import subprocess
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import winreg
except ImportError:
    winreg = None

try:
    import win32com.client
    HAS_WIN32COM = True
except ImportError:
    HAS_WIN32COM = False


APP_TITLE = "InfoLight Installer"
DEFAULT_GITHUB_USER = "InfoLight-pl"
DEFAULT_GITHUB_REPO = "InfoLight"
DEFAULT_GITHUB_BRANCH = "main"

BASE_INSTALL_DIR = os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")),
    "InfoLight"
)
SETTINGS_FILE = os.path.join(BASE_INSTALL_DIR, "installer_settings.json")


def parse_version_key(filename: str):
    """Sortuje stabilne wydania przed wersjami beta, uwzględniając numery wersji."""
    base = os.path.splitext(filename)[0]
    m_beta = re.search(r"vB(\d+(?:\.\d+)*)", base, re.IGNORECASE)
    if m_beta:
        nums = tuple(int(x) for x in m_beta.group(1).split("."))
        return (1, nums)
    m_stable = re.search(r"v(\d+(?:\.\d+)*)", base, re.IGNORECASE)
    if m_stable:
        nums = tuple(int(x) for x in m_stable.group(1).split("."))
        return (0, nums)
    return (2, (0,))


def extract_version_label(filename: str) -> str:
    """Wyciąga etykietę wersji (np. v1.2 lub vB1.0) z nazwy pliku."""
    base = os.path.splitext(filename)[0]
    m = re.search(r"(vB?\d+(?:\.\d+)*)", base, re.IGNORECASE)
    return m.group(1) if m else base


def fetch_json(url: str):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "InfoLight-Installer/3.0",
            "Accept": "application/vnd.github.v3+json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


class InfoLightInstallerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("540x430")
        self.root.resizable(False, False)

        os.makedirs(BASE_INSTALL_DIR, exist_ok=True)
        self.settings = self._load_settings()

        self.catalog = {}  # {prog_name: [{"name": ..., "download_url": ..., "path": ...}, ...]}
        self.advanced_visible = False

        self._build_ui()
        self.refresh_github_catalog()

    def _load_settings(self) -> dict:
        default_data = {
            "github_user": DEFAULT_GITHUB_USER,
            "github_repo": DEFAULT_GITHUB_REPO,
            "github_branch": DEFAULT_GITHUB_BRANCH,
            "programs": {},
        }
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                default_data.update(loaded)
            except Exception:
                pass
        return default_data

    def _save_settings(self):
        try:
            os.makedirs(BASE_INSTALL_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2, ensure_ascii=False)
        except Exception as e:
            self._set_status(f"Błąd zapisu ustawień: {e}", is_error=True)

    def _get_commit_time_for_file(self, repo_path: str) -> str:
        user = self.settings.get("github_user", DEFAULT_GITHUB_USER)
        repo = self.settings.get("github_repo", DEFAULT_GITHUB_REPO)
        branch = self.settings.get("github_branch", DEFAULT_GITHUB_BRANCH)
        url = (
            f"https://api.github.com/repos/{user}/{repo}/commits"
            f"?path={urllib.request.quote(repo_path)}&sha={urllib.request.quote(branch)}&per_page=1"
        )
        try:
            data = fetch_json(url)
            if isinstance(data, list) and data:
                iso_date = data[0]["commit"]["committer"]["date"]
                return iso_date.replace("T", " ").replace("Z", " UTC")
        except Exception:
            pass
        return "nieznana data"

    def _build_ui(self):
        main_frame = ttk.Frame(self.root, padding=14)
        main_frame.pack(fill="both", expand=True)

        # Wybór programu
        row_prog = ttk.Frame(main_frame)
        row_prog.pack(fill="x", pady=(0, 8))
        ttk.Label(row_prog, text="Program:", width=12).pack(side="left")
        self.prog_var = tk.StringVar()
        self.prog_combo = ttk.Combobox(row_prog, textvariable=self.prog_var, state="readonly", width=32)
        self.prog_combo.pack(side="left", padx=(0, 8))
        self.prog_combo.bind("<<ComboboxSelected>>", self._on_program_changed)
        ttk.Button(row_prog, text="Odśwież", command=self.refresh_github_catalog).pack(side="left")

        # Wybór wersji
        row_ver = ttk.Frame(main_frame)
        row_ver.pack(fill="x", pady=(0, 8))
        ttk.Label(row_ver, text="Wersja:", width=12).pack(side="left")
        self.ver_var = tk.StringVar()
        self.ver_combo = ttk.Combobox(row_ver, textvariable=self.ver_var, state="readonly", width=32)
        self.ver_combo.pack(side="left")

        # Argumenty startowe
        row_arg = ttk.Frame(main_frame)
        row_arg.pack(fill="x", pady=(0, 8))
        ttk.Label(row_arg, text="Arg:", width=12).pack(side="left")
        self.args_var = tk.StringVar()
        self.args_entry = ttk.Entry(row_arg, textvariable=self.args_var, width=44)
        self.args_entry.pack(side="left", fill="x", expand=True)

        # Opcje skrótów i domyślny program
        row_opts = ttk.Frame(main_frame)
        row_opts.pack(fill="x", pady=(0, 12))
        self.shortcut_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            row_opts,
            text="Skrót na pulpit (Menu Start tworzony zawsze)",
            variable=self.shortcut_var,
            command=self._save_program_prefs,
        ).pack(side="left")

        self.default_btn = ttk.Button(
            row_opts,
            text="Domyślny",
            command=lambda: self.set_notebook_as_default(silent=False),
        )
        self.default_btn.pack(side="right")

        # Główne przyciski akcji
        row_actions = ttk.Frame(main_frame)
        row_actions.pack(fill="x", pady=(0, 10))

        self.btn_install = ttk.Button(
            row_actions, text="Instaluj", command=lambda: self.install_or_update(is_update=False)
        )
        self.btn_install.pack(side="left", expand=True, fill="x", padx=(0, 4))

        self.btn_update = ttk.Button(
            row_actions, text="Aktualizuj", command=lambda: self.install_or_update(is_update=True)
        )
        self.btn_update.pack(side="left", expand=True, fill="x", padx=4)

        self.btn_open = ttk.Button(row_actions, text="Otwórz", command=self.open_program)
        self.btn_open.pack(side="left", expand=True, fill="x", padx=4)

        self.btn_uninstall = ttk.Button(row_actions, text="Odinstaluj", command=self.uninstall_program)
        self.btn_uninstall.pack(side="left", expand=True, fill="x", padx=(4, 0))

        # Narzędzia dodatkowe
        row_tools = ttk.Frame(main_frame)
        row_tools.pack(fill="x", pady=(0, 8))
        ttk.Button(row_tools, text="Folder programu", command=self._open_program_folder).pack(side="left", padx=(0, 6))
        ttk.Button(row_tools, text="Utwórz skróty teraz", command=self._manual_create_shortcut).pack(side="left", padx=(0, 6))
        ttk.Button(row_tools, text="Zaawansowane", command=self.toggle_advanced_panel).pack(side="right")

        # Panel zaawansowany (GitHub)
        self.adv_frame = ttk.LabelFrame(main_frame, text="Ustawienia zaawansowane i źródło GitHub", padding=8)

        adv_r1 = ttk.Frame(self.adv_frame)
        adv_r1.pack(fill="x", pady=2)
        ttk.Label(adv_r1, text="User:", width=10).pack(side="left")
        self.gh_user_var = tk.StringVar(value=self.settings.get("github_user", DEFAULT_GITHUB_USER))
        ttk.Entry(adv_r1, textvariable=self.gh_user_var, width=25).pack(side="left", padx=(0, 10))

        ttk.Label(adv_r1, text="Branch:", width=8).pack(side="left")
        self.gh_branch_var = tk.StringVar(value=self.settings.get("github_branch", DEFAULT_GITHUB_BRANCH))
        ttk.Entry(adv_r1, textvariable=self.gh_branch_var, width=14).pack(side="left")

        adv_r2 = ttk.Frame(self.adv_frame)
        adv_r2.pack(fill="x", pady=2)
        ttk.Label(adv_r2, text="Repo:", width=10).pack(side="left")
        self.gh_repo_var = tk.StringVar(value=self.settings.get("github_repo", DEFAULT_GITHUB_REPO))
        ttk.Entry(adv_r2, textvariable=self.gh_repo_var, width=25).pack(side="left", padx=(0, 10))
        ttk.Button(adv_r2, text="Zastosuj", command=self._apply_github_settings).pack(side="left", padx=(0, 4))
        ttk.Button(adv_r2, text="Reset", command=self._reset_github_defaults).pack(side="left")

        # Pasek statusu
        self.status_var = tk.StringVar(value="Gotowy.")
        self.status_label = ttk.Label(
            main_frame,
            textvariable=self.status_var,
            foreground="green",
            wraplength=500,
            justify="left",
        )
        self.status_label.pack(side="bottom", fill="x", pady=(8, 0))

    def toggle_advanced_panel(self):
        if self.advanced_visible:
            self.adv_frame.pack_forget()
            self.advanced_visible = False
        else:
            self.adv_frame.pack(fill="x", pady=(4, 4))
            self.advanced_visible = True

    def _apply_github_settings(self):
        self.settings["github_user"] = self.gh_user_var.get().strip() or DEFAULT_GITHUB_USER
        self.settings["github_repo"] = self.gh_repo_var.get().strip() or DEFAULT_GITHUB_REPO
        self.settings["github_branch"] = self.gh_branch_var.get().strip() or DEFAULT_GITHUB_BRANCH
        self._save_settings()
        self.refresh_github_catalog()

    def _reset_github_defaults(self):
        self.gh_user_var.set(DEFAULT_GITHUB_USER)
        self.gh_repo_var.set(DEFAULT_GITHUB_REPO)
        self.gh_branch_var.set(DEFAULT_GITHUB_BRANCH)
        self._apply_github_settings()

    def _set_status(self, msg: str, is_error: bool = False):
        self.status_var.set(msg)
        self.status_label.configure(foreground="red" if is_error else "green")
        self.root.update_idletasks()

    def _get_prog_dir(self, prog_name: str) -> str:
        return os.path.join(BASE_INSTALL_DIR, prog_name)

    def _get_installed_script(self, prog_name: str):
        prog_dir = self._get_prog_dir(prog_name)
        if not os.path.isdir(prog_dir):
            return None
        for ext in (".pyw", ".py"):
            candidate = os.path.join(prog_dir, f"{prog_name}{ext}")
            if os.path.exists(candidate):
                return candidate
        for fn in os.listdir(prog_dir):
            if fn.lower().endswith((".pyw", ".py")):
                return os.path.join(prog_dir, fn)
        return None

    def _load_program_prefs(self):
        prog_name = self.prog_var.get()
        prefs = self.settings.get("programs", {}).get(prog_name, {})
        self.args_var.set(prefs.get("args", ""))
        self.shortcut_var.set(prefs.get("shortcut", True))

        if prog_name.lower() == "notebook":
            self.default_btn.pack(side="right")
        else:
            self.default_btn.pack_forget()

    def _save_program_prefs(self):
        prog_name = self.prog_var.get()
        if not prog_name:
            return
        self.settings.setdefault("programs", {})[prog_name] = {
            "args": self.args_var.get().strip(),
            "shortcut": bool(self.shortcut_var.get()),
        }
        self._save_settings()

    def _on_program_changed(self, event=None):
        self._load_program_prefs()
        self._update_versions_dropdown()

    def refresh_github_catalog(self):
        user = self.settings.get("github_user", DEFAULT_GITHUB_USER)
        repo = self.settings.get("github_repo", DEFAULT_GITHUB_REPO)
        branch = self.settings.get("github_branch", DEFAULT_GITHUB_BRANCH)

        self._set_status(f"Pobieranie listy programów z {user}/{repo} ({branch})...")
        root_url = f"https://api.github.com/repos/{user}/{repo}/contents?ref={urllib.request.quote(branch)}"

        try:
            items = fetch_json(root_url)
            new_catalog = {}
            for item in items:
                if item.get("type") == "dir":
                    prog_name = item["name"]
                    dir_url = item["url"]
                    try:
                        sub_items = fetch_json(dir_url)
                        scripts = [
                            f for f in sub_items
                            if f.get("type") == "file" and f["name"].lower().endswith((".py", ".pyw"))
                        ]
                        scripts.sort(key=lambda x: parse_version_key(x["name"]))
                        new_catalog[prog_name] = scripts
                    except Exception:
                        new_catalog[prog_name] = []

            self.catalog = new_catalog
            prog_names = sorted(self.catalog.keys())
            self.prog_combo["values"] = prog_names
            if prog_names:
                if self.prog_var.get() not in prog_names:
                    self.prog_var.set(prog_names[0])
                self._on_program_changed()
                self._set_status(f"Załadowano {len(prog_names)} programów z GitHub.")
            else:
                self.ver_combo["values"] = []
                self.ver_var.set("")
                self._set_status("Brak folderów z programami w repozytorium.", is_error=True)
        except Exception as e:
            self._set_status(f"Błąd połączenia z GitHub: {e}", is_error=True)

    def _update_versions_dropdown(self):
        prog_name = self.prog_var.get()
        scripts = self.catalog.get(prog_name, [])
        if not scripts:
            self.ver_combo["values"] = ["(brak plików)"]
            self.ver_var.set("(brak plików)")
            self.btn_install.configure(state="disabled")
            self.btn_update.configure(state="disabled")
            return

        labels = [f"{extract_version_label(s['name'])} ({s['name']})" for s in scripts]
        self.ver_combo["values"] = labels
        self.ver_var.set(labels[0])
        self.btn_install.configure(state="normal")
        self.btn_update.configure(state="normal")

    def _get_python_executables(self):
        py_exe = sys.executable
        py_dir = os.path.dirname(py_exe)
        pyw_candidate = os.path.join(py_dir, "pythonw.exe")
        pyw_exe = pyw_candidate if os.path.exists(pyw_candidate) else py_exe
        return py_exe, pyw_exe

    def _is_valid_ico(self, filepath: str) -> bool:
        try:
            with open(filepath, "rb") as f:
                header = f.read(4)
            return header == b"\x00\x00\x01\x00"
        except Exception:
            return False

    def _download_notebook_icon(self):
        user = self.settings.get("github_user", DEFAULT_GITHUB_USER)
        repo = self.settings.get("github_repo", DEFAULT_GITHUB_REPO)
        branch = self.settings.get("github_branch", DEFAULT_GITHUB_BRANCH)

        prog_dir = self._get_prog_dir("Notebook")
        os.makedirs(prog_dir, exist_ok=True)
        ico_dest = os.path.join(prog_dir, "icon.ico")

        raw_url = f"https://raw.githubusercontent.com/{user}/{repo}/{branch}/Notebook/icon.ico"
        try:
            req = urllib.request.Request(raw_url, headers={"User-Agent": "InfoLight-Installer/3.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
            tmp_ico = ico_dest + ".tmp"
            with open(tmp_ico, "wb") as f:
                f.write(data)
            if self._is_valid_ico(tmp_ico):
                os.replace(tmp_ico, ico_dest)
                return ico_dest
            else:
                os.remove(tmp_ico)
        except Exception:
            pass
        return ico_dest if (os.path.exists(ico_dest) and self._is_valid_ico(ico_dest)) else None

    def _get_desktop_dir(self) -> str:
        """Zwraca prawdziwą ścieżkę Pulpitu (w tym OneDrive Desktop / Pulpit)."""
        if HAS_WIN32COM:
            try:
                shell = win32com.client.Dispatch("WScript.Shell")
                desktop = shell.SpecialFolders("Desktop")
                if desktop and os.path.isdir(desktop):
                    return desktop
            except Exception:
                pass

        user_profile = os.environ.get("USERPROFILE", os.path.expanduser("~"))
        candidates = [
            os.path.join(user_profile, "OneDrive", "Desktop"),
            os.path.join(user_profile, "OneDrive", "Pulpit"),
            os.path.join(user_profile, "Desktop"),
            os.path.join(user_profile, "Pulpit"),
        ]
        for path in candidates:
            if os.path.isdir(path):
                return path
        return os.path.join(user_profile, "Desktop")

    def _get_start_menu_dir(self) -> str:
        """
        Zwraca folder Menu Start:
        Priorytet: C:\ProgramData\Microsoft\Windows\Start Menu\Programs.
        Fallback (brak uprawnień Admina): %APPDATA%\Microsoft\Windows\Start Menu\Programs.
        """
        common_programs = os.path.join(
            os.environ.get("ProgramData", r"C:\ProgramData"),
            r"Microsoft\Windows\Start Menu\Programs",
        )
        user_programs = os.path.join(
            os.environ.get("APPDATA", ""),
            r"Microsoft\Windows\Start Menu\Programs",
        )

        if os.path.isdir(common_programs):
            try:
                test_file = os.path.join(common_programs, ".write_test_infolight")
                with open(test_file, "w") as f:
                    f.write("ok")
                os.remove(test_file)
                return common_programs
            except Exception:
                pass

        os.makedirs(user_programs, exist_ok=True)
        return user_programs

    def _write_lnk_file(self, lnk_path: str, target_path: str, arguments: str, working_dir: str, icon_path: str = None):
        """Tworzy plik .lnk przez WScript.Shell (win32com lub natywny cscript.exe VBScript)."""
        os.makedirs(os.path.dirname(lnk_path), exist_ok=True)

        if HAS_WIN32COM:
            shell = win32com.client.Dispatch("WScript.Shell")
            skrot = shell.CreateShortCut(lnk_path)
            skrot.TargetPath = target_path
            if arguments:
                skrot.Arguments = arguments
            skrot.WorkingDirectory = working_dir
            if icon_path and os.path.exists(icon_path):
                skrot.IconLocation = icon_path
            skrot.save()
            return

        def vbs_esc(val: str) -> str:
            return val.replace('"', '""')

        vbs_lines = [
            'Set shell = CreateObject("WScript.Shell")',
            f'Set skrot = shell.CreateShortCut("{vbs_esc(lnk_path)}")',
            f'skrot.TargetPath = "{vbs_esc(target_path)}"',
            f'skrot.WorkingDirectory = "{vbs_esc(working_dir)}"',
        ]
        if arguments:
            vbs_lines.append(f'skrot.Arguments = "{vbs_esc(arguments)}"')
        if icon_path and os.path.exists(icon_path):
            vbs_lines.append(f'skrot.IconLocation = "{vbs_esc(icon_path)}"')
        vbs_lines.append("skrot.Save")

        fd, vbs_path = tempfile.mkstemp(suffix=".vbs")
        try:
            with os.fdopen(fd, "w", encoding="utf-16le") as f:
                f.write("\ufeff" + "\r\n".join(vbs_lines))
            subprocess.run(
                ["cscript.exe", "//Nologo", vbs_path],
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        finally:
            if os.path.exists(vbs_path):
                os.remove(vbs_path)

    def _create_shortcuts(self, prog_name: str, script_path: str, is_gui: bool, create_desktop: bool = True):
        """
        Tworzy:
        1. ZAWSZE skrót w Menu Start (C:\ProgramData\Microsoft\Windows\Start Menu\Programs lub fallback APPDATA)
        2. Opcjonalnie skrót na Pulpicie (gdy create_desktop == True)
        """
        py_exe, pyw_exe = self._get_python_executables()
        target_exe = pyw_exe if is_gui else py_exe
        prog_dir = os.path.dirname(script_path)
        shortcut_name = f"InfoLight {prog_name}.lnk"

        user_args = self.args_var.get().strip()
        arguments = f'"{script_path}"'
        if user_args:
            arguments += f" {user_args}"

        icon_path = None
        if prog_name.lower() == "notebook":
            candidate_ico = os.path.join(prog_dir, "icon.ico")
            if os.path.exists(candidate_ico) and self._is_valid_ico(candidate_ico):
                icon_path = candidate_ico

        created_locations = []

        # 1. ZAWSZE: Menu Start
        try:
            start_menu_dir = self._get_start_menu_dir()
            start_menu_lnk = os.path.join(start_menu_dir, shortcut_name)
            self._write_lnk_file(start_menu_lnk, target_exe, arguments, prog_dir, icon_path)
            created_locations.append(f"Menu Start ({start_menu_dir})")
        except Exception as e:
            self._set_status(f"Błąd tworzenia skrótu Menu Start: {e}", is_error=True)

        # 2. OPCJONALNIE: Pulpit
        if create_desktop:
            try:
                desktop_dir = self._get_desktop_dir()
                desktop_lnk = os.path.join(desktop_dir, shortcut_name)
                self._write_lnk_file(desktop_lnk, target_exe, arguments, prog_dir, icon_path)
                created_locations.append(f"Pulpit ({desktop_dir})")
            except Exception as e:
                self._set_status(f"Błąd tworzenia skrótu Pulpitu: {e}", is_error=True)

        return created_locations

    def _manual_create_shortcut(self):
        prog_name = self.prog_var.get()
        if not prog_name:
            return
        script_path = self._get_installed_script(prog_name)
        if not script_path:
            self._set_status(f"Program {prog_name} nie jest jeszcze zainstalowany.", is_error=True)
            return

        if prog_name.lower() == "notebook":
            self._download_notebook_icon()

        is_gui = script_path.lower().endswith(".pyw")
        locs = self._create_shortcuts(prog_name, script_path, is_gui, create_desktop=True)
        if locs:
            self._set_status(f"Utworzono skróty: {', '.join(locs)}")

    def _open_program_folder(self):
        prog_name = self.prog_var.get()
        if not prog_name:
            return
        prog_dir = self._get_prog_dir(prog_name)
        os.makedirs(prog_dir, exist_ok=True)
        if os.name == "nt":
            os.startfile(prog_dir)

    def install_or_update(self, is_update: bool = False):
        prog_name = self.prog_var.get()
        scripts = self.catalog.get(prog_name, [])
        if not prog_name or not scripts:
            self._set_status("Wybierz poprawny program i wersję.", is_error=True)
            return

        idx = self.ver_combo.current()
        if idx < 0 or idx >= len(scripts):
            idx = 0

        selected_file = scripts[idx]
        download_url = selected_file["download_url"]
        remote_name = selected_file["name"]
        repo_path = selected_file["path"]

        self._save_program_prefs()
        action_word = "Aktualizowanie" if is_update else "Instalowanie"
        self._set_status(f"{action_word} {prog_name} ({remote_name})...")

        try:
            req = urllib.request.Request(download_url, headers={"User-Agent": "InfoLight-Installer/3.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                code_bytes = resp.read()

            prog_dir = self._get_prog_dir(prog_name)
            os.makedirs(prog_dir, exist_ok=True)

            # Usuń poprzednie pliki .py / .pyw w katalogu programu
            for old_fn in os.listdir(prog_dir):
                if old_fn.lower().endswith((".py", ".pyw")):
                    try:
                        os.remove(os.path.join(prog_dir, old_fn))
                    except Exception:
                        pass

            ext = os.path.splitext(remote_name)[1].lower()
            target_script = os.path.join(prog_dir, f"{prog_name}{ext}")
            with open(target_script, "wb") as f:
                f.write(code_bytes)

            if prog_name.lower() == "notebook":
                self._download_notebook_icon()
                self.set_notebook_as_default(silent=True)

            is_gui = ext == ".pyw"
            want_desktop = bool(self.shortcut_var.get())
            locs = self._create_shortcuts(prog_name, target_script, is_gui, create_desktop=want_desktop)

            commit_time = self._get_commit_time_for_file(repo_path)
            done_word = "Zaktualizowano" if is_update else "Zainstalowano"
            locs_str = ", ".join(locs) if locs else "brak skrótów"
            self._set_status(f"{done_word} {prog_name} ({remote_name} | {commit_time}). Skróty: {locs_str}.")
        except Exception as e:
            self._set_status(f"Błąd podczas instalacji: {e}", is_error=True)

    def open_program(self):
        prog_name = self.prog_var.get()
        if not prog_name:
            return
        script_path = self._get_installed_script(prog_name)
        if not script_path:
            self._set_status(f"Program {prog_name} nie jest zainstalowany.", is_error=True)
            return

        self._save_program_prefs()
        py_exe, pyw_exe = self._get_python_executables()
        is_gui = script_path.lower().endswith(".pyw")
        exe = pyw_exe if is_gui else py_exe

        args_str = self.args_var.get().strip()
        cmd = [exe, script_path]
        if args_str:
            cmd.extend(args_str.split())

        env = os.environ.copy()
        env["INFOLIGHT_ARGS"] = args_str

        try:
            subprocess.Popen(cmd, cwd=os.path.dirname(script_path), env=env)
            self._set_status(f"Uruchomiono {prog_name}.")
        except Exception as e:
            self._set_status(f"Błąd uruchamiania: {e}", is_error=True)

    def uninstall_program(self):
        prog_name = self.prog_var.get()
        if not prog_name:
            return

        if not messagebox.askyesno("Odinstaluj", f"Czy na pewno usunąć program {prog_name} oraz jego skróty?"):
            return

        prog_dir = self._get_prog_dir(prog_name)
        if os.path.isdir(prog_dir):
            try:
                shutil.rmtree(prog_dir)
            except Exception as e:
                self._set_status(f"Nie udało się usunąć folderu: {e}", is_error=True)
                return

        shortcut_name = f"InfoLight {prog_name}.lnk"
        possible_shortcut_dirs = [
            self._get_desktop_dir(),
            os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        ]
        for folder in possible_shortcut_dirs:
            lnk = os.path.join(folder, shortcut_name)
            if os.path.exists(lnk):
                try:
                    os.remove(lnk)
                except Exception:
                    pass

        self._set_status(f"Odinstalowano {prog_name} i usunięto skróty.")

    def set_notebook_as_default(self, silent: bool = False):
        if winreg is None:
            if not silent:
                self._set_status("Rejestr Windows niedostępny na tym systemie.", is_error=True)
            return

        script_path = self._get_installed_script("Notebook")
        if not script_path:
            if not silent:
                self._set_status("Najpierw zainstaluj InfoLight Notebook.", is_error=True)
            return

        ico_path = self._download_notebook_icon()
        _, pyw_exe = self._get_python_executables()
        prog_id = "InfoLight.Notebook.1"
        extensions = [".il_doc", ".il_odt", ".il_note", ".txt"]

        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{prog_id}") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Dokument InfoLight Notebook")
            if ico_path and os.path.exists(ico_path):
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{prog_id}\\DefaultIcon") as k:
                    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{ico_path}",0')
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{prog_id}\\shell\\open\\command") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{pyw_exe}" "{script_path}" "%1"')

            for ext in extensions:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"Software\\Classes\\{ext}") as k:
                    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, prog_id)

            if not silent:
                self._set_status("Zarejestrowano InfoLight Notebook dla: .il_doc, .il_odt, .il_note, .txt.")
        except Exception as e:
            if not silent:
                self._set_status(f"Błąd zapisu w rejestrze: {e}", is_error=True)


if __name__ == "__main__":
    root = tk.Tk()
    app = InfoLightInstallerApp(root)
    root.mainloop()
