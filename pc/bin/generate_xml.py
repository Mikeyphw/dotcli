from lxml import etree

def get_unit_key(unit):
    """
    Return a key to identify the unit for matching:
    Priority: non-empty 'id' attribute > non-empty 'name' attribute > None
    This can be extended to include other attributes or child elements as needed.
    """
    unit_id = unit.get("id")
    if unit_id and unit_id.strip():
        return ("id", unit_id.strip())

    unit_name = unit.get("name")
    if unit_name and unit_name.strip():
        return ("name", unit_name.strip())

    # You can add more logic here to extract keys from child elements if needed
    return None

def generate_update_xml(original_xml_path, modified_xml_path, update_xml_path):
    # Parse the original and modified XML files
    original_tree = etree.parse(original_xml_path)
    modified_tree = etree.parse(modified_xml_path)

    # Get the root elements
    original_root = original_tree.getroot()
    modified_root = modified_tree.getroot()

    # Collect original units by key ("id" or "name")
    original_units_by_key = {}
    original_units_no_key = []

    for unit in original_root.findall(".//unit") + original_root.findall(".//tech"):
        key = get_unit_key(unit)
        if key is not None:
            original_units_by_key[key] = unit
        else:
            # For units without id and name, store in list (to match by index later)
            original_units_no_key.append(unit)

    # Prepare list for modified units without id or name to match by index
    modified_units_no_key = []

    # Create root for update XML
    update_root = etree.Element("updates")

    # For matching units without keys by position
    no_key_index = 0

    for mod_unit in modified_root.findall(".//unit") + modified_root.findall(".//tech"):
        key = get_unit_key(mod_unit)
        orig_unit = None

        if key is not None:
            orig_unit = original_units_by_key.get(key)
        else:
            # Match by position among units without keys
            if no_key_index < len(original_units_no_key):
                orig_unit = original_units_no_key[no_key_index]
            no_key_index += 1

        # If original unit not found, it is a new unit, add it as update
        if orig_unit is None:
            update_root.append(mod_unit)
            continue

        # Compare string serialization (pretty printed)
        orig_str = etree.tostring(orig_unit, pretty_print=True).decode('utf-8')
        mod_str = etree.tostring(mod_unit, pretty_print=True).decode('utf-8')

        if orig_str != mod_str:
            # Different unit content, add modified unit to updates
            update_root.append(mod_unit)

    # Write the update XML to file with declaration and pretty print
    update_tree = etree.ElementTree(update_root)
    update_tree.write(update_xml_path, pretty_print=True, xml_declaration=True, encoding="UTF-8")

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate update XML by comparing original and modified XML files.")
    parser.add_argument("original_xml", help="Path to the original XML file")
    parser.add_argument("modified_xml", help="Path to the modified XML file")
    parser.add_argument("output_update_xml", help="Path to save the generated update XML file")

    args = parser.parse_args()

    generate_update_xml(args.original_xml, args.modified_xml, args.output_update_xml)
    print(f"Update XML generated and saved to {args.output_update_xml}")
