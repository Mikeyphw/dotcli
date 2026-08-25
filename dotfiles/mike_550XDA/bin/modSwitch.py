#!/usr/bin/env python3
import json
import sys
from pathlib import Path
from rich.console import Console
from rich.table import Table
from rich.prompt import Prompt, IntPrompt
from rich.panel import Panel

console = Console()

def validate_mods(data):
    if not isinstance(data, list):
        raise ValueError("mods.json root must be a list")
    seen_names = set()
    validated = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"mods.json entry {index} must be an object")
        name = item.get("mod")
        folders = item.get("folders")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"mods.json entry {index} requires a non-empty string 'mod'")
        if name.casefold() in seen_names:
            raise ValueError(f"duplicate mod identity: {name}")
        seen_names.add(name.casefold())
        if not isinstance(folders, list) or any(not isinstance(folder, str) or not folder.strip() for folder in folders):
            raise ValueError(f"mods.json entry {name!r} field 'folders' must be a list of non-empty strings")
        bases = [Path(folder).name.lstrip(".") for folder in folders]
        if len({base.casefold() for base in bases}) != len(bases):
            raise ValueError(f"mods.json entry {name!r} contains duplicate folder identities")
        validated.append({**item, "mod": name, "folders": folders})
    return validated


def load_json(path: Path):
    try:
        with path.open(encoding="utf-8") as f:
            return validate_mods(json.load(f))
    except Exception as e:
        console.print(f"[red]Error loading/validating JSON file {path}: {e}[/red]")
        sys.exit(1)

def load_permanent_folders(path: Path):
    if not path.is_file():
        return set()
    folders = set()
    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    folders.add(line)
    except Exception as e:
        console.print(f"[red]Error reading permanentFolders.txt: {e}[/red]")
        sys.exit(1)
    return folders

def unhide_folder(folder_path: Path):
    if folder_path.name.startswith("."):
        new_name = folder_path.name[1:]
        target = folder_path.parent / new_name
        try:
            if target.exists():
                console.print(f"[yellow]Folder already exists: {target}[/yellow]")
                return target
            folder_path.rename(target)
            console.print(f"[green]Unhid folder {folder_path.name} -> {new_name}[/green]")
            return target
        except Exception as e:
            console.print(f"[red]Failed to unhide folder {folder_path.name}: {e}[/red]")
    else:
        # Already visible
        return folder_path
    return folder_path

def hide_folder(folder_path: Path):
    if not folder_path.name.startswith("."):
        new_name = "." + folder_path.name
        target = folder_path.parent / new_name
        try:
            if target.exists():
                console.print(f"[yellow]Folder already exists: {target}[/yellow]")
                return target
            folder_path.rename(target)
            console.print(f"[yellow]Hid folder {folder_path.name} -> {new_name}[/yellow]")
            return target
        except Exception as e:
            console.print(f"[red]Failed to hide folder {folder_path.name}: {e}[/red]")
    else:
        # Already hidden
        return folder_path
    return folder_path

def folder_base_name(folder_path: Path):
    # Return folder name without leading dot (for comparisons/display)
    if folder_path.name.startswith("."):
        return folder_path.name[1:]
    return folder_path.name

def list_mods(mods):
    table = Table(title="Available Mods")
    table.add_column("Number", justify="right", style="cyan")
    table.add_column("Mod Name", style="green")
    for i, mod in enumerate(mods, start=1):
        table.add_row(str(i), mod.get("mod", "Unnamed Mod"))
    console.print(table)
    console.print("[cyan]0[/cyan]: Choose custom folders manually")

def list_folders(folders_with_visibility):
    # folders_with_visibility: list of tuples (Path, visible:bool)
    table = Table(title="Available Mod Folders")
    table.add_column("Number", justify="right", style="cyan")
    table.add_column("Visibility", style="magenta")
    table.add_column("Folder Name", style="green")
    for i, (folder_path, visible) in enumerate(folders_with_visibility, start=1):
        vis_str = "Visible" if visible else "Hidden"
        display_name = folder_base_name(folder_path)
        table.add_row(str(i), vis_str, display_name)
    console.print(table)

def select_multiple(prompt_msg, valid_range):
    while True:
        response = Prompt.ask(prompt_msg)
        parts = response.strip().split()
        try:
            nums = [int(p) for p in parts]
        except Exception:
            console.print("[red]Invalid input, please enter numbers separated by spaces.[/red]")
            continue
        if any(not (1 <= n <= valid_range) for n in nums):
            console.print(f"[red]Numbers must be between 1 and {valid_range}[/red]")
            continue
        return list(set(nums))  # unique selections

