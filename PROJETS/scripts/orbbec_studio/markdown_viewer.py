"""Fenêtre de lecture des guides Markdown."""
import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from .paths import open_path_in_os
from .theme import BTN_GREY, C_BG_CARD, C_BG_MAIN, C_TEXT, C_TEXT_MUTED, StudioButton


class MarkdownViewerWindow(tk.Toplevel):
    """Fenêtre indépendante (Toplevel) avec rendu Markdown coloré pour les guides .md."""

    def __init__(self, master, md_path: str):
        super().__init__(master)
        self.title(f"Guide — {os.path.basename(md_path)}")
        self.geometry("880x680")
        self.configure(bg=C_BG_MAIN)

        top_bar = tk.Frame(self, bg=C_BG_CARD, pady=8, padx=12)
        top_bar.pack(fill=tk.X)

        tk.Label(
            top_bar,
            text=f"📖 {os.path.basename(md_path)}",
            bg=C_BG_CARD,
            fg=C_TEXT,
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT)

        StudioButton(
            top_bar,
            text="Ouvrir dans l'éditeur externe",
            color=BTN_GREY,
            command=lambda: open_path_in_os(md_path),
        ).pack(side=tk.RIGHT)

        container = tk.Frame(self, bg=C_BG_MAIN, padx=12, pady=10)
        container.pack(fill=tk.BOTH, expand=True)

        scrollbar = ttk.Scrollbar(container)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.text = tk.Text(
            container,
            wrap=tk.WORD,
            bg=C_BG_CARD,
            fg=C_TEXT,
            insertbackground=C_TEXT,
            relief=tk.FLAT,
            padx=16,
            pady=14,
            font=("Segoe UI", 10),
            yscrollcommand=scrollbar.set,
        )
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.text.yview)

        self._configure_tags()
        self._render_markdown(md_path)
        self.text.configure(state=tk.DISABLED)

    def _configure_tags(self):
        self.text.tag_configure("h1", font=("Segoe UI", 16, "bold"), foreground="#60a5fa", spacing1=10, spacing3=6)
        self.text.tag_configure("h2", font=("Segoe UI", 13, "bold"), foreground="#38bdf8", spacing1=10, spacing3=4)
        self.text.tag_configure("h3", font=("Segoe UI", 11, "bold"), foreground="#34d399", spacing1=8, spacing3=3)
        self.text.tag_configure("bold", font=("Segoe UI", 10, "bold"), foreground="#f8fafc")
        self.text.tag_configure(
            "code_inline",
            font=("Consolas", 9, "bold"),
            foreground="#fbbf24",
            background="#283044",
        )
        self.text.tag_configure(
            "code_block",
            font=("Consolas", 9),
            foreground="#a7f3d0",
            background="#0f172a",
            lmargin1=16,
            lmargin2=16,
            rmargin=16,
            spacing1=2,
            spacing3=2,
        )
        self.text.tag_configure("bullet", lmargin1=14, lmargin2=28, foreground=C_TEXT)
        self.text.tag_configure("quote", lmargin1=16, lmargin2=24, foreground="#cbd5e1", font=("Segoe UI", 10, "italic"))
        self.text.tag_configure("hr", foreground=C_TEXT_MUTED)

    def _insert_inline_formatted(self, line: str, base_tag: str | None = None):
        """Gère **gras** et `code` en ligne."""
        tokens = re.split(r"(\*\*.*?\*\*|`[^`]+`)", line)
        for tok in tokens:
            if not tok:
                continue
            if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
                tags = ("bold",) if not base_tag else (base_tag, "bold")
                self.text.insert(tk.END, tok[2:-2], tags)
            elif tok.startswith("`") and tok.endswith("`") and len(tok) > 2:
                tags = ("code_inline",) if not base_tag else (base_tag, "code_inline")
                self.text.insert(tk.END, f" {tok[1:-1]} ", tags)
            else:
                if base_tag:
                    self.text.insert(tk.END, tok, (base_tag,))
                else:
                    self.text.insert(tk.END, tok)

    def _render_markdown(self, md_path: str):
        try:
            content = Path(md_path).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            self.text.insert(tk.END, f"Erreur de lecture du fichier : {exc}")
            return

        in_code = False
        for raw_line in content.splitlines():
            line = raw_line.rstrip("\r\n")
            stripped = line.strip()

            if stripped.startswith("```"):
                in_code = not in_code
                self.text.insert(tk.END, "\n", "code_block")
                continue

            if in_code:
                self.text.insert(tk.END, f"  {line}\n", "code_block")
                continue

            if stripped.startswith("### "):
                self.text.insert(tk.END, stripped[4:] + "\n", "h3")
            elif stripped.startswith("## "):
                self.text.insert(tk.END, stripped[3:] + "\n", "h2")
            elif stripped.startswith("# "):
                self.text.insert(tk.END, stripped[2:] + "\n", "h1")
            elif stripped in ("---", "***", "___"):
                self.text.insert(tk.END, "─" * 72 + "\n", "hr")
            elif stripped.startswith("> "):
                self._insert_inline_formatted("▎ " + stripped[2:], base_tag="quote")
                self.text.insert(tk.END, "\n")
            elif re.match(r"^(\*|-|\d+\.)\s+", stripped):
                bullet_line = re.sub(r"^(\*|-)\s+", "• ", stripped)
                self._insert_inline_formatted(bullet_line, base_tag="bullet")
                self.text.insert(tk.END, "\n")
            else:
                self._insert_inline_formatted(line)
                self.text.insert(tk.END, "\n")


# ==============================================================================
# APPLICATION PRINCIPALE : ORBBEC STUDIO GUI
