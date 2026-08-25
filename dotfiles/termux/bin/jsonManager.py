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
        self.data = json_data
        self.max_values = max_values

    def _parse_path(self, path: str) -> List[Union[str, int]]:
        """
        Parses a JSON path string into a list of keys and indices.
        Example: "users.0.posts" -> ["users", 0, "posts"]
        """
        parts = path.split('.')
        parsed = []
        for part in parts:
            if part.isdigit():
                parsed.append(int(part))
            else:
                parsed.append(part)
        return parsed

    def _get_list_at_path(self, path: str) -> List[str]:
        """
        Retrieves the list at the given JSON path.
        Raises KeyError or IndexError if path is invalid or not a list.
        """
        keys = self._parse_path(path)
        current = self.data
        for key in keys:
            if isinstance(current, list) and isinstance(key, int):
                current = current[key]
            elif isinstance(current, dict) and isinstance(key, str):
                current = current.get(key)
                if current is None:
                    raise KeyError(f"Key '{key}' not found in JSON data.")
            else:
                raise KeyError(f"Invalid key/index '{key}' for current data type.")
        if not isinstance(current, list):
            raise TypeError(f"Value at path '{path}' is not a list.")
        return current

    def _ensure_list_at_path(self, path: str) -> List[str]:
        """
        Ensures a list exists at the given JSON path and returns it.
        Creates nested dicts/lists if needed.
        """
        keys = self._parse_path(path)
        current = self.data
        for i, key in enumerate(keys):
            is_last = (i == len(keys) - 1)
            if isinstance(current, dict):
                if key not in current:
                    # If last key, create empty list, else dict
                    if is_last:
                        current[key] = []
                    else:
                        # Check next key if int -> list, else dict
                        next_key = keys[i + 1]
                        current[key] = [] if isinstance(next_key, int) else {}
                current = current[key]
            elif isinstance(current, list):
                if not isinstance(key, int):
                    raise KeyError(
                        f"Expected integer index in path at list level but got '{key}'."
                    )
                while len(current) <= key:
                    # Extend list with empty dicts or lists as needed
                    next_key = keys[i + 1] if i + 1 < len(keys) else None
                    if is_last:
                        current.append([])
                    else:
                        current.append([] if isinstance(next_key, int) else {})
                current = current[key]
            else:
                raise KeyError(f"Invalid path at '{key}'.")
        if not isinstance(current, list):
            raise TypeError(f"Value at path '{path}' is not a list.")
        return current

    def add_value(self, path: str, value: str):
        """
        Add a string value to the list at the given path.
        Removes the first item if max_values is reached (except for "excluded").
        """
        target_list = self._ensure_list_at_path(path)
        last_key = path.split('.')[-1]
        if last_key != "excluded" and self.max_values is not None:
            if len(target_list) >= self.max_values:
                target_list.pop(0)
        if value not in target_list:
            target_list.append(value)

    def remove_value(self, path: str, value: str):
        """
        Remove a string value from the list at the given path.
        """
        try:
            target_list = self._get_list_at_path(path)
            if value in target_list:
                target_list.remove(value)
        except (KeyError, IndexError, TypeError):
            pass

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
        try:
            target_list = self._get_list_at_path(path)
            target_list.clear()
        except (KeyError, IndexError, TypeError):
            pass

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