def main():
    MODS_JSON_PATH = Path("/home/mike/Games/age-of-mythology-extended-edition/drive_c/Program Files (x86)/Age of Mythology Extended Edition/mods/mods.json")
    MODS_DIR_PATH = Path("/home/mike/Games/age-of-mythology-extended-edition/drive_c/Program Files (x86)/Age of Mythology Extended Edition/mods")
    PERMANENT_FOLDERS_FILE = MODS_DIR_PATH / "permanentFolders.txt"

    mods = load_json(MODS_JSON_PATH)
    permanent_folders = load_permanent_folders(PERMANENT_FOLDERS_FILE)

    list_mods(mods)

    try:
        choice = IntPrompt.ask("Enter the number of your choice", default=0)
    except KeyboardInterrupt:
        console.print("\n[red]Cancelled.[/red]")
        sys.exit(1)

    if choice == 0:
        # Custom folder selection mode

        all_folders = list(MODS_DIR_PATH.iterdir())
        all_folders = [f for f in all_folders if f.is_dir()]

        # Filter out permanent folders by base name
        filtered_folders = [f for f in all_folders if folder_base_name(f) not in permanent_folders]

        if not filtered_folders:
            console.print("[yellow]No mod folders available for selection (all are permanent).[/yellow]")
            sys.exit(0)

        # Compose visibility list
        folders_vis = [(f, not f.name.startswith(".")) for f in filtered_folders]

        list_folders(folders_vis)

        selected_nums = select_multiple(
            "Enter the numbers of the folders you want to ENABLE (visible), separated by spaces",
            len(folders_vis)
        )

        for i, (folder_path, currently_visible) in enumerate(folders_vis, start=1):
            if i in selected_nums:
                # Enable (unhide)
                if not currently_visible:
                    if folder_path.exists():
                        unhide_folder(folder_path)
                    else:
                        console.print(f"[red]Folder does not exist: {folder_path}[/red]")
            else:
                # Disable (hide)
                if currently_visible:
                    if folder_path.exists():
                        hide_folder(folder_path)
                    else:
                        console.print(f"[red]Folder does not exist: {folder_path}[/red]")

        console.print(Panel("[green]Folder visibility updated according to your selection.[/green]"))

    else:
        if not (1 <= choice <= len(mods)):
            console.print(f"[red]Invalid choice {choice}[/red]")
            sys.exit(1)

        mod = mods[choice-1]
        mod_name = mod.get("mod", "Unnamed Mod")
        mod_folders_list = mod.get("folders", [])

        console.print(Panel(f"[bold green]Selected mod:[/bold green] {mod_name}"))

        all_folders = list(MODS_DIR_PATH.iterdir())
        all_folders = [f for f in all_folders if f.is_dir()]

        mod_folder_basenames = set(Path(f).name for f in mod_folders_list)

        # Process folders: enable mod folders and permanent folders, disable others
        for folder_path in all_folders:
            base = folder_base_name(folder_path)
            currently_visible = not folder_path.name.startswith(".")

            if base in permanent_folders:
                # Always enable permanent folders
                if not currently_visible and folder_path.exists():
                    unhide_folder(folder_path)
                console.print(f"[cyan](Permanent) Visible:[/cyan] {base}")
            elif base in mod_folder_basenames:
                # Enable mod folders
                if not currently_visible and folder_path.exists():
                    unhide_folder(folder_path)
                console.print(f"[green]Enabled:[/green] {base}")
            else:
                # Disable other folders
                if currently_visible and folder_path.exists():
                    hide_folder(folder_path)
                console.print(f"[yellow]Hidden:[/yellow] {base}")

        console.print(Panel("[bold green]Mod folders have been updated accordingly.[/bold green]"))

        # Folder paths may have been renamed above. Re-enumerate before presenting
        # additional choices so prompts never operate on stale Path objects.
        all_folders = [f for f in MODS_DIR_PATH.iterdir() if f.is_dir()]

        # Additional folder selection after mod selection
        additional_folders = [
            f for f in all_folders
            if folder_base_name(f) not in mod_folder_basenames and folder_base_name(f) not in permanent_folders
        ]
        if additional_folders:
            additional_folders_vis = [(f, not f.name.startswith(".")) for f in additional_folders]
            list_folders(additional_folders_vis)

            selected_additional_nums = select_multiple(
                "Enter the numbers of additional folders you want to ENABLE (visible), separated by spaces",
                len(additional_folders_vis)
            )
            for i, (folder_path, currently_visible) in enumerate(additional_folders_vis, start=1):
                if i in selected_additional_nums:
                    if not currently_visible and folder_path.exists():
                        unhide_folder(folder_path)
                else:
                    if currently_visible and folder_path.exists():
                        hide_folder(folder_path)
            console.print(Panel("[green]Additional folder visibility updated according to your selection.[/green]"))


if __name__ == "__main__":
    main()
