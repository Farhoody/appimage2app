#!/usr/bin/env python3

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path.home()
APPS_FOLDER = HOME / "Applications"
ICONS_FOLDER = HOME / ".local/share/icons"
MENU_FOLDER = HOME / ".local/share/applications"
DOWNLOADS_FOLDER = HOME / "Downloads" #You might want to change this if your downloads folder uses another name (like in another language)
SYSTEMD_FOLDER = HOME / ".config/systemd/user"
SCRIPTS_FOLDER = HOME / ".local/bin"
GENERIC_ICON = "application-x-executable"


def main():
    # sys.argv is what was typed: ["appimage2app.py", "<file, folder or --watch>"]
    if len(sys.argv) != 2:
        print("Usage:")
        print("  python3 appimage2app.py Some-App.AppImage    add one AppImage")
        print("  python3 appimage2app.py ~/Downloads          add every AppImage in a folder")
        print("  python3 appimage2app.py --watch              add new downloads automatically")
        sys.exit(1)

    choice = sys.argv[1]

    if choice == "--watch":
        watch_downloads()
        return

    # Turn what was typed (e.g. "~/Downloads") into a full path.
    target = Path(choice).expanduser().resolve()

    if target.is_dir():
        add_folder(target)
    else:
        try_to_add(target)

# Part 1: adding AppImages to the menu

def add_folder(folder):
    """Add every AppImage in a folder.

    Ones that fail are renamed to '<name>.failed', so --watch doesn't retry them
    (and notify you again) every time the folder changes.
    """
    for appimage in sorted(folder.glob("*.AppImage")):
        succeeded = try_to_add(appimage)
        if not succeeded:
            appimage.rename(str(appimage) + ".failed")


def try_to_add(appimage):
    """Add one AppImage. If that fails, tell the user why and return False."""
    try:
        add_app(appimage)
        return True
    except Exception as error:
        tell_user("Could not add " + appimage.name + ": " + str(error))
        return False


def add_app(appimage):
    APPS_FOLDER.mkdir(parents=True, exist_ok=True)
    ICONS_FOLDER.mkdir(parents=True, exist_ok=True)
    MENU_FOLDER.mkdir(parents=True, exist_ok=True)

    appimage.chmod(0o755)  # make it runnable; it must be, to unpack itself

    # The temporary folder (and everything in it) is deleted at the end of this block.
    with tempfile.TemporaryDirectory() as temp_folder:
        contents = Path(temp_folder) / "squashfs-root"

        # Unpack only the two things we need: the menu entry and the icon.
        unpack(appimage, temp_folder, "*.desktop")
        unpack(appimage, temp_folder, ".DirIcon")

        # .DirIcon is often just a link to the real icon file, so unpack that too.
        dir_icon = contents / ".DirIcon"
        if dir_icon.is_symlink():
            real_icon = dir_icon.readlink()
            unpack(appimage, temp_folder, str(real_icon))

        menu_entry = read_menu_entry(contents)

        name = get_value(menu_entry, "Name")
        if name is None:
            name = appimage.stem  # the file name, without ".AppImage"

        short_name = make_short_name(name)  # "My Cool App" -> "my-cool-app"
        icon = save_icon(contents, short_name)

    program = APPS_FOLDER / (short_name + ".AppImage")
    shutil.move(appimage, program)

    menu_file = MENU_FOLDER / (short_name + ".desktop")
    new_menu_entry = rewrite_menu_entry(menu_entry, program, icon)
    menu_file.write_text(new_menu_entry)

    tell_user("Added '" + name + "' to your apps.", icon)


def unpack(appimage, temp_folder, files):
    """Every AppImage can unpack its own files (without starting the app)
    into a folder called squashfs-root. `files` is a name or a pattern,
    like '*.desktop'."""
    command = [appimage, "--appimage-extract", files]
    result = subprocess.run(command, cwd=temp_folder,
                            stdout=subprocess.DEVNULL,   # hide its output
                            stderr=subprocess.DEVNULL)

    if result.returncode != 0:  # anything other than 0 means it failed
        raise ValueError("it could not unpack itself (it may be an old-style AppImage, "
                         "or made for a different kind of processor)")


def read_menu_entry(contents):
    """AppImages ship their own .desktop file (menu entry) in the top folder."""
    desktop_files = list(contents.glob("*.desktop"))

    if len(desktop_files) == 0:
        raise ValueError("it has no .desktop file, so there is no name or icon to use")

    return desktop_files[0].read_text()


def get_value(menu_entry, key):
    """Find a line like 'Name=My Cool App' and return 'My Cool App'."""
    for line in menu_entry.splitlines():
        if line.startswith(key + "="):
            value = line.removeprefix(key + "=")
            return value.strip()
    return None


def make_short_name(name):
    """Turn a display name into a safe file name: 'My Cool App!' -> 'my-cool-app'."""
    # Replace anything that isn't a letter or number with a space...
    cleaned = ""
    for character in name.lower():
        if character.isalnum():
            cleaned = cleaned + character
        else:
            cleaned = cleaned + " "

    # ...then join the words with dashes.
    words = cleaned.split()
    return "-".join(words)


