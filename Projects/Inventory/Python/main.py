from pathlib import Path
from inventory import InventoryManager
from typing import List
from rich.console import Console
import sys
import os
import json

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


def load_valid_jsons() -> List[InventoryManager]:
    json_data_by_path = []
    directory = Path(INVENTORIES_PATH)

    for file_path in directory.glob("*.json"):
        try:
            content = file_path.read_text(encoding="utf-8")
            parsed_json = json.loads(content)
            json_data_by_path.append(
                InventoryManager(parsed_json=parsed_json, file_path=file_path))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue

    return json_data_by_path


def delete_inventory(inventory_managers: List[InventoryManager]):
    print(f"\n{Color.FAIL}🗑️ Delete Inventories{Color.ENDC}")
    inpt = input(
        "Enter inventory numbers to remove (space-separated), or 'all' to remove everything: ")
    inventories_ids = inpt.split()
    valid_inventories: List[InventoryManager] = []
    for id in inventories_ids:
        if id.lower() == 'all':
            valid_inventories = inventory_managers
            break
        try:
            id = int(id)
            if 0 <= id < len(inventory_managers):
                valid_inventories.append(inventory_managers[id])
        except ValueError:
            continue
    for valid_inv_man in valid_inventories:
        file_path = valid_inv_man.inventory_file_path
        for inventory_manager in inventory_managers:
            if inventory_manager.inventory_file_path == file_path:
                if file_path.exists():
                    file_path.unlink()
                    print(f"{Color.FAIL}✘ Removed '{file_path.stem}'{Color.ENDC}")


def show_inventories_page():
    console.clear()
    print(f"\n{Color.HEADER}📦 Inventory Manager{Color.ENDC}")
    inventory_managers: List[InventoryManager] = load_valid_jsons()
    while True:
        is_empty = len(inventory_managers) == 0
        options: List[str] = []

        if is_empty:
            options.append(
                f"{Color.WARNING}⚠️ Inventories list is empty.{Color.ENDC}")
        else:
            for i, inventory_manager in enumerate(inventory_managers):
                options.append(f"[{i}] - {inventory_manager.name}")

        index = InventoryManager.choose_list_entry(
            options, f"{Color.OKBLUE}📌 Choose an option{Color.ENDC}", title=f"\n{Color.BOLD}📋 Saved Inventories:{Color.ENDC}", addition_option=True, removal_option=not is_empty)
        if index is None:
            print(f"{Color.OKCYAN}👋 Goodbye!{Color.ENDC}")
            return
        if index == -1:
            create_inventory(inventory_managers)
            console.clear()
        elif index == -2:
            delete_inventory(inventory_managers)
            inventory_managers = load_valid_jsons()
            console.clear()
        else:
            console.clear()
            selected_inventory_manager = inventory_managers[index]
            print_inventory_content(selected_inventory_manager)


def create_inventory(inventory_managers: List[InventoryManager]):
    print(f"\n{Color.OKBLUE}🆕 Create New Inventory{Color.ENDC}")
    name = InventoryManager.input_string("Enter the inventory name")
    if name is None:
        return
    file_path = Path(INVENTORIES_PATH).joinpath(f"{name}.json")
    inventory_manager = InventoryManager(parsed_json={}, file_path=file_path)
    inventory_manager.save_inventory()
    print(f"{Color.OKGREEN}✔ Created '{name}'{Color.ENDC}")
    inventory_managers.append(inventory_manager)


def add_new_item_to_inventory(inventory_manager: InventoryManager):
    console.clear()
    print(f"\n{Color.OKBLUE}➕ Add Item to '{inventory_manager.name}'{Color.ENDC}")
    name = InventoryManager.input_string("Enter the item name")
    if name is None:
        return
    quantity = InventoryManager.input_string("Enter the item quantity", True)
    if quantity is None:
        return
    action_success = inventory_manager.do_add_item_action(
        item=name, quantity=int(quantity))
    if not action_success:
        print(f"{Color.FAIL}✘ Couldn't add '{name}'{Color.ENDC}")


def remove_item_from_inventory(inventory_manager: InventoryManager):
    print(
        f"\n{Color.FAIL}🗑️ Remove Items from '{inventory_manager.name}'{Color.ENDC}")
    inpt = input(
        "Enter item numbers to remove (space-separated), or 'all' to remove everything: ")
    item_ids = inpt.split()
    valid_items: List[str] = []
    for id in item_ids:
        if id.lower() == "all":
            valid_items = list(inventory_manager.inventory.keys())
            break
        try:
            id = int(id)
            if 0 <= id < len(inventory_manager.inventory):
                inventory = inventory_manager.inventory
                item = list(inventory.keys())[id]
                valid_items.append(item)
        except ValueError:
            continue
    for item in valid_items:
        inventory_manager.do_item_action(InventoryManager.ACTION_REMOVE, item)
        # print(f"{Color.FAIL}✘ Removed '{item}'{Color.ENDC}")


def print_inventory_content(inventory_manager: InventoryManager):
    while True:
        print(f"\n{Color.BOLD}📦 Inventory: {inventory_manager.name}{Color.ENDC}")
        print(f"{Color.OKCYAN}─────────────────────────────{Color.ENDC}")
        is_empty = len(inventory_manager.inventory) == 0
        options: List[str] = []

        if is_empty:
            options.append(
                f"{Color.WARNING}⚠️ This inventory is empty.{Color.ENDC}")
        else:
            for i, (item, quantity) in enumerate(inventory_manager.inventory.items()):
                options.append(f"[{i}] - {item}: {quantity} unit(s)")

        index = InventoryManager.choose_list_entry(
            options, f"{Color.OKBLUE}📌 Choose an option{Color.ENDC}", title=f"\n{Color.BOLD}Items:{Color.ENDC}", addition_option=True, removal_option=not is_empty)
        if index is None:
            console.clear()
            return
        if index == -1:
            add_new_item_to_inventory(inventory_manager)
        elif index == -2:
            remove_item_from_inventory(inventory_manager)
            console.clear()
        else:
            items = list(inventory_manager.inventory.keys())
            selected_item = items[index]
            inventory_manager.choose_item_action(selected_item)


def main() -> None:
    show_inventories_page()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print(
            "\n[bold yellow]Program interrupted. Exiting...[/bold yellow]")
        sys.exit(0)
