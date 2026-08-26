#!/usr/bin/env python3
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, IntPrompt
from typing import Dict, List
import sys
import random
from random import choice

console = Console()

# Define civilization groups with multiple overlapping classifications
CIV_GROUPS: Dict[str, List[str]] = {
    # Geographic Groups
    "African": ["Egyptians", "Ethiopians", "Zulu"],
    "Americas": ["United_States", "Canadians", "Argentines", "Bolivians", "Brazilians", 
                "Chileans", "Colombians", "Haitians", "Mexicans", "Paraguayans", 
                "Peruvians", "Uruguayans"],
    "Asian": ["Chinese", "Indians", "Japanese", "Koreans"],
    "European": ["Austro-Hungarians", "Belgians", "British", "Bulgarians", "Danes", 
                "Dutch", "French", "Germans", "Greeks", "Italians", "Ottomans", 
                "Portuguese", "Romanians", "Russians", "Serbians", "Spanish", "Swedes"],
    "Oceanian": ["Australians", "Maori"],
    
    # Cultural/Linguistic Groups
    "Latin": ["Argentines", "Bolivians", "Brazilians", "Chileans", "Colombians", 
             "French", "Haitians", "Italians", "Mexicans", "Paraguayans", 
             "Peruvians", "Portuguese", "Spanish", "Uruguayans"],
    "Slavic": ["Bulgarians", "Russians", "Serbians"],
    "Germanic": ["Austro-Hungarians", "British", "Danes", "Dutch", "Germans", "Swedes"],
    "Anglosphere": ["Australians", "British", "Canadians", "United_States"],
    "Indigenous": ["Haudenosaunee", "Inca", "Lakota", "Mapuche", "Maori", "Tupi"],
    
    # Historical/Colonial Groups
    "Colonial Powers": ["British", "Dutch", "French", "Portuguese", "Spanish"],
    "New World Nations": ["Argentines", "Australians", "Brazilians", "Canadians", 
                         "Chileans", "Mexicans", "United_States"],
    
    # Special Groupings
    "Empires": ["British", "Egyptians", "French", "Germans", "Japanese", 
               "Ottomans", "Portuguese", "Russians", "Spanish"],
    "Island Nations": ["Australians", "British", "Haitians", "Japanese", "Maori"]
}

def get_all_civs() -> List[str]:
    """Return all unique civilizations alphabetically sorted"""
    return sorted(list(set(civ for group in CIV_GROUPS.values() for civ in group)))

def choose_random_civ(group_name: str = None) -> str:
    """Select a random civilization from a specific group or all civilizations"""
    if group_name and group_name != "All Civilizations":
        pool = CIV_GROUPS[group_name]
    else:
        pool = get_all_civs()
    return choice(pool)

def show_group_menu() -> None:
    """Display group selection menu with immediate random pick"""
    console.print(Panel.fit(
        "[bold blue]Civilization Group Selector[/bold blue]",
        subtitle="Select a group to get a random civilization",
        border_style="blue",
        padding=(1, 4)
    ))
    
    console.print("\n[bold]Available Groups:[/bold]", justify="center")
    groups = sorted(CIV_GROUPS.keys())
    
    # Display all groups with their counts
    for i, group in enumerate(groups, 1):
        console.print(f"[cyan]{i}.[/cyan] [yellow]{group}[/yellow] ({len(CIV_GROUPS[group])} civilizations)")
    
    # Add "All Civilizations" option at position 0
    console.print(f"\n[cyan]0.[/cyan] [yellow]All Civilizations[/yellow] ({len(get_all_civs())} civilizations)")
    
    # Get group selection
    choices = [str(i) for i in range(0, len(groups)+1)]
    group_num = IntPrompt.ask("\nSelect a group number", choices=choices)
    
    if group_num == 0:
        selected_group = "All Civilizations"
    else:
        selected_group = groups[group_num-1]
    
    # Get random civilization
    selected_civ = choose_random_civ(selected_group)
    
    # Show the result
    console.print(Panel.fit(
        f"[bold]Group Selected:[/bold] [yellow]{selected_group}[/yellow]\n"
        f"[bold]Random Civilization:[/bold] [magenta]{selected_civ}[/magenta]",
        border_style="green",
        padding=(1, 4),
        title="Result",
        title_align="left"
    ))

def main() -> None:
    while True:
        show_group_menu()
        
        # Ask if user wants to continue
        choice = Prompt.ask("\nWould you like to select another group?", choices=["y", "n"], default="y")
        if choice.lower() == 'n':
            console.print("\n[bold yellow]Thank you for using the Civilization Selector![/bold yellow]")
            break

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[bold yellow]Program interrupted. Exiting...[/bold yellow]")
        sys.exit(130)
