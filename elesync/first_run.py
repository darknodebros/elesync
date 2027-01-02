"""Encrypted owner setup for an empty local vault. Never adopt existing files."""

import getpass
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import crypto, recovery
from .web_auth import UserManager


def empty(root: Path) -> bool:
    return not root.exists() or (root.is_dir() and not any(root.iterdir()))


def needs_setup(root: Path) -> bool:
    if empty(root):
        return True
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    if (root / ".migration-pending").exists():
        return True
    if crypto.is_encrypted(root):
        return False
    if (root / "index.db").is_file() or any((root / "notes").glob("*.md")):
        return True
    raise ValueError("Unrecognized non-empty folder. Choose an empty folder for encrypted setup.")


def initialize(
    root: Path, username: str, password: str, confirmation: str, *, confirm_key=None
) -> bytes:
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    if len(password.strip()) < 12:
        raise ValueError("Choose a password with at least 12 characters.")
    if not crypto.available():
        raise ValueError("PyNaCl is required for encrypted setup.")
    if root.is_symlink() or not empty(root):
        raise ValueError("Setup requires a new or empty vault directory.")
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent, prefix=".elesync-init-") as tmp:
        stage = Path(tmp) / "vault"
        stage.mkdir(mode=0o700)
        manager = UserManager(stage / ".web_auth")
        manager.add_user(username, password)
        salt = crypto.new_salt()
        ops, mem = crypto.default_limits()
        key = os.urandom(32) if confirm_key else crypto.derive_key(password, salt, ops, mem)
        crypto.write_meta(stage, salt, ops, mem, owner=username, key=key)
        (stage / ".owner-vault").touch(mode=0o600)
        if confirm_key:
            recovery.provision(stage, key, password, manager.users, confirm_key)
            manager.users_file.unlink()
        crypto.check_owner_key(stage, key)
        if not UserManager(stage / ".web_auth").authenticate(username, password):
            raise ValueError("Cannot verify owner credentials.")
        (stage / "notes").mkdir(mode=0o700)
        # Directory rename cannot replace a non-empty vault, even in a race.
        if os.name == "nt" and root.exists():
            root.rmdir()
        stage.rename(root)
        return key


def _setup(root, username, password, confirmation, confirm_key, previous=None):
    if empty(root):
        return initialize(root, username, password, confirmation, confirm_key=confirm_key)
    if password != confirmation or not username:
        raise ValueError("Check your username and password confirmation.")
    from .migration import migrate

    return migrate(root, password, username, confirm_key, previous)


def prompt(root: Path) -> bytes:
    if not sys.stdin or not sys.stdin.isatty():
        raise ValueError(
            "Vault setup required — run ele web in an interactive terminal to create the encrypted vault."
        )
    if not empty(root):
        from .migration import WARNING, migrate

        print(WARNING)
        if (root / ".migration-pending").exists():
            return migrate(root, getpass.getpass("Resume migration with your master password: "))
        print("Use your existing administrator username and password if configured.")
    print("Create your encrypted EleSync vault. Use the same password for dashboard login.")
    print("Keep your recovery key offline in a separate safe place.")
    username = input("Username: ").strip()
    previous = (
        getpass.getpass("Current administrator password: ")
        if (root / ".web_auth" / "web_users.json").is_file()
        else None
    )
    password = getpass.getpass("New master password (12+ characters): ")
    return _setup(
        root,
        username,
        password,
        getpass.getpass("Confirm master password: "),
        confirm_key=recovery.terminal_confirm,
        previous=previous,
    )


