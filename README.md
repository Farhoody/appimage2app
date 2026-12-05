# appimage2app

AppImages are a file format that you download and run.

The problem? An AppImage doesn't show up in your app menu, has a generic icon, and has a
long name like `Some_App-1.2.3-x86_64.AppImage`.

This tool solves this exact problem. Your installed app appears in your menu with its real
name and icon, just like any other app.

This script works for any Linux desktop that follows the freedesktop.org standard (such as
GNOME, KDE, XFCE, etc.)

## Requirements

1. Python 3.9 or newer
2. For `--watch`: systemd (see more on `--watch` in [Usage](#usage))

## Usage

Open a terminal in the folder where you downloaded `appimage2app.py` (usually
`~/Downloads`):

```bash
cd ~/Downloads
```

Add one AppImage:

```bash
python3 appimage2app.py ~/Downloads/Some_App-1.2.3-x86_64.AppImage
```

Add every AppImage in a folder:

```bash
python3 appimage2app.py ~/Downloads
```

Add new downloads automatically from now on:

```bash
python3 appimage2app.py --watch
```

After `--watch`, any AppImage that finishes downloading into `~/Downloads` is added to your
menu on its own, and you get a desktop notification. The watcher runs its own copy of the
script, saved to `~/.local/bin/appimage2app.py`, so you can move or delete the file you
downloaded.

> **⚠️ Security warning:** adding an AppImage means running it (see
> [Things to know](#things-to-know)), and `--watch` does that automatically to *every*
> AppImage in your Downloads folder, without asking. Some browsers (Chrome, by default)
> save downloads without asking you, so a website could start a download of a harmful
> file named like an AppImage, and the watcher would run it. Only turn on `--watch` if
> you accept that risk. The script shows this warning and asks before turning it on.

***To stop watching:***

```bash
systemctl --user disable --now appimage2app.path
```

## What it creates

This script creates three files for an app:

| File | What it is |
| - | - |
| `~/Applications/<app>.AppImage` | The program itself |
| `~/.local/share/icons/<app>.png` (or `.svg`) | The icon |
| `~/.local/share/applications/<app>.desktop` | The app's menu entry |

To uninstall an app, delete those three files.

To update an app, run the script on the newer AppImage, or with `--watch` on, just download
the update. It has the same name, so it replaces the old version.

## How the code works

The code is split into **2** parts, detailed below.

### Part 1: adding an AppImage (`add_app`)

1. Make the AppImage runnable.
2. Unpack only its menu entry (`.desktop` file) and its icon (`.DirIcon`) into a temporary
   folder, using the AppImage's built-in `--appimage-extract`. This does not start the app.
3. Read the app's real name from the menu entry, and make a short file name from it
   (`My Cool App` → `my-cool-app`).
4. Save the icon to the icons folder.
5. Move the AppImage to `~/Applications`.
6. Rewrite the menu entry so it starts the AppImage from its new place and uses the saved
   icon, then save it to the menu folder.

And the helper functions:

| Function | Job |
| - | - |
| `main` | reads what you typed and picks: one file, a folder, or `--watch` |
| `add_folder` | runs `try_to_add` on every AppImage in a folder; renames failures to `.failed` |
| `try_to_add` | runs `add_app` and reports any error instead of crashing |
| `add_app` | the six steps above |
| `unpack` | asks the AppImage to unpack certain files |
| `read_menu_entry` | finds and reads the `.desktop` file |
| `get_value` | reads one line of it, e.g. `Name=` |
| `make_short_name` | turns the name into a safe file name |
| `save_icon` | saves the icon as `.png` or `.svg` (or uses a generic icon if there's none) |
| `rewrite_menu_entry` | points the menu entry's `Exec=` and `Icon=` lines at our files |
| `tell_user` | prints a message and shows it as a desktop notification |

### Part 2: `--watch` (`watch_downloads`)

Shows the security warning and asks you to confirm, then writes two small systemd files to
`~/.config/systemd/user/`:

- `appimage2app.path` watches `~/Downloads`.
- `appimage2app.service` runs this script on `~/Downloads` whenever it changes.

The watcher runs a copy of the script saved to `~/.local/bin/`, so it keeps working
even if the downloaded file is moved or deleted.

It then switches them on and adds any AppImages already in Downloads. Browsers only give a
download its final name once it has finished, so half-downloaded files are never picked up.

## Things to know

- **AppImages that can't be added** (very old ones, or ones made for a different processor)
  are skipped with a message. In a folder, they're renamed to `<name>.AppImage.failed` so
  they aren't retried every time the folder changes.
- **Adding an AppImage runs its code.** To read its name and icon, the script asks the
  AppImage to unpack them, which means running the file. The app itself doesn't start, but
  the file's own code does, so only add AppImages you would trust enough to open.
- **`--watch` only watches `~/Downloads`.** If your Downloads folder has another name (for
  example in another language), change `DOWNLOADS_FOLDER` at the top of the script.
