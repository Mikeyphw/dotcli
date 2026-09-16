#!/usr/bin/env python3
import json

def atomic_write_text(path, text):
    import os, tempfile
    path = os.path.abspath(os.fspath(path))
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        raise
from typing import Any, List, Union


class JsonManager:
    def __init__(self, json_data: Union[dict, list], max_values: int = None):
        """
        Initialize with JSON data and optional max_values limit.

        :param json_data: JSON data as dict or list.
        :param max_values: Maximum number of values allowed per key (except "excluded").
        """
        if not isinstance(json_data, (dict, list)):
            raise TypeError("JSON root must be an object or array")
        if max_values is not None and (isinstance(max_values, bool) or max_values <= 0):
            raise ValueError("max_values must be a positive integer")
        self.data = json_data
        self.max_values = max_values

    def _parse_path(self, path: str) -> List[str]:
        """Split a dotted path without guessing whether numeric text is a dict key.

        Numeric segments are converted to indices only when traversing an actual list,
        so a dictionary key such as "123" remains addressable.
        """
        if not isinstance(path, str) or not path or any(part == "" for part in path.split(".")):
            raise ValueError("JSON path must contain non-empty dot-separated segments")
        return path.split(".")

    def _get_list_at_path(self, path: str) -> List[str]:
        keys = self._parse_path(path)
        current = self.data
        for raw_key in keys:
            if isinstance(current, dict):
                if raw_key not in current:
                    raise KeyError(f"Key {raw_key!r} not found in JSON data.")
                current = current[raw_key]
            elif isinstance(current, list):
                if not raw_key.isdigit():
                    raise KeyError(f"Expected integer list index, got {raw_key!r}.")
                index = int(raw_key)
                try:
                    current = current[index]
                except IndexError as exc:
                    raise IndexError(f"List index out of range: {index}") from exc
            else:
                raise KeyError(f"Invalid path segment {raw_key!r} for scalar value.")
        if not isinstance(current, list):
            raise TypeError(f"Value at path {path!r} is not a list.")
        return current

    def _ensure_list_at_path(self, path: str) -> List[str]:
        keys = self._parse_path(path)
        current = self.data
        for i, raw_key in enumerate(keys):
            is_last = i == len(keys) - 1
            if isinstance(current, dict):
                if raw_key not in current:
                    if is_last:
                        current[raw_key] = []
                    else:
                        next_key = keys[i + 1]
                        current[raw_key] = [] if next_key.isdigit() else {}
                current = current[raw_key]
            elif isinstance(current, list):
                if not raw_key.isdigit():
                    raise KeyError(f"Expected integer list index, got {raw_key!r}.")
                index = int(raw_key)
                while len(current) <= index:
                    next_key = keys[i + 1] if not is_last else None
                    current.append([] if is_last or (next_key and next_key.isdigit()) else {})
                current = current[index]
            else:
                raise KeyError(f"Invalid path segment {raw_key!r} for scalar value.")
        if not isinstance(current, list):
            raise TypeError(f"Value at path {path!r} is not a list.")
        return current

    def add_value(self, path: str, value: str):
        """
        Add a string value to the list at the given path.
        Removes the first item if max_values is reached (except for "excluded").
        """
        target_list = self._ensure_list_at_path(path)
        if value in target_list:
            return
        last_key = path.split('.')[-1]
        if last_key != "excluded" and self.max_values is not None and len(target_list) >= self.max_values:
            target_list.pop(0)
        target_list.append(value)

    def remove_value(self, path: str, value: str):
        """
        Remove a string value from the list at the given path.
        """
        target_list = self._get_list_at_path(path)
        if value in target_list:
            target_list.remove(value)

    def contains_value(self, path: str, value: str) -> bool:
        """
        Check if the list at the given path contains the string value.
        """
        try:
            target_list = self._get_list_at_path(path)
            return value in target_list
        except (KeyError, IndexError, TypeError):
            return False

    def clear_values(self, path: str):
        """
        Clear all values in the list at the given path.
        """
        target_list = self._get_list_at_path(path)
        target_list.clear()

    def to_json(self) -> str:
        """
        Return the JSON data as pretty-printed string.
        """
        return json.dumps(self.data, indent=4)


def execute_operation(
    json_data: Union[dict, list],
    operation: str,
    path: str,
    value: str = None,
    max_values: int = None,
) -> Union[str, bool, None]:
    """
    Execute an operation on the json_data at the given JSON path.

    :param json_data: The JSON data as a dict or list.
    :param operation: One of "add", "remove", "contains", "clear".
    :param path: JSON path string to the key (dot notation with numeric indices).
    :param value: The string value to add or remove (required for add/remove/contains).
    :param max_values: Optional maximum number of values allowed per key (except "excluded").
    :return: For "contains", returns bool; for others, returns None.
    """
    manager = JsonManager(json_data, max_values=max_values)

    if operation == "add":
        if value is None:
            raise ValueError("Value must be provided for add operation.")
        manager.add_value(path, value)
        return None

    elif operation == "remove":
        if value is None:
            raise ValueError("Value must be provided for remove operation.")
        manager.remove_value(path, value)
        return None

    elif operation == "contains":
        if value is None:
            raise ValueError("Value must be provided for contains operation.")
        return manager.contains_value(path, value)

    elif operation == "clear":
        manager.clear_values(path)
        return None

    else:
        raise ValueError(f"Unknown operation: {operation}")


if __name__ == "__main__":
    import argparse
    import sys
    import os

    parser = argparse.ArgumentParser(
        description="Operate on JSON lists by path with max length limit."
    )
    parser.add_argument("jsonfile", help="Input JSON file path")
    parser.add_argument(
        "operation", choices=["add", "remove", "contains", "clear"], help="Operation to perform"
    )
    parser.add_argument("path", help="Dot notation JSON path (e.g. users.0.tags)")
    parser.add_argument("--value", help="Value for add/remove/contains operations")
    parser.add_argument(
        "--max", type=int, default=None, help="Maximum number of values per key (except 'excluded')"
    )
    parser.add_argument(
        "--contains-output", help="Optional file for contains result; stdout is always emitted"
    )
    args = parser.parse_args()

    # Load JSON file
    try:
        with open(args.jsonfile, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"Error loading JSON file: {e}")
        sys.exit(1)

    # Run operation with exception handling
    try:
        result = execute_operation(
            json_data=data,
            operation=args.operation,
            path=args.path,
            value=args.value,
            max_values=args.max,
        )
    except Exception as e:
        print(f"Error executing operation: {e}")
        sys.exit(1)

    if args.operation == "contains":
        rendered = str(result).lower()
        print(rendered)
        if args.contains_output:
            atomic_write_text(args.contains_output, rendered + "\n")
    else:
        try:
            atomic_write_text(args.jsonfile, json.dumps(data, indent=4) + "\n")
        except Exception as e:
            print(f"Error writing JSON file: {e}")
            sys.exit(1)
