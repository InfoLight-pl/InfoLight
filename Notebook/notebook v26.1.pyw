import os
import sys
import datetime
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, font

class ClassicNotebook:
    def __init__(self, root, initial_file=None):
        self.root = root
        self.current_file = None
        self.raw_bytes = b""
        self.text_changed = False
        self.word_wrap = True
        self.status_bar_visible = True
        self.hex_mode = False
        self.font_family = "Consolas"
        self.font_size = 11
        self.current_encoding = "UTF-8"

        self.root.geometry("850x580")
        self.update_title()

        self.custom_font = font.Font(family=self.font_family, size=self.font_size)

        # Główny obszar tekstowy + paski przewijania
        self.text_frame = tk.Frame(self.root)
        self.text_frame.pack(fill=tk.BOTH, expand=True)

        self.v_scroll = tk.Scrollbar(self.text_frame, orient=tk.VERTICAL)
        self.v_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.h_scroll = tk.Scrollbar(self.text_frame, orient=tk.HORIZONTAL)

        self.text_area = tk.Text(
            self.text_frame,
            wrap=tk.WORD,
            font=self.custom_font,
            undo=True,
            maxundo=-1,
            yscrollcommand=self.v_scroll.set,
            xscrollcommand=self.h_scroll.set,
            borderwidth=0,
            padx=6,
            pady=6
        )
        self.text_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.v_scroll.config(command=self.text_area.yview)
        self.h_scroll.config(command=self.text_area.xview)

        # Pasek stanu na dole (klasyczny styl Windows 10)
        self.status_bar = tk.Label(
            self.root,
            text="Ln 1, Kol 1   |   100%   |   Windows (CRLF)   |   UTF-8",
            anchor=tk.E,
            relief=tk.SUNKEN,
            bd=1,
            padx=10,
            pady=2,
            font=("Segoe UI", 9)
        )
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        self.create_menu()
        self.bind_events()

        if initial_file and os.path.isfile(initial_file):
            self.load_file_from_path(initial_file)

    def create_menu(self):
        self.menu_bar = tk.Menu(self.root)

        # Plik
        file_menu = tk.Menu(self.menu_bar, tearoff=0)
        file_menu.add_command(label="Nowy", accelerator="Ctrl+N", command=self.new_file)
        file_menu.add_command(label="Otwórz...", accelerator="Ctrl+O", command=self.open_file)
        file_menu.add_command(label="Zapisz", accelerator="Ctrl+S", command=self.save_file)
        file_menu.add_command(label="Zapisz jako...", accelerator="Ctrl+Shift+S", command=self.save_as_file)
        file_menu.add_separator()
        file_menu.add_command(label="Zakończ", command=self.exit_app)
        self.menu_bar.add_cascade(label="Plik", menu=file_menu)

        # Edycja
        edit_menu = tk.Menu(self.menu_bar, tearoff=0)
        edit_menu.add_command(label="Cofnij", accelerator="Ctrl+Z", command=lambda: self.text_area.event_generate("<<Undo>>"))
        edit_menu.add_separator()
        edit_menu.add_command(label="Wytnij", accelerator="Ctrl+X", command=lambda: self.text_area.event_generate("<<Cut>>"))
        edit_menu.add_command(label="Kopiuj", accelerator="Ctrl+C", command=lambda: self.text_area.event_generate("<<Copy>>"))
        edit_menu.add_command(label="Wklej", accelerator="Ctrl+V", command=lambda: self.text_area.event_generate("<<Paste>>"))
        edit_menu.add_command(label="Usuń", accelerator="Del", command=self.delete_selection)
        edit_menu.add_separator()
        edit_menu.add_command(label="Znajdź...", accelerator="Ctrl+F", command=self.find_text)
        edit_menu.add_command(label="Zamień...", accelerator="Ctrl+H", command=self.replace_text)
        edit_menu.add_separator()
        edit_menu.add_command(label="Zaznacz wszystko", accelerator="Ctrl+A", command=self.select_all)
        edit_menu.add_command(label="Godzina/Data", accelerator="F5", command=self.insert_datetime)
        self.menu_bar.add_cascade(label="Edycja", menu=edit_menu)

        # Format
        format_menu = tk.Menu(self.menu_bar, tearoff=0)
        self.wrap_var = tk.BooleanVar(value=True)
        format_menu.add_checkbutton(label="Zawijanie wierszy", variable=self.wrap_var, command=self.toggle_word_wrap)
        format_menu.add_command(label="Czcionka...", command=self.choose_font)
        self.menu_bar.add_cascade(label="Format", menu=format_menu)

        # Widok
        view_menu = tk.Menu(self.menu_bar, tearoff=0)
        zoom_menu = tk.Menu(view_menu, tearoff=0)
        zoom_menu.add_command(label="Powiększ", accelerator="Ctrl++", command=self.zoom_in)
        zoom_menu.add_command(label="Pomniejsz", accelerator="Ctrl+-", command=self.zoom_out)
        zoom_menu.add_command(label="Przywróć powiększenie domyślne", accelerator="Ctrl+0", command=self.zoom_reset)
        view_menu.add_cascade(label="Powiększenie", menu=zoom_menu)

        self.hex_var = tk.BooleanVar(value=False)
        view_menu.add_checkbutton(label="Podgląd szesnastkowy (HEX)", accelerator="Ctrl+E", variable=self.hex_var, command=self.toggle_hex_mode)

        self.status_var = tk.BooleanVar(value=True)
        view_menu.add_checkbutton(label="Pasek stanu", variable=self.status_var, command=self.toggle_status_bar)
        self.menu_bar.add_cascade(label="Widok", menu=view_menu)

        # Pomoc
        help_menu = tk.Menu(self.menu_bar, tearoff=0)
        help_menu.add_command(label="Notebook — informacje", command=self.show_about)
        self.menu_bar.add_cascade(label="Pomoc", menu=help_menu)

        self.root.config(menu=self.menu_bar)

    def bind_events(self):
        self.text_area.bind("<<Modified>>", self.on_text_modified)
        self.text_area.bind("<KeyRelease>", self.update_status_bar)
        self.text_area.bind("<ButtonRelease-1>", self.update_status_bar)

        self.root.bind("<Control-n>", lambda e: self.new_file())
        self.root.bind("<Control-o>", lambda e: self.open_file())
        self.root.bind("<Control-s>", lambda e: self.save_file())
        self.root.bind("<Control-S>", lambda e: self.save_as_file())
        self.root.bind("<Control-f>", lambda e: self.find_text())
        self.root.bind("<Control-h>", lambda e: self.replace_text())
        self.root.bind("<Control-a>", lambda e: self.select_all())
        self.root.bind("<Control-e>", lambda e: self.toggle_hex_shortcut())
        self.root.bind("<F5>", lambda e: self.insert_datetime())
        self.root.bind("<Control-plus>", lambda e: self.zoom_in())
        self.root.bind("<Control-equal>", lambda e: self.zoom_in())
        self.root.bind("<Control-minus>", lambda e: self.zoom_out())
        self.root.bind("<Control-0>", lambda e: self.zoom_reset())

        self.root.protocol("WM_DELETE_WINDOW", self.exit_app)

    def update_title(self):
        name = os.path.basename(self.current_file) if self.current_file else "Bez tytułu"
        prefix = "*" if self.text_changed else ""
        mode_tag = " [HEX]" if self.hex_mode else ""
        self.root.title(f"{prefix}{name}{mode_tag} — Notebook")

    def on_text_modified(self, event=None):
        if self.hex_mode:
            self.text_area.edit_modified(False)
            return
        if self.text_area.edit_modified():
            self.text_changed = True
            self.update_title()
            self.text_area.edit_modified(False)
        self.update_status_bar()

    def update_status_bar(self, event=None):
        if not self.status_bar_visible:
            return
        cursor_pos = self.text_area.index(tk.INSERT)
        line, col = cursor_pos.split(".")
        zoom_pct = int((self.font_size / 11) * 100)
        enc_label = "HEX (tylko odczyt)" if self.hex_mode else self.current_encoding
        self.status_bar.config(
            text=f"Ln {line}, Kol {int(col) + 1}   |   {zoom_pct}%   |   Windows (CRLF)   |   {enc_label}"
        )

    def check_unsaved_changes(self):
        if not self.text_changed or self.hex_mode:
            return True
        name = os.path.basename(self.current_file) if self.current_file else "Bez tytułu"
        ans = messagebox.askyesnocancel("Notebook", f"Czy chcesz zapisać zmiany w pliku {name}?")
        if ans is True:
            return self.save_file()
        elif ans is False:
            return True
        return False

    def new_file(self):
        if not self.check_unsaved_changes():
            return
        if self.hex_mode:
            self.hex_var.set(False)
            self.hex_mode = False
            self.text_area.config(state=tk.NORMAL)
        self.text_area.delete(1.0, tk.END)
        self.current_file = None
        self.raw_bytes = b""
        self.current_encoding = "UTF-8"
        self.text_changed = False
        self.text_area.edit_modified(False)
        self.update_title()
        self.update_status_bar()

    def decode_bytes(self, raw):
        if raw.startswith(b"\xef\xbb\xbf"):
            return raw[3:].decode("utf-8", errors="replace"), "UTF-8-BOM"
        if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            return raw.decode("utf-16", errors="replace"), "UTF-16"

        try:
            return raw.decode("utf-8"), "UTF-8"
        except UnicodeDecodeError:
            pass

        if b"\x00" in raw[:4096]:
            cleaned = raw.replace(b"\x00", b" ")
            return cleaned.decode("latin-1"), "BINARNY (ANSI)"

        try:
            return raw.decode("cp1250"), "Windows-1250"
        except UnicodeDecodeError:
            return raw.decode("latin-1", errors="replace"), "ANSI"

    def format_hex_dump(self, data):
        lines = []
        # Limit bezpieczeństwa dla bardzo dużych plików binarnych (pierwsze 256 KB w podglądzie HEX)
        max_bytes = 262144
        truncated = len(data) > max_bytes
        view_data = data[:max_bytes]

        for offset in range(0, len(view_data), 16):
            chunk = view_data[offset:offset + 16]
            hex_part = " ".join(f"{b:02X}" for b in chunk)
            ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
            lines.append(f"{offset:08X}  {hex_part:<47}  |{ascii_part}|")

        if truncated:
            lines.append(f"\n--- Wyświetlono pierwsze 256 KB z {len(data)} bajtów ---")
        return "\n".join(lines)

    def load_file_from_path(self, path):
        try:
            with open(path, "rb") as f:
                raw = f.read()

            self.raw_bytes = raw
            self.current_file = path
            content, detected_enc = self.decode_bytes(raw)
            self.current_encoding = detected_enc

            if self.hex_mode:
                display_text = self.format_hex_dump(raw)
                self.text_area.config(state=tk.NORMAL)
                self.text_area.delete(1.0, tk.END)
                self.text_area.insert(1.0, display_text)
                self.text_area.config(state=tk.DISABLED)
            else:
                safe_content = "".join(c if ord(c) <= 0xFFFF else "?" for c in content)
                self.text_area.config(state=tk.NORMAL)
                self.text_area.delete(1.0, tk.END)
                self.text_area.insert(1.0, safe_content)

            self.text_changed = False
            self.text_area.edit_modified(False)
            self.update_title()
            self.update_status_bar()
        except Exception as e:
            messagebox.showerror("Notebook", f"Nie można otworzyć pliku:\n{e}")

    def open_file(self):
        if not self.check_unsaved_changes():
            return
        path = filedialog.askopenfilename(
            filetypes=[
                ("Wszystkie pliki (*.*)", "*.*"),
                ("Dokumenty tekstowe (*.txt)", "*.txt"),
                ("Pliki InfoLight Note (*.il_note)", "*.il_note"),
                ("Skrypty i kod (*.py;*.bat;*.xml;*.json)", "*.py;*.bat;*.xml;*.json")
            ]
        )
        if path:
            self.load_file_from_path(path)

    def toggle_hex_shortcut(self):
        self.hex_var.set(not self.hex_var.get())
        self.toggle_hex_mode()

    def toggle_hex_mode(self):
        want_hex = self.hex_var.get()
        if want_hex == self.hex_mode:
            return

        if want_hex:
            # Zapisz bieżący tekst do raw_bytes, jeśli użytkownik pisał nowy tekst w oknie
            if not self.current_file or self.text_changed:
                self.raw_bytes = self.text_area.get(1.0, "end-1c").encode("utf-8", errors="replace")

            self.hex_mode = True
            hex_text = self.format_hex_dump(self.raw_bytes)
            self.text_area.config(state=tk.NORMAL)
            self.text_area.delete(1.0, tk.END)
            self.text_area.insert(1.0, hex_text)
            self.text_area.config(state=tk.DISABLED)
        else:
            self.hex_mode = False
            self.text_area.config(state=tk.NORMAL)
            content, detected_enc = self.decode_bytes(self.raw_bytes)
            self.current_encoding = detected_enc
            safe_content = "".join(c if ord(c) <= 0xFFFF else "?" for c in content)
            self.text_area.delete(1.0, tk.END)
            self.text_area.insert(1.0, safe_content)
            self.text_area.edit_modified(False)

        self.update_title()
        self.update_status_bar()

    def save_file(self):
        if self.hex_mode:
            messagebox.showinfo("Notebook", "Wyłącz podgląd szesnastkowy (HEX), aby zapisać zmiany w pliku.")
            return False
        if not self.current_file:
            return self.save_as_file()
        try:
            content = self.text_area.get(1.0, "end-1c")
            encoded = content.encode("utf-8")
            with open(self.current_file, "wb") as f:
                f.write(encoded)
            self.raw_bytes = encoded
            self.current_encoding = "UTF-8"
            self.text_changed = False
            self.text_area.edit_modified(False)
            self.update_title()
            self.update_status_bar()
            return True
        except Exception as e:
            messagebox.showerror("Notebook", f"Błąd zapisu:\n{e}")
            return False

    def save_as_file(self):
        if self.hex_mode:
            messagebox.showinfo("Notebook", "Wyłącz podgląd szesnastkowy (HEX), aby zapisać plik.")
            return False
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[
                ("Wszystkie pliki (*.*)", "*.*"),
                ("Dokumenty tekstowe (*.txt)", "*.txt"),
                ("Pliki InfoLight Note (*.il_note)", "*.il_note")
            ]
        )
        if path:
            self.current_file = path
            return self.save_file()
        return False

    def delete_selection(self):
        if self.hex_mode:
            return
        try:
            self.text_area.delete(tk.SEL_FIRST, tk.SEL_LAST)
        except tk.TclError:
            pass

    def select_all(self):
        self.text_area.tag_add(tk.SEL, "1.0", tk.END)
        self.text_area.mark_set(tk.INSERT, "1.0")
        self.text_area.see(tk.INSERT)
        return "break"

    def insert_datetime(self):
        if self.hex_mode:
            return "break"
        now = datetime.datetime.now().strftime("%H:%M %d.%m.%Y")
        self.text_area.insert(tk.INSERT, now)
        return "break"

    def find_text(self):
        query = simpledialog.askstring("Znajdź", "Znajdź tekst:", parent=self.root)
        if not query:
            return
        self.text_area.tag_remove("search", "1.0", tk.END)
        start_pos = "1.0"
        found = False
        while True:
            pos = self.text_area.search(query, start_pos, stopindex=tk.END, nocase=True)
            if not pos:
                break
            end_pos = f"{pos}+{len(query)}c"
            self.text_area.tag_add("search", pos, end_pos)
            start_pos = end_pos
            found = True
        self.text_area.tag_config("search", background="#0078D7", foreground="white")
        if not found:
            messagebox.showinfo("Notebook", f'Nie można odnaleźć "{query}".')

    def replace_text(self):
        if self.hex_mode:
            messagebox.showinfo("Notebook", "Zamiana tekstu jest wyłączona w trybie HEX.")
            return
        find_str = simpledialog.askstring("Zamień", "Znajdź:", parent=self.root)
        if not find_str:
            return
        replace_str = simpledialog.askstring("Zamień", "Zamień na:", parent=self.root)
        if replace_str is None:
            return
        content = self.text_area.get(1.0, "end-1c")
        if find_str in content:
            new_content = content.replace(find_str, replace_str)
            self.text_area.delete(1.0, tk.END)
            self.text_area.insert(1.0, new_content)
        else:
            messagebox.showinfo("Notebook", f'Nie można odnaleźć "{find_str}".')

    def toggle_word_wrap(self):
        self.word_wrap = self.wrap_var.get()
        if self.word_wrap:
            self.text_area.config(wrap=tk.WORD)
            self.h_scroll.pack_forget()
        else:
            self.text_area.config(wrap=tk.NONE)
            self.h_scroll.pack(side=tk.BOTTOM, fill=tk.X)

    def choose_font(self):
        win = tk.Toplevel(self.root)
        win.title("Czcionka")
        win.geometry("320x180")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        tk.Label(win, text="Czcionka:").grid(row=0, column=0, padx=10, pady=10, sticky=tk.W)
        font_var = tk.StringVar(value=self.font_family)
        fonts = ["Consolas", "Courier New", "Lucida Console", "Segoe UI", "Arial"]
        tk.OptionMenu(win, font_var, *fonts).grid(row=0, column=1, padx=10, pady=10, sticky=tk.EW)

        tk.Label(win, text="Rozmiar:").grid(row=1, column=0, padx=10, pady=10, sticky=tk.W)
        size_var = tk.IntVar(value=self.font_size)
        tk.Spinbox(win, from_=8, to=72, textvariable=size_var, width=10).grid(row=1, column=1, padx=10, pady=10, sticky=tk.W)

        def apply():
            self.font_family = font_var.get()
            self.font_size = size_var.get()
            self.custom_font.config(family=self.font_family, size=self.font_size)
            self.update_status_bar()
            win.destroy()

        tk.Button(win, text="OK", width=10, command=apply).grid(row=2, column=1, pady=15, sticky=tk.E, padx=10)

    def zoom_in(self):
        if self.font_size < 72:
            self.font_size += 2
            self.custom_font.config(size=self.font_size)
            self.update_status_bar()

    def zoom_out(self):
        if self.font_size > 6:
            self.font_size -= 2
            self.custom_font.config(size=self.font_size)
            self.update_status_bar()

    def zoom_reset(self):
        self.font_size = 11
        self.custom_font.config(size=self.font_size)
        self.update_status_bar()

    def toggle_status_bar(self):
        self.status_bar_visible = self.status_var.get()
        if self.status_bar_visible:
            self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
            self.update_status_bar()
        else:
            self.status_bar.pack_forget()

    def show_about(self):
        messagebox.showinfo(
            "Notebook — informacje",
            "Notebook (klasyczny styl Windows 10)\nInfoLight Edition\n\n"
            "• Otwiera dowolny plik (tekstowe, .il_note, binarne)\n"
            "• Podgląd szesnastkowy HEX (Widok -> Podgląd szesnastkowy / Ctrl+E)\n"
            "• Obsługa przeciągania pliku na ikonę programu (sys.argv)"
        )

    def exit_app(self):
        if self.check_unsaved_changes():
            self.root.destroy()

if __name__ == "__main__":
    plik_startowy = sys.argv[1] if len(sys.argv) > 1 else None
    root = tk.Tk()
    app = ClassicNotebook(root, initial_file=plik_startowy)
    root.mainloop()