def _confirm_desktop_key(window, code):
    """Keep the original key on screen until the owner confirms a saved copy."""
    import tkinter as tk
    from tkinter import simpledialog, ttk

    class RecoveryDialog(simpledialog.Dialog):
        def body(self, master):
            panel = ttk.Frame(master, padding=12)
            panel.pack(fill="both", expand=True)
            panel.columnconfigure(0, weight=1)
            ttk.Label(panel, text="Save your recovery key", font="TkHeadingFont").grid(
                row=0, columnspan=2, sticky="w"
            )
            ttk.Label(
                panel,
                text="Anyone with this key can unlock your vault. Save it in a password manager "
                "or keep an offline copy separate from the vault.",
                wraplength=480,
            ).grid(row=1, columnspan=2, sticky="w", pady=(6, 12))
            self.key = ttk.Entry(panel, width=66, font="TkFixedFont", exportselection=False)
            self.key.insert(0, code)
            self.key.configure(state="readonly")
            self.key.grid(row=2, columnspan=2, sticky="ew")
            ttk.Button(panel, text="Copy recovery key", command=self.copy_key).grid(
                row=3, column=0, sticky="w", pady=8
            )
            self.status = ttk.Label(panel, text="", wraplength=480)
            self.status.grid(row=4, columnspan=2, sticky="w")
            ttk.Label(panel, text="Paste or type your saved key to confirm").grid(
                row=5, columnspan=2, sticky="w", pady=(14, 4)
            )
            self.answer = ttk.Entry(panel, show="*", exportselection=False)
            self.answer.grid(row=6, column=0, sticky="ew", padx=(0, 8))
            ttk.Button(panel, text="Paste", command=self.paste_key).grid(row=6, column=1)
            self.error = ttk.Label(panel, text="")
            self.error.grid(row=7, columnspan=2, sticky="w", pady=(6, 0))
            return self.answer

        def copy_key(self):
            try:
                self.clipboard_clear()
                self.clipboard_append(code)
            except tk.TclError:
                self.status.configure(
                    text="Copy failed. Select the key above and copy it manually."
                )
                return
            self.status.configure(text="Copied. Save it now. Clipboard history may retain a copy.")
            self.answer.focus_set()

        def paste_key(self):
            try:
                text = self.clipboard_get()
            except tk.TclError:
                self.error.configure(text="No text available. Copy your saved key first.")
                return
            self.answer.delete(0, "end")
            self.answer.insert(0, text)
            self.answer.focus_set()

        def validate(self):
            text = self.answer.get()
            if "".join(text.split()).replace("-", "").upper() != code.replace("-", ""):
                self.error.configure(text="Keys don’t match. Paste your saved key again.")
                self.answer.selection_range(0, "end")
                return False
            self.result = text
            return True

    answer = RecoveryDialog(window, "EleSync recovery key").result
    if answer is None:
        raise InterruptedError("Vault setup cancelled.")
    return answer


def desktop_key(root: Path, *, create: bool) -> bytes:
    """Native launcher has no stdin. Keep credentials out of argv and logs."""
    import base64
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    window = tk.Tk()
    window.withdraw()

    def ask(label, secret=True):
        answer = simpledialog.askstring("EleSync", label, parent=window, show="*" if secret else "")
        if answer is None:
            raise InterruptedError("Vault setup cancelled.")
        return answer

    def confirm_key(code):
        return _confirm_desktop_key(window, code)

    try:
        migrating = create and not empty(root)
        if migrating:
            from .migration import WARNING, migrate

            if not messagebox.askokcancel("Required vault upgrade", WARNING, parent=window):
                raise InterruptedError("Vault upgrade cancelled.")
            if (root / ".migration-pending").exists():
                return migrate(root, ask("Resume migration with your master password"))
        username = (
            ask(
                "Existing administrator or new owner username"
                if migrating
                else "Create your owner username",
                False,
            ).strip()
            if create
            else ""
        )
        previous = (
            ask("Current administrator password")
            if migrating and (root / ".web_auth" / "web_users.json").is_file()
            else None
        )
        while True:
            if create:
                password = ask(
                    "Choose a master password (12+ characters).\nUse it to sign in and unlock your vault.\nSave the recovery key shown next."
                )
                confirmation = ask("Confirm your master password")
                try:
                    return _setup(
                        root,
                        username,
                        password,
                        confirmation,
                        confirm_key=confirm_key,
                        previous=previous,
                    )
                except (ValueError, PermissionError) as exc:
                    messagebox.showerror("EleSync", str(exc), parent=window)
                    if not empty(root) or not crypto.available():
                        raise
                    username = ask("Owner username", False).strip()
            else:
                meta = crypto.read_meta(root)
                if not meta:
                    raise ValueError("Missing encryption metadata.")
                password = ask("Unlock your EleSync vault with your master password")
                try:
                    key = recovery.unwrap(
                        meta,
                        crypto.derive_key(
                            password,
                            base64.b64decode(meta["salt"]),
                            meta["opslimit"],
                            meta["memlimit"],
                        ),
                    )
                    crypto.check_owner_key(root, key)
                    return key
                except PermissionError:
                    if meta.get("recovery") and messagebox.askyesno(
                        "EleSync",
                        "Unlock failed. Reset your password with your offline recovery key?",
                        parent=window,
                    ):
                        try:
                            return recovery.change(
                                root,
                                ask("Recovery key"),
                                confirm_key,
                                new_password=ask("New master password (12+ characters)"),
                                repeat=ask("Confirm new master password"),
                            )
                        except (ValueError, PermissionError) as exc:
                            messagebox.showerror("EleSync", str(exc), parent=window)
                    else:
                        messagebox.showerror(
                            "EleSync", "Unable to unlock this vault.", parent=window
                        )
    finally:
        window.destroy()
