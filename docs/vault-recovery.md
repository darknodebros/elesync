# Recovering a vault after an interrupted project save

**Check the writer version first.** A Project Brain format 3 vault keeps
`.project-write.json` and `.project-write.enc` permanently. Both contain a
short, readable version 3 marker, even on an encrypted vault. **Never move
or delete these markers.** If an older client reports a recovery error,
stop it and reopen with a format 3 build. Only follow the journal steps
below for an actual interrupted save.

When an AI client saves a memory into a project, EleSync first writes a small
**journal** file recording what it is about to do, then writes the note, then
records the project membership, and finally deletes the journal. If the save is
interrupted (a crash, a power cut, the process being killed), the next time any
EleSync process opens the vault it finishes or undoes that save automatically.

EleSync refuses to guess when the files no longer match the journal, for
example because the note was edited in Obsidian or synced from another device
before recovery ran. The vault then switches to **read-only**: you, the
dashboard and your AI clients can still search, browse, recall and back up,
but every save, edit, import or delete stops with an error like:

```
journalled note changed; vault requires recovery
```

Nothing has been deleted. This guide shows how to make the vault writable
again. Saving resumes on its own as soon as the journal is out of the vault;
nothing needs restarting for that, but stop EleSync anyway while you change
files (step 1).

## Which error do you have?

| Error contains | What it means |
| --- | --- |
| `journalled note changed` | A new project memory was half-saved, and its note was edited before recovery. |
| `attached journalled note changed` | The memory was already in the project, but its note was edited, moved or deleted. |
| `journalled index entry changed` | The search index no longer matches the journal. |
| `legacy project-write journal has an ambiguous event` | A journal written by an earlier EleSync build cannot tell whether its project event is new. |
| `invalid project-write journal` | The journal file itself is damaged. |
| `cannot recover project write without a project manifest` or `without a valid manifest` | `projects.json` (or `projects.json.enc`) is missing or damaged while a journal exists. |

All of them are fixed the same way: decide whether to keep the memory, then
move the journal out of the vault.

## Step by step

1. **Stop EleSync everywhere.** Close the dashboard (`ele web`), stop any MCP
   server (`ele serve`, or quit the AI client that started it), and close
   other terminals using the vault. On a synced vault, do this on every device.
2. **Back up the vault folder.** Copy the whole folder somewhere safe before
   changing anything. (Backups made from the dashboard also still work while
   the vault is read-only, if you would rather make one before stopping it.)
3. **Find the journal** in the vault folder (it is hidden on macOS and Linux):
   - For format 3, use `.project-write-v3.json` or `.project-write-v3.enc`.
   - For earlier formats, use `.project-write.json` or `.project-write.enc`.
   - The `.enc` journal applies to encrypted vaults.
4. **Look at what was being saved** (normal vaults only). Open
   the journal from step 3 in a text editor. `item.id` is the memory's id,
   `item.content` its text, and `project` the project id. The note is
   `notes/<item.id>.md`. An encrypted journal cannot be read by hand; skip to
   step 5 and keep the memory.
5. **Decide what to keep.**
   - **Keep the memory** (the usual choice, and the only one for encrypted
     vaults): leave `notes/<item.id>.md` where it is.
   - **Drop the memory:** move `notes/<item.id>.md` (or `.md.enc`) out of the
     vault into your backup.
6. **Move the journal out of the vault** into your backup folder. Do not just
   rename it inside the vault folder.
7. **Only for a manifest error:** if your backup or sync history has a good
   `projects.json` (or `projects.json.enc`) of the same format, restore it
   on a separate copy. If no good copy is available, stop here. Preserve
   the index and all files for recovery. A damaged or unsupported manifest
   can block opening the vault.
8. **Rebuild the index.** For a normal vault, run:

   ```
   ele reindex
   ```

   An encrypted vault rebuilds its index every time it is opened, so there is
   nothing to run.
9. **Check the project.** Open the dashboard and look at the project. If you
   kept the memory but it is not in the project, add it again. If you dropped
   it, its project history may still show a "memory added" entry; that is
   expected and harmless.
10. **Start the MCP server and AI clients again.**

## If it happens again

A one-off interruption is normal. If the same error comes back after a clean
restart, keep the backup and the journal you moved aside, and report it through
GitHub's private vulnerability reporting or an issue (without your notes'
content). The journal and the exact error text are what we need to find the
cause.
