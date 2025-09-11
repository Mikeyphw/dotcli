import os
import sys
from lxml import etree

def find_element_by_path(root, path):
    """
    Locate element in XML tree by XPath-like path, including attribute predicates.
    Returns first matching element or None.
    """
    try:
        results = root.xpath(path)
    except etree.XPathEvalError as e:
        print(f"Invalid XPath '{path}': {e}")
        return None
    if results:
        return results[0]
    return None

def find_element_by_path(root, path):
    """
    Locate element in XML tree by XPath-like path, including attribute predicates.
    Returns first matching element or None.
    """
    try:
        results = root.xpath(path)
    except etree.XPathEvalError as e:
        print(f"Invalid XPath '{path}': {e}")
        return None
    if results:
        return results[0]
    return None

def apply_update_to_element(root, update_elem):
    t = update_elem.tag
    path = update_elem.attrib.get('path')
    if not path:
        print("No path attribute in update element, skipping.")
        return

    if t == 'element_added':
        # Get parent path and the new element tag
        parts = path.rstrip('/').rsplit('/', 1)
        if len(parts) == 2:
            parent_path, new_tag_with_pred = parts
        else:
            parent_path, new_tag_with_pred = '', path
        new_tag = clean_tag(new_tag_with_pred)

        # Debugging output for the parent path
        print(f"Looking for parent element at path: {parent_path}")
        parent = find_element_by_path(root, parent_path) if parent_path else root

        if parent is None:
            print(f"Parent element {parent_path} not found for adding element {new_tag_with_pred}, adding to root.")
            parent = root

        # Create new element and set attributes excluding 'path'
        new_elem = etree.Element(new_tag)
        for k, v in update_elem.attrib.items():
            if k != 'path':
                new_elem.set(k, v)
        new_elem.text = update_elem.text
        print(f"Adding new element <{new_tag}> under {parent_path or 'root'}")
        parent.append(new_elem)

def apply_update_file(original_path, update_path, output_path, missing_files_set):
    if not os.path.exists(original_path):
        missing_files_set.add(os.path.basename(original_path))
        print(f"Original file {os.path.basename(original_path)} not found for update {os.path.basename(update_path)}.")
        return

    try:
        tree = etree.parse(original_path)
        root = tree.getroot()
        update_tree = etree.parse(update_path)
        update_root = update_tree.getroot()

        for update_elem in update_root:
            apply_update_to_element(root, update_elem)

        tree.write(output_path, pretty_print=True, xml_declaration=True, encoding='UTF-8')
        print(f"Applied updates for {os.path.basename(original_path)} -> {os.path.basename(output_path)}")
    except Exception as e:
        print(f"Error applying update {os.path.basename(update_path)} to {os.path.basename(original_path)}: {e}")

def main(original_folder, updates_folder, output_folder):
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    missing_files = set()
    update_files = [f for f in os.listdir(updates_folder) if f.endswith('_update.xml')]

    for update_file in update_files:
        base_name = update_file[:-11] + '.xml'  # remove '_update.xml'

        orig_path = os.path.join(original_folder, base_name)
        update_path = os.path.join(updates_folder, update_file)
        output_path = os.path.join(output_folder, base_name)

        apply_update_file(orig_path, update_path, output_path, missing_files)

    if missing_files:
        print("\nSummary: The following original files were NOT found:")
        for f in sorted(missing_files):
            print(f" - {f}")
    else:
        print("\nAll original files were found and processed.")

if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python apply_updates_folder.py <original_folder> <updates_folder> <output_folder>")
        sys.exit(1)

    main(sys.argv[1], sys.argv[2], sys.argv[3])