def save_icon(contents, short_name):
    """Copy the AppImage's icon (called .DirIcon) into the icons folder."""
    dir_icon = contents / ".DirIcon"
    if not dir_icon.exists():
        return GENERIC_ICON

    icon_data = dir_icon.read_bytes()

    # The icon is either an SVG or a PNG.
    if icon_data.strip().startswith(b"<"):
        icon = ICONS_FOLDER / (short_name + ".svg")
    else:
        icon = ICONS_FOLDER / (short_name + ".png")

    icon.write_bytes(icon_data)
    return icon


def rewrite_menu_entry(menu_entry, program, icon):
    """Rewrite the menu entry so it starts our copy of the program and uses our icon.

    'Exec=AppRun --flag %U'  becomes  'Exec="/home/you/Applications/app.AppImage" --flag %U'
    'Icon=myapp'             is replaced by  'Icon=/home/you/.local/share/icons/app.png'
                             (placed right under the '[Desktop Entry]' heading)
    'TryExec=...' lines are removed (they name a program that isn't installed).
    """
    new_menu_entry = ""

    for line in menu_entry.splitlines():
        if line.strip() == "[Desktop Entry]":
            new_menu_entry += line + "\n"
            new_menu_entry += "Icon=" + str(icon) + "\n"

        elif line.startswith("Icon=") or line.startswith("TryExec="):
            pass  # leave these lines out

        elif line.startswith("Exec="):
            # Swap the program for ours, but keep anything after it (like --flag %U).
            old_command = line.removeprefix("Exec=")
            if " " in old_command:
                arguments = old_command.split(" ", 1)[1]
                new_menu_entry += 'Exec="' + str(program) + '" ' + arguments + "\n"
            else:
                new_menu_entry += 'Exec="' + str(program) + '"\n'

        else:
            new_menu_entry += line + "\n"  # keep every other line as it is

    return new_menu_entry


def tell_user(message, icon=GENERIC_ICON):
    """Print the message, and show it as a desktop notification too (if possible)."""
    print(message)
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--icon", str(icon), "appimage2app", message])

# Part 2, --watch, runs Part 1 automatically when Downloads changes

def watch_downloads():
    """Set up systemd to run this script whenever the Downloads folder changes.

    It takes two small files:
      appimage2app.path     watches the Downloads folder
      appimage2app.service  what to run when it changes (a copy of this script, on Downloads)
    Browsers rename a download only once it is finished, so partial files are skipped.
    """
    if not shutil.which("systemctl"):
        print("--watch needs systemd, which this system doesn't have.")
        print("You can still add AppImages by running this script yourself.")
        sys.exit(1)

    print("WARNING: to read an AppImage's name and icon, this script has to run it")
    print("(the app doesn't start, but the file's own code does). With --watch, that")
    print("happens automatically to every AppImage that lands in your Downloads folder.")
    print("Some browsers save downloads without asking, so a website could start a")
    print("download of a harmful file disguised as an AppImage, and it would be run.")
    print()
    answer = input("Turn on --watch anyway? [y/N] ")
    if answer.strip().lower() != "y":
        print("Not turned on. You can still add AppImages by running this script yourself.")
        return
    print()

    python = sys.executable             # the python running this script
    this_script = Path(__file__).resolve()

    # Copy this script to a permanent place for the watcher to run, so it keeps
    # working even if the downloaded copy is moved or deleted.
    SCRIPTS_FOLDER.mkdir(parents=True, exist_ok=True)
    installed_script = SCRIPTS_FOLDER / "appimage2app.py"
    if this_script != installed_script:
        shutil.copy(this_script, installed_script)
    installed_script.chmod(0o755)

    watcher = (
        "[Path]\n"
        "PathChanged=" + str(DOWNLOADS_FOLDER) + "\n"
        "\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )
    service = (
        "[Service]\n"
        "Type=oneshot\n"
        'ExecStart="' + python + '" "' + str(installed_script) + '" "' + str(DOWNLOADS_FOLDER) + '"\n'
    )

    SYSTEMD_FOLDER.mkdir(parents=True, exist_ok=True)
    (SYSTEMD_FOLDER / "appimage2app.path").write_text(watcher)
    (SYSTEMD_FOLDER / "appimage2app.service").write_text(service)

    # Tell systemd about the new files, then switch the watcher on.
    reload = subprocess.run(["systemctl", "--user", "daemon-reload"])
    start = subprocess.run(["systemctl", "--user", "enable", "--now", "appimage2app.path"])
    if reload.returncode != 0 or start.returncode != 0:
        print("Could not start the watcher with systemd (see the message above).")
        sys.exit(1)

    print("Watching " + str(DOWNLOADS_FOLDER) + ". New AppImages there will be added automatically.")
    print("The watcher runs its own copy: " + str(installed_script))
    print("You can move or delete the file you downloaded.")
    print("To stop:  systemctl --user disable --now appimage2app.path")

    add_folder(DOWNLOADS_FOLDER)  # also add any AppImages that are already there


# Run main() when this file is started as a script.
if __name__ == "__main__":
    main()
