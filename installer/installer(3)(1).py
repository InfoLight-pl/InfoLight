import os
import re
import sys
import json
import urllib.request
import urllib.error
import subprocess
import shutil
import tkinter as tk
from tkinter import ttk, messagebox

if os.name == "nt":
    import winreg

GITHUB_USER = "InfoLight-pl"
GITHUB_REPO = "InfoLight"
GITHUB_BRANCH = "main"

APPDATA_DIR = os.getenv("APPDATA") or os.path.expanduser("~")
BASE_DIR = os.path.join(APPDATA_DIR, "InfoLight")
SETTINGS_FILE = os.path.join(BASE_DIR, "installer_settings.json")

DEFAULT_PROGRAMS = ["Notebook", "SpeedNotes"]


def parse_version_key(filename):
    name_no_ext = os.path.splitext(filename)[0]
    m = re.search(r"v(B?)(\d+(?:\.\d+)*)", name_no_ext, re.IGNORECASE)
    if not m:
        return (0, 0, (), name_no_ext.lower())
    is_beta = m.group(1).upper() == "B"
    nums = tuple(int(x) for x in m.group(2).split("."))
    # Stabilna (1) wyżej niż Beta (0) dla tego samego numeru wersji
    stability = 0 if is_beta else 1
    return (1, stability, nums, name_no_ext.lower())


def extract_version_label(filename):
    name_no_ext = os.path.splitext(filename)[0]
    m = re.search(r"(vB?\d+(?:\.\d+)*)", name_no_ext, re.IGNORECASE)
    return m.group(1) if m else name_no_ext


