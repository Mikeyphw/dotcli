#!/usr/bin/env python3
import subprocess
import sys
import time
from typing import Tuple, List
from dataclasses import dataclass
from enum import Enum, auto
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.panel import Panel
from rich.table import Table
from rich import box
from rich.style import Style
from rich.text import Text

console = Console()

class UpdateType(Enum):
    APT = auto()
    FLATPAK = auto()

@dataclass
class UpdateResult:
    update_type: UpdateType
    success: bool
    packages_updated: int = 0
    errors: List[str] = None
    runtime: float = 0.0

def run_command(cmd: str, update_type: UpdateType) -> Tuple[str, bool]:
    try:
        result = subprocess.run(
            cmd,
            shell=True,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        return (result.stdout, True)
    except subprocess.CalledProcessError as e:
        return (e.stderr, False)

def parse_apt_output(output: str) -> int:
    """Parse the number of packages that can be upgraded from apt output"""
    lines = output.split('\n')
    for line in lines:
        if "packages can be upgraded" in line:
            return int(line.split()[0])
    return 0

def run_apt_update() -> UpdateResult:
    start_time = time.time()
    result = UpdateResult(UpdateType.APT, success=False)  # Initialize with success=False
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        task = progress.add_task("[cyan]Updating APT package lists...", total=None)
        
        output, success = run_command("sudo nala update", UpdateType.APT)
        result.success = success
        
        if not success:
            result.errors = [output]
            progress.update(task, description="[red]APT update failed!")
            time.sleep(2)
            return result
        
        # Check how many packages need upgrading
        upgradable = parse_apt_output(output)
        result.packages_updated = upgradable
        
        if upgradable > 0:
            progress.update(task, description=f"[green]Found {upgradable} upgradable packages")
            time.sleep(1)
            
            upgrade_task = progress.add_task("[cyan]Upgrading packages...", total=None)
            upgrade_output, upgrade_success = run_command("sudo nala upgrade -y", UpdateType.APT)
            
            if not upgrade_success:
                result.success = False
                result.errors = [upgrade_output]
                progress.update(upgrade_task, description="[red]APT upgrade failed!")
                time.sleep(2)
                return result
            
            progress.update(upgrade_task, description="[green]APT packages upgraded successfully!")
            time.sleep(1)
        else:
            progress.update(task, description="[green]System is already up to date!")
            time.sleep(1)
    
    result.runtime = time.time() - start_time
    return result

def run_flatpak_update() -> UpdateResult:
    start_time = time.time()
    result = UpdateResult(UpdateType.FLATPAK, success=False)  # Initialize with success=False
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        task = progress.add_task("[blue]Updating Flatpak applications...", total=None)
        
        output, success = run_command("flatpak update -y", UpdateType.FLATPAK)
        result.success = success
        
        if not success:
            result.errors = [output]
            progress.update(task, description="[red]Flatpak update failed!")
            time.sleep(2)
            return result
        
        # Count how many packages were updated
        updated_pkgs = 0
        lines = output.split('\n')
        for line in lines:
            if "Installing" in line or "Updating" in line:
                updated_pkgs += 1
        
        result.packages_updated = updated_pkgs
        
        if updated_pkgs > 0:
            progress.update(
                task,
                description=f"[green]Updated {updated_pkgs} Flatpak applications successfully!"
            )
        else:
            progress.update(task, description="[green]Flatpak applications are already up to date!")
        
        time.sleep(1)
    
    result.runtime = time.time() - start_time
    return result

def display_results(apt_result: UpdateResult, flatpak_result: UpdateResult):
    console.print("\n")
    console.print(Panel.fit("[bold]System Update Summary", padding=(1, 2), style="bold blue"))
    
    # Create summary table
    summary_table = Table(box=box.ROUNDED, style="dim")
    summary_table.add_column("Component", style="cyan", justify="right")
    summary_table.add_column("Status", justify="left")
    summary_table.add_column("Packages Updated", justify="center")
    summary_table.add_column("Time (s)", justify="right")
    
    # Add APT results
    apt_status = Text("SUCCESS", style="bold green") if apt_result.success else Text("FAILED", style="bold red")
    summary_table.add_row(
        "APT Packages",
        apt_status,
        str(apt_result.packages_updated),
        f"{apt_result.runtime:.2f}"
    )
    
    # Add Flatpak results
    flatpak_status = Text("SUCCESS", style="bold green") if flatpak_result.success else Text("FAILED", style="bold red")
    summary_table.add_row(
        "Flatpak Apps",
        flatpak_status,
        str(flatpak_result.packages_updated),
        f"{flatpak_result.runtime:.2f}"
    )
    
    console.print(summary_table)
    
    # Display any errors
    if (apt_result.errors is not None and len(apt_result.errors) > 0) or \
       (flatpak_result.errors is not None and len(flatpak_result.errors) > 0):
        console.print("\n")
        console.print(Panel.fit("[bold]Errors Encountered", style="bold red", padding=(0, 1)))
        
        if apt_result.errors:
            for error in apt_result.errors:
                console.print(f"[red]APT:[/red] {error}")
        
        if flatpak_result.errors:
            for error in flatpak_result.errors:
                console.print(f"[red]Flatpak:[/red] {error}")
                
    console.print("\n")

def main():
    # Check if rich is installed
    try:
        from rich import print
    except ImportError:
        console.print("[red]Error:[/red] The 'rich' package is required for this script.")
        console.print("Install it with: [cyan]pip install rich[/cyan]")
        sys.exit(1)
    
    console.print(Panel.fit("[bold cyan]System Update Tool[/]", padding=(1, 2), style="bold blue"))
    console.print("This script will run:\n")
    console.print("1. [cyan]sudo nala update[/cyan] - Refresh package lists")
    console.print("2. [cyan]sudo nala upgrade -y[/cyan] - Upgrade system packages")
    console.print("3. [cyan]flatpak update -y[/cyan] - Update Flatpak applications\n")
    
    apt_result = run_apt_update()
    flatpak_result = run_flatpak_update()
    
    display_results(apt_result, flatpak_result)
    
    total_updated = apt_result.packages_updated + flatpak_result.packages_updated
    if total_updated > 0:
        console.print(f"[green]✔ Updated {total_updated} packages total[/]")
    else:
        console.print("[dim]No updates were required[/]")
    return 0 if apt_result.success and flatpak_result.success else 1

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        console.print("\n[red]Update cancelled by user![/]")
        sys.exit(1)
    except Exception as e:
        console.print(f"[red]Unexpected error:[/red] {e}")
        sys.exit(1)
