from lxml import etree

def get_unit_key(unit):
    """
    Return a key to identify the unit for matching:
    Priority: non-empty 'id' attribute > non-empty 'name' attribute > None
    """
    unit_id = unit.get("id")
    if unit_id and unit_id.strip():
        return ("id", unit_id.strip())

    unit_name = unit.get("name")
    if unit_name and unit_name.strip():
        return ("name", unit_name.strip())

    return None

def apply_update(original_xml_path, update_xml_path, output_xml_path):
    # Parse original and update XML files
    original_tree = etree.parse(original_xml_path)
    update_tree = etree.parse(update_xml_path)

    original_root = original_tree.getroot()
    update_root = update_tree.getroot()

    # Collect original units by key ("id" or "name")
    original_units_by_key = {}
    original_units_no_key = []
    # Gather both <unit> and <tech> elements (modify this as needed for other tags)
    original_candidates = original_root.findall(".//unit") + original_root.findall(".//tech")
    for elem in original_candidates:
        key = get_unit_key(elem)
        if key is not None:
            original_units_by_key[key] = elem
        else:
            original_units_no_key.append(elem)

    no_key_index = 0
    # Gather update elements similarly
    update_candidates = update_root.findall(".//unit") + update_root.findall(".//tech")

    for upd_elem in update_candidates:
        key = get_unit_key(upd_elem)
        orig_elem = None

        if key is not None:
            orig_elem = original_units_by_key.get(key)
        else:
            if no_key_index < len(original_units_no_key):
                orig_elem = original_units_no_key[no_key_index]
            no_key_index += 1

        if orig_elem is not None:
            parent = orig_elem.getparent()
            if parent is not None:
                parent.replace(orig_elem, upd_elem)
        else:
            # Append new elements directly under the root (or adjust where appropriate)
            original_root.append(upd_elem)

    # Write the merged XML tree to output file
    original_tree.write(output_xml_path, pretty_print=True, xml_declaration=True, encoding="UTF-8")

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Apply update XML to original XML with flexible matching.")
    parser.add_argument("original_xml", help="Path to original XML file")
    parser.add_argument("update_xml", help="Path to update XML file")
    parser.add_argument("output_xml", help="Path to write merged output XML file")

    args = parser.parse_args()

    apply_update(args.original_xml, args.update_xml, args.output_xml)
    print(f"Updated XML saved to {args.output_xml}")
