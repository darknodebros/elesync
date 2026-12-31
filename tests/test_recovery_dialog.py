"""Run only on a disposable X display because this test replaces the clipboard."""

import os

import pytest

from elesync import first_run

pytestmark = pytest.mark.skipif(
    os.environ.get("ELESYNC_TEST_ISOLATED_DISPLAY") != "1", reason="Needs disposable display"
)


@pytest.mark.parametrize("action", ["Paste", "keyboard", "cancel"])
def test_confirmation(action):
    import tkinter as tk

    window = tk.Tk()
    window.withdraw()
    code = "-".join(["ABCD"] * 13)
    checks = []

    def drive():
        dialog = window.winfo_children()[0]
        try:
            if action == "cancel":
                checks.append(True)
                return
            assert dialog.key.instate(["readonly"])
            assert dialog.key.xview() == (0.0, 1.0)
            buttons = {
                w.cget("text"): w
                for w in dialog.key.master.winfo_children()
                if w.winfo_class() == "TButton"
            }
            dialog.answer.insert(0, "wrong")
            dialog.ok()
            assert dialog.error.cget("text")
            buttons["Copy recovery key"].invoke()
            assert window.clipboard_get() == code
            if action == "keyboard":
                dialog.answer.delete(0, "end")
                dialog.answer.focus_force()
                dialog.update()
                dialog.answer.event_generate("<Control-v>")
            else:
                buttons["Paste"].invoke()
            assert dialog.answer.get() == code
            checks.append(True)
            dialog.ok()
        finally:
            if dialog.winfo_exists():
                dialog.cancel()

    try:
        window.after(150, drive)
        if action == "cancel":
            with pytest.raises(InterruptedError):
                first_run._confirm_desktop_key(window, code)
        else:
            assert first_run._confirm_desktop_key(window, code) == code
        assert checks
    finally:
        window.destroy()