def fetch_json(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "InfoLight-Installer/2.0",
            "Accept": "application/vnd.github.v3+json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_commit_time_for_file(repo_path):
    api_url = (
        f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/commits"
        f"?path={urllib.request.quote(repo_path)}&sha={GITHUB_BRANCH}&per_page=1"
    )
    try:
        commits = fetch_json(api_url)
        if commits and isinstance(commits, list):
            iso_str = commits[0]["commit"]["committer"]["date"]
            # Format ISO np. 2026-12-10T11:30:00Z -> czytelny czas
            clean = iso_str.replace("T", " ").replace("Z", " UTC")
            return clean
    except Exception:
        pass
    return "brak daty"


class InfoLightInstallerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("InfoLight Program Manager")
        self.root.geometry("560x138")
        self.root.resizable(False, False)

        self.settings = self._load_settings()
        self.programs_data = {}  # {prog_name: [{"label": ..., "file": ..., "download_url": ..., "is_gui": ...}]}

        self.selected_program = tk.StringVar(value=DEFAULT_PROGRAMS[0])
        self.selected_version = tk.StringVar()
        self.create_shortcut = tk.BooleanVar(value=True)
        self.launch_args = tk.StringVar()

        self._build_compact_ui()
        self._load_program_prefs()
        self.refresh_github_catalog()

    def _load_settings(self):
        os.makedirs(BASE_DIR, exist_ok=True)
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {"programs": {}}

    def _save_settings(self):
        try:
            os.makedirs(BASE_DIR, exist_ok=True)
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _build_compact_ui(self):
        pad = {"padx": 6, "pady": 4}

        # Linia 1: Program + Wersja + Odśwież
        row1 = tk.Frame(self.root)
        row1.pack(fill=tk.X, **pad)

        tk.Label(row1, text="Program:").pack(side=tk.LEFT)
        self.cb_program = ttk.Combobox(
            row1,
            textvariable=self.selected_program,
            values=DEFAULT_PROGRAMS,
            state="readonly",
            width=15,
        )
        self.cb_program.pack(side=tk.LEFT, padx=(4, 10))
        self.cb_program.bind("<<ComboboxSelected>>", self._on_program_changed)

        tk.Label(row1, text="Wersja:").pack(side=tk.LEFT)
        self.cb_version = ttk.Combobox(
            row1,
            textvariable=self.selected_version,
            state="readonly",
            width=33,
        )
        self.cb_version.pack(side=tk.LEFT, padx=(4, 4), fill=tk.X, expand=True)

        btn_reload = ttk.Button(row1, text="↻", width=3, command=self.refresh_github_catalog)
        btn_reload.pack(side=tk.RIGHT)

        # Linia 2: Skrót na pulpit + Argumenty + Przycisk Domyślny (dla Notebook)
        row2 = tk.Frame(self.root)
        row2.pack(fill=tk.X, **pad)

        self.chk_shortcut = tk.Checkbutton(
            row2,
            text="Skrót na pulpit",
            variable=self.create_shortcut,
        )
        self.chk_shortcut.pack(side=tk.LEFT)

        tk.Label(row2, text="Arg:").pack(side=tk.LEFT, padx=(8, 2))
        self.ent_args = ttk.Entry(row2, textvariable=self.launch_args)
        self.ent_args.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

        self.btn_default = ttk.Button(
            row2,
            text="Domyślny",
            width=10,
            command=self.set_notebook_as_default,
        )
        self.btn_default.pack(side=tk.RIGHT)

        # Linia 3: Przyciski akcji + pasek statusu
        row3 = tk.Frame(self.root)
        row3.pack(fill=tk.X, **pad)

        self.btn_open = ttk.Button(row3, text="Otwórz", width=11, command=self.open_program)
        self.btn_open.pack(side=tk.LEFT, padx=(0, 4))

        self.btn_install = ttk.Button(row3, text="Zainstaluj", width=11, command=lambda: self.install_or_update(is_update=False))
        self.btn_install.pack(side=tk.LEFT, padx=4)

        self.btn_update = ttk.Button(row3, text="Aktualizuj", width=11, command=lambda: self.install_or_update(is_update=True))
        self.btn_update.pack(side=tk.LEFT, padx=4)

        self.btn_uninstall = ttk.Button(row3, text="Odinstaluj", width=11, command=self.uninstall_program)
        self.btn_uninstall.pack(side=tk.LEFT, padx=4)

        self.lbl_status = tk.Label(self.root, text="Gotowy.", anchor="w", fg="#333333", padx=8)
        self.lbl_status.pack(fill=tk.X, side=tk.BOTTOM, pady=(0, 3))

    def _set_status(self, msg, is_error=False):
        self.lbl_status.config(text=msg, fg="#B91C1C" if is_error else "#15803D")
        self.root.update_idletasks()

    def _get_prog_dir(self, prog_name):
        return os.path.join(BASE_DIR, prog_name)

    def _get_installed_script(self, prog_name):
        pdir = self._get_prog_dir(prog_name)
        for ext in (".pyw", ".py"):
            candidate = os.path.join(pdir, f"{prog_name.lower()}{ext}")
            if os.path.exists(candidate):
                return candidate
        return None

    def _load_program_prefs(self):
        prog = self.selected_program.get()
        prefs = self.settings.get("programs", {}).get(prog, {})
        self.launch_args.set(prefs.get("args", ""))
        self.create_shortcut.set(prefs.get("shortcut", True))
        if prog.lower() == "notebook":
            self.btn_default.pack(side=tk.RIGHT)
        else:
            self.btn_default.pack_forget()

    def _save_program_prefs(self):
        prog = self.selected_program.get()
        self.settings.setdefault("programs", {})[prog] = {
            "args": self.launch_args.get().strip(),
            "shortcut": self.create_shortcut.get(),
        }
        self._save_settings()

    def _on_program_changed(self, event=None):
        self._load_program_prefs()
        self._update_versions_dropdown()

    def refresh_github_catalog(self):
        self._set_status("Pobieranie listy z GitHub...")
        self.programs_data = {}

        root_api = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/contents?ref={GITHUB_BRANCH}"
        detected_folders = set(DEFAULT_PROGRAMS)

        try:
            items = fetch_json(root_api)
            if isinstance(items, list):
                for it in items:
                    if it.get("type") == "dir":
                        detected_folders.add(it["name"])
        except urllib.error.HTTPError as e:
            self._set_status(f"Błąd GitHub: HTTP {e.code} ({e.reason})", is_error=True)
            self._update_versions_dropdown()
            return
        except Exception as e:
            self._set_status(f"Błąd sieci: {e}", is_error=True)
            self._update_versions_dropdown()
            return

        sorted_progs = sorted(detected_folders, key=lambda x: (x not in DEFAULT_PROGRAMS, x.lower()))
        self.cb_program["values"] = sorted_progs
        if self.selected_program.get() not in sorted_progs and sorted_progs:
            self.selected_program.set(sorted_progs[0])

        for prog in sorted_progs:
            folder_api = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/contents/{urllib.request.quote(prog)}?ref={GITHUB_BRANCH}"
            versions = []
            try:
                files = fetch_json(folder_api)
                if isinstance(files, list):
                    for f in files:
                        fname = f.get("name", "")
                        if f.get("type") == "file" and (fname.endswith(".py") or fname.endswith(".pyw")):
                            repo_path = f"{prog}/{fname}"
                            ctime = get_commit_time_for_file(repo_path)
                            v_label = extract_version_label(fname)
                            versions.append({
                                "display": f"{v_label}  ({ctime})",
                                "file": fname,
                                "download_url": f.get("download_url"),
                                "is_gui": fname.lower().endswith(".pyw") or prog.lower() == "notebook",
                                "sort_key": parse_version_key(fname),
                            })
                versions.sort(key=lambda x: x["sort_key"], reverse=True)
                self.programs_data[prog] = versions
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    self.programs_data[prog] = None  # Folder nie istnieje na GitHub
                else:
                    self.programs_data[prog] = []
            except Exception:
                self.programs_data[prog] = []

        self._load_program_prefs()
        self._update_versions_dropdown()

    def _update_versions_dropdown(self):
        prog = self.selected_program.get()
        versions = self.programs_data.get(prog)

        if versions is None:
            self.cb_version["values"] = []
            self.selected_version.set("")
            self.btn_install.config(state=tk.DISABLED)
            self.btn_update.config(state=tk.DISABLED)
            self._set_status(f"⚠ Folder '{prog}' nie istnieje na GitHub", is_error=True)
        elif len(versions) == 0:
            self.cb_version["values"] = []
            self.selected_version.set("")
            self.btn_install.config(state=tk.DISABLED)
            self.btn_update.config(state=tk.DISABLED)
            self._set_status(f"⚠ Brak plików wersji w folderze '{prog}'", is_error=True)
        else:
            displays = [v["display"] for v in versions]
            self.cb_version["values"] = displays
            self.selected_version.set(displays[0])
            self.btn_install.config(state=tk.NORMAL)
            self.btn_update.config(state=tk.NORMAL)
            inst = self._get_installed_script(prog)
            st = "Zainstalowany" if inst else "Niezainstalowany"
            self._set_status(f"{prog}: {st} | Dostępnych wersji: {len(versions)}")

    def _get_python_executables(self):
        py_exe = sys.executable
        py_dir = os.path.dirname(py_exe)
        pythonw = os.path.join(py_dir, "pythonw.exe")
        python_con = os.path.join(py_dir, "python.exe")
        if not os.path.exists(pythonw):
            pythonw = py_exe
        if not os.path.exists(python_con):
            python_con = py_exe
        return python_con, pythonw

    def _create_launcher_bat(self, prog_name, script_path, is_gui):
        """Tworzy prawdziwy plik wykonywalny .bat w folderze programu (Windows akceptuje go jako domyślną aplikację!)."""
        pdir = self._get_prog_dir(prog_name)
        bat_path = os.path.join(pdir, f"{prog_name}.bat")
        python_con, pythonw = self._get_python_executables()
        runner = pythonw if is_gui else python_con

        if is_gui:
            bat_content = (
                "@echo off\r\n"
                f'start "" "{runner}" "{script_path}" %*\r\n'
            )
        else:
            bat_content = (
                "@echo off\r\n"
                f'"{runner}" "{script_path}" %*\r\n'
            )

        with open(bat_path, "w", encoding="utf-8") as f:
            f.write(bat_content)
        return bat_path

    def _download_icon_if_exists(self, prog_name):
        pdir = self._get_prog_dir(prog_name)
        icon_url = f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}/{GITHUB_BRANCH}/{urllib.request.quote(prog_name)}/icon.ico"
        dest_ico = os.path.join(pdir, "icon.ico")
        try:
            req = urllib.request.Request(icon_url, headers={"User-Agent": "InfoLight-Installer"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = resp.read()
            if data and len(data) > 20:
                with open(dest_ico, "wb") as f:
                    f.write(data)
                return dest_ico
        except Exception:
            pass
        return dest_ico if os.path.exists(dest_ico) else None

    def _create_desktop_shortcut(self, prog_name, script_path, is_gui):
        if os.name != "nt":
            return
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.exists(desktop):
            return

        pdir = self._get_prog_dir(prog_name)
        lnk_path = os.path.join(desktop, f"{prog_name}.lnk")
        python_con, pythonw = self._get_python_executables()
        target_exe = pythonw if is_gui else python_con
        args_user = self.launch_args.get().strip()

        full_args = f'"{script_path}"'
        if args_user:
            full_args += f" {args_user}"

        ico_path = os.path.join(pdir, "icon.ico")
        icon_line = f'$Shortcut.IconLocation = "{ico_path},0"' if os.path.exists(ico_path) else ""

        ps = f"""
        $WshShell = New-Object -ComObject WScript.Shell
        $Shortcut = $WshShell.CreateShortcut("{lnk_path}")
        $Shortcut.TargetPath = "{target_exe}"
        $Shortcut.Arguments = '{full_args}'
        $Shortcut.WorkingDirectory = "{pdir}"
        {icon_line}
        $Shortcut.Save()
        """
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True)
        except Exception:
            pass

    def install_or_update(self, is_update=False):
        prog = self.selected_program.get()
        disp = self.selected_version.get()
        versions = self.programs_data.get(prog) or []
        chosen = next((v for v in versions if v["display"] == disp), None)

        if not chosen:
            messagebox.showwarning("InfoLight", "Wybierz poprawną wersję z listy.")
            return

        self._save_program_prefs()
        pdir = self._get_prog_dir(prog)
        os.makedirs(pdir, exist_ok=True)

        is_gui = chosen["is_gui"]
        ext = ".pyw" if is_gui else ".py"
        dest_script = os.path.join(pdir, f"{prog.lower()}{ext}")

        # Usuń stary plik o przeciwnym rozszerzeniu (.py vs .pyw), żeby nie było duplikatów
        other_ext = ".py" if is_gui else ".pyw"
        other_script = os.path.join(pdir, f"{prog.lower()}{other_ext}")
        if os.path.exists(other_script):
            try:
                os.remove(other_script)
            except OSError:
                pass

        try:
            self._set_status(f"Pobieranie {chosen['file']}...")
            req = urllib.request.Request(chosen["download_url"], headers={"User-Agent": "InfoLight-Installer"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                code_text = resp.read().decode("utf-8")

            with open(dest_script, "w", encoding="utf-8") as f:
                f.write(code_text)

            self._download_icon_if_exists(prog)
            self._create_launcher_bat(prog, dest_script, is_gui)

            if self.create_shortcut.get():
                self._create_desktop_shortcut(prog, dest_script, is_gui)

            akcja_txt = "Zaktualizowano" if is_update else "Zainstalowano"
            self._set_status(f"✔ {akcja_txt} {prog} ({extract_version_label(chosen['file'])})")
        except Exception as e:
            self._set_status(f"Błąd pobierania: {e}", is_error=True)
            messagebox.showerror("InfoLight", f"Nie udało się pobrać pliku:\n{e}")

    def open_program(self):
        prog = self.selected_program.get()
        script_path = self._get_installed_script(prog)
        if not script_path:
            messagebox.showinfo("InfoLight", f"Program '{prog}' nie jest jeszcze zainstalowany. Kliknij 'Zainstaluj'.")
            return

        self._save_program_prefs()
        pdir = self._get_prog_dir(prog)
        is_gui = script_path.lower().endswith(".pyw")
        python_con, pythonw = self._get_python_executables()
        exe = pythonw if is_gui else python_con

        env = os.environ.copy()
        args_str = self.launch_args.get().strip()
        if args_str:
            env["INFOLIGHT_ARGS"] = args_str

        cmd = [exe, script_path]
        if args_str:
            cmd.append(args_str)

        try:
            if os.name == "nt":
                flags = subprocess.DETACHED_PROCESS if is_gui else subprocess.CREATE_NEW_CONSOLE
                subprocess.Popen(cmd, cwd=pdir, env=env, creationflags=flags)
            else:
                subprocess.Popen(cmd, cwd=pdir, env=env)
            self._set_status(f"Uruchomiono {prog}.")
        except Exception as e:
            messagebox.showerror("InfoLight", f"Błąd uruchamiania:\n{e}")

    def uninstall_program(self):
        prog = self.selected_program.get()
        pdir = self._get_prog_dir(prog)
        if not os.path.exists(pdir):
            messagebox.showinfo("InfoLight", f"Folder programu '{prog}' nie istnieje.")
            return

        if not messagebox.askyesno("Odinstaluj", f"Czy na pewno usunąć cały folder programu:\n{pdir}?"):
            return

        try:
            shutil.rmtree(pdir)
            desktop = os.path.join(os.path.expanduser("~"), "Desktop")
            lnk_path = os.path.join(desktop, f"{prog}.lnk")
            if os.path.exists(lnk_path):
                os.remove(lnk_path)
            self._set_status(f"Odinstalowano {prog} i usunięto folder.")
        except Exception as e:
            messagebox.showerror("InfoLight", f"Nie udało się usunąć folderu:\n{e}")

    def set_notebook_as_default(self):
        if os.name != "nt":
            messagebox.showinfo("InfoLight", "Rejestracja domyślnego programu działa tylko w systemie Windows.")
            return

        script_path = self._get_installed_script("Notebook")
        if not script_path:
            messagebox.showwarning("InfoLight", "Najpierw zainstaluj program Notebook.")
            return

        pdir = self._get_prog_dir("Notebook")
        # Windows wymaga pliku wykonywalnego (.exe / .bat / .cmd) jako celu w rejestrze skojarzeń,
        # wskazanie samego skryptu .pyw powoduje komunikat „Ta aplikacja nie będzie działała na Twoim komputerze”!
        bat_path = self._create_launcher_bat("Notebook", script_path, is_gui=True)
        ico_path = os.path.join(pdir, "icon.ico")
        prog_id = "InfoLight.Notebook.1"

        try:
            # 1. Rejestracja ProgID dla InfoLight Notebook
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Dokument InfoLight Notebook")
                winreg.SetValueEx(k, "FriendlyTypeName", 0, winreg.REG_SZ, "Dokument InfoLight Notebook")

            if os.path.exists(ico_path):
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}\DefaultIcon") as k:
                    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{ico_path}",0')

            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}\shell\open") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Otwórz w InfoLight Notebook")

            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}\shell\open\command") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{bat_path}" "%1"')

            # 2. Rejestracja aplikacji w RegisteredApplications / Applications (żeby Windows nie blokował w menu 'Otwórz za pomocą')
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\Applications\Notebook.bat") as k:
                winreg.SetValueEx(k, "FriendlyAppName", 0, winreg.REG_SZ, "InfoLight Notebook")
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\Applications\Notebook.bat\shell\open\command") as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{bat_path}" "%1"')

            # 3. Powiązanie rozszerzeń .il_note, .il_doc oraz .txt
            for ext in (".il_note", ".il_doc", ".txt"):
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}") as k:
                    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, prog_id)
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{ext}\OpenWithProgids") as k:
                    winreg.SetValueEx(k, prog_id, 0, winreg.REG_NONE, b"")

            # Odświeżenie ikon w Eksploratorze Windows
            try:
                import ctypes
                ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
            except Exception:
                pass

            self._set_status("✔ Ustawiono Notebook jako domyślny (.il_note, .il_doc, .txt)")
            messagebox.showinfo(
                "InfoLight Notebook",
                "Zarejestrowano InfoLight Notebook jako domyślny edytor dla:\n"
                "• .il_note\n• .il_doc\n• .txt\n\n"
                "Wskazówka: Dla plików .txt w Windows 10/11, jeśli system nadal otwiera stary Notatnik,\n"
                "kliknij prawym przyciskiem na dowolny plik .txt -> Otwórz za pomocą -> Wybierz inną aplikację -> InfoLight Notebook -> Zawsze.",
            )
        except Exception as e:
            self._set_status(f"Błąd rejestru: {e}", is_error=True)
            messagebox.showerror("InfoLight", f"Nie udało się zapisać skojarzeń w rejestrze:\n{e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = InfoLightInstallerApp(root)
    root.mainloop()
