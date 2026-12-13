import os
import tkinter as tk
from tkinter import filedialog, messagebox


class InfoLightNotebookLite:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.current_file = None
        self.root.geometry("820x560")
        self._update_title()

        self._build_menu()
        self._build_editor()
        self._bind_shortcuts()

    def _update_title(self):
        name = os.path.basename(self.current_file) if self.current_file else "Nowy dokument"
        star = "*" if hasattr(self, "text") and self.text.edit_modified() else ""
        self.root.title(f"{star}{name} - InfoLight Notebook Lite")

    def _build_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Nowy", accelerator="Ctrl+N", command=self.new_file)
        file_menu.add_command(label="Otwórz...", accelerator="Ctrl+O", command=self.open_file)
        file_menu.add_command(label="Zapisz", accelerator="Ctrl+S", command=self.save_file)
        file_menu.add_command(label="Zapisz jako...", accelerator="Ctrl+Shift+S", command=self.save_file_as)
        file_menu.add_separator()
        file_menu.add_command(label="Zakończ", command=self.on_exit)
        menubar.add_cascade(label="Plik", menu=file_menu)
        self.root.config(menu=menubar)

    def _build_editor(self):
        frame = tk.Frame(self.root)
        frame.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(frame)
        scrollbar.pack(side="right", fill="y")

        self.text = tk.Text(
            frame,
            wrap="word",
            undo=True,
            font=("Segoe UI", 11),
            padx=12,
            pady=10,
            yscrollcommand=scrollbar.set,
        )
        self.text.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.text.yview)

        self.text.bind("<<Modified>>", self._on_modified)
        self.text.focus_set()

    def _bind_shortcuts(self):
        self.root.bind("<Control-n>", lambda e: self.new_file())
        self.root.bind("<Control-o>", lambda e: self.open_file())
        self.root.bind("<Control-s>", lambda e: self.save_file())
        self.root.bind("<Control-S>", lambda e: self.save_file_as())
        self.root.protocol("WM_DELETE_WINDOW", self.on_exit)

    def _on_modified(self, event=None):
        self._update_title()

    def _confirm_discard(self) -> bool:
        if not self.text.edit_modified():
            return True
        ans = messagebox.askyesnocancel(
            "Niezapisane zmiany",
            "Dokument został zmodyfikowany. Czy zapisać zmiany przed kontynuowaniem?",
        )
        if ans is None:
            return False
        if ans is True:
            return self.save_file()
        return True

    def new_file(self):
        if not self._confirm_discard():
            return
        self.text.delete("1.0", "end")
        self.current_file = None
        self.text.edit_modified(False)
        self._update_title()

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
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.text.delete("1.0", "end")
            self.text.insert("1.0", content)
            self.current_file = path
            self.text.edit_modified(False)
            self._update_title()
        except Exception as e:
            messagebox.showerror("Błąd odczytu", f"Nie udało się otworzyć pliku:\n{e}")

    def save_file(self) -> bool:
        if not self.current_file:
            return self.save_file_as()
        try:
            content = self.text.get("1.0", "end-1c")
            with open(self.current_file, "w", encoding="utf-8") as f:
                f.write(content)
            self.text.edit_modified(False)
            self._update_title()
            return True
        except Exception as e:
            messagebox.showerror("Błąd zapisu", f"Nie udało się zapisać pliku:\n{e}")
            return False

    def save_file_as(self) -> bool:
        path = filedialog.asksaveasfilename(
            title="Zapisz dokument jako",
            defaultextension=".il_doc",
            filetypes=[
                ("Dokument InfoLight (*.il_doc)", "*.il_doc"),
                ("Dokument tekstowy InfoLight (*.il_odt)", "*.il_odt"),
                ("Notatka InfoLight (*.il_note)", "*.il_note"),
                ("Plik tekstowy (*.txt)", "*.txt"),
                ("Wszystkie pliki", "*.*"),
            ],
        )
        if not path:
            return False
        self.current_file = path
        return self.save_file()

    def on_exit(self):
        if self._confirm_discard():
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = InfoLightNotebookLite(root)
    root.mainloop()
