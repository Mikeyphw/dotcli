from pathlib import Path
import json
from typing import Optional, Dict, Callable, List
from rich.console import Console
import re
import os

INVENTORIES_PATH = os.path.expanduser("~/.config/inventories")

# ANSI color codes

console = Console()


class Color:
    HEADER = "\033[95m"
    OKBLUE = "\033[94m"
    OKCYAN = "\033[96m"
    OKGREEN = "\033[92m"
    WARNING = "\033[93m"
    FAIL = "\033[91m"
    BOLD = "\033[1m"
    ENDC = "\033[0m"


class InventoryManager:
    ACTION_MODIFY = "modify"
    ACTION_REMOVE = "remove"
    ACTION_CLEAR = "clear"
    ACTION_ADD = "add"

    def __init__(self, parsed_json: Dict[str, int], file_path: Path):
        self.inventory_file_path = file_path
        self.name = self.inventory_file_path.stem
        self.item_actions = [
            (InventoryManager.ACTION_MODIFY, "🔧 Modify item quantity"),
            (InventoryManager.ACTION_REMOVE, "🗑️ Remove item from inventory"),
            (InventoryManager.ACTION_CLEAR, "🧹 Clear item quantity"),
        ]
        self.inventory: Dict[str, int] = parsed_json

    def save_inventory(self):
        self.inventory_file_path.write_text(
            json.dumps(self.inventory, indent=4))
        # print(f"{Color.OKGREEN}✔ Inventory '{self.name}' saved.{Color.ENDC}")

    def add_item(self, item: str, quantity: int):
        if item in self.inventory:
            print(f"{Color.WARNING}⚠️ '{item}' already exists.{Color.ENDC}")
        else:
            self.inventory[item] = quantity
            print(f"{Color.OKGREEN}✔ Added '{item}' ({quantity}).{Color.ENDC}")

    def remove_item(self, item: str):
        if InventoryManager.input_confirmation(f"Remove '{item}'?"):
            del self.inventory[item]
            print(f"{Color.FAIL}✘ Removed '{item}'.{Color.ENDC}")

    def change_item_quantity(self, item: str):
        print(
            f"{Color.OKCYAN}Current quantity of '{item}': {self.inventory[item]}{Color.ENDC}")
        new_quantity = InventoryManager.input_string(
            "Enter new quantity", True)
        self.inventory[item] = int(new_quantity)
        print(f"{Color.OKGREEN}✔ Updated '{item}' to {new_quantity}.{Color.ENDC}")

    def clear_item(self, item: str):
        if InventoryManager.input_confirmation(f"Clear quantity of '{item}'?"):
            self.inventory[item] = 0
            print(f"{Color.OKBLUE}✔ Cleared '{item}'.{Color.ENDC}")

    def do_item_action(self, action_id: str, item: str, quantity: int = None):
        match action_id:
            case InventoryManager.ACTION_MODIFY:
                self.change_item_quantity(item)
            case InventoryManager.ACTION_CLEAR:
                self.clear_item(item)
            case InventoryManager.ACTION_REMOVE:
                self.remove_item(item)
            case InventoryManager.ACTION_ADD:
                self.add_item(item, quantity)
            case _:
                print(f"{Color.FAIL}✘ Unknown action.{Color.ENDC}")
                return False

        self.save_inventory()
        console.clear()
        return True

    def do_add_item_action(self, item: str, quantity: int):
        return self.do_item_action(InventoryManager.ACTION_ADD, item, quantity)

    def choose_item_action(self, item: str):
        console.clear()
        while True:
            print(
                f"\n{Color.BOLD}📦 '{item}': {self.inventory[item]} unit(s){Color.ENDC}")
            options = [f"[{i}] - {desc}" for i,
                       (_, desc) in enumerate(self.item_actions)]
            action_id = InventoryManager.choose_list_entry(
                options, f"{Color.OKCYAN}Choose an action:{Color.ENDC}", title="")
            if action_id is None:
                console.clear()
                print(f"{Color.OKBLUE}↩️ Back to inventory.{Color.ENDC}")
                return
            action = self.item_actions[action_id]
            self.do_item_action(action[0], item)
            if action[0] == InventoryManager.ACTION_REMOVE:
                console.clear()
                return

    @staticmethod
    def choose_list_entry(
        options: List[str],
        input_phrase: str,
        title: str,
        addition_option: bool = False,
        removal_option: bool = False,
        prompt_func: Callable[[str], str] = lambda phrase: phrase
    ) -> Optional[int]:
        print(title)
        for option in options:
            print(option)
        if addition_option or removal_option:
            print(f"\n{Color.BOLD}📋 Options:{Color.ENDC}")
        if addition_option:
            print("[a] - ➕ Add new")
        if removal_option:
            print("[r] - 🗑️ Remove")
        while True:
            prompt = f"\n{prompt_func(input_phrase)}. Or 'q' to cancel: "
            index = input(prompt).lower()
            if index == 'q':
                return None
            if addition_option and index == 'a':
                return -1
            if removal_option and index == 'r':
                return -2
            try:
                index = int(index)
                is_empty = re.match("empty", options[0])
                if not is_empty and 0 <= index < len(options):
                    return index
                print(f"{Color.WARNING}Invalid option.{Color.ENDC}")
            except ValueError:
                print(f"{Color.WARNING}Enter a valid entry or 'q'.{Color.ENDC}")

    @staticmethod
    def is_valid_filename(name: str):
        if not name or len(name) > 255:
            return False
        if re.search(r'[<>:"/\\|?*\x00-\x1F]', name):
            return False
        if '/' in name or '\x00' in name:
            return False
        reserved = {
            "CON", "PRN", "AUX", "NUL",
            "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
            "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9"
        }
        return name.upper() not in reserved

    @staticmethod
    def input_string(input_phrase: str, is_number: bool = False) -> Optional[str]:
        while True:
            user_input = input(f"{input_phrase} (or 'q' to cancel): ")
            if user_input.lower() == 'q':
                print(f"{Color.WARNING}Cancelled.{Color.ENDC}")
                return None
            if is_number:
                try:
                    if int(user_input) >= 0:
                        return user_input
                    print(
                        f"{Color.WARNING}Enter a non-negative number.{Color.ENDC}")
                except ValueError:
                    print(f"{Color.WARNING}Invalid number.{Color.ENDC}")
            else:
                if InventoryManager.is_valid_filename(user_input):
                    return user_input
                print(f"{Color.WARNING}Invalid name.{Color.ENDC}")

    @staticmethod
    def input_confirmation(input_phrase: str) -> bool:
        while True:
            user_input = input(f"{input_phrase} [y/n]: ").lower()
            if user_input in ('y', ''):
                return True
            if user_input == 'n':
                return False
            print(f"{Color.WARNING}Enter 'y' or 'n'.{Color.ENDC}")
