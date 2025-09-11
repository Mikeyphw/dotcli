import xml.etree.ElementTree as ET
import sys

def apply_updates(original_file, update_file, output_file):
    # Parse the original XML
    tree = ET.parse(original_file)
    root = tree.getroot()

    # Parse the update XML
    update_tree = ET.parse(update_file)
    update_root = update_tree.getroot()

    # Helper function to find child by tag and attributes
    def find_child(parent, tag, attributes=None):
        for child in parent:
            if child.tag == tag:
                if attributes is None or all(child.attrib.get(k) == v for k, v in attributes.items()):
                    return child
        return None

    # Apply updates
    for change in update_root:
        tag = change.attrib.get('name')
        if change.tag == 'added':
            # Only add if element with tag does not exist
            if not find_child(root, tag):
                new_element = ET.Element(tag)
                new_element.text = change.text
                root.append(new_element)
                print(f"Added element <{tag}> with value: {change.text}")
            else:
                print(f"Skipped adding <{tag}> because it already exists")

        elif change.tag == 'modified':
            original_value = change.find('original').text if change.find('original') is not None else None
            modified_value = change.find('modified').text if change.find('modified') is not None else None
            target = find_child(root, tag)
            if target is not None:
                print(f"Modifying <{tag}> from '{target.text}' to '{modified_value}'")
                target.text = modified_value
            else:
                # Element not found, consider adding it
                new_element = ET.Element(tag)
                new_element.text = modified_value
                root.append(new_element)
                print(f"Element <{tag}> not found, added with value: {modified_value}")

        elif change.tag == 'removed':
            target = find_child(root, tag)
            if target is not None:
                root.remove(target)
                print(f"Removed element <{tag}>")
            else:
                print(f"Element <{tag}> not found for removal; skipping")

    # Write the updated XML to output file
    tree.write(output_file, encoding='utf-8', xml_declaration=True)
    print(f"Updated XML saved as {output_file}")

if __name__ == '__main__':
    if len(sys.argv) != 4:
        print("Usage: python apply_xml_update.py <original.xml> <update.xml> <output.xml>")
        sys.exit(1)

    original_file = sys.argv[1]
    update_file = sys.argv[2]
    output_file = sys.argv[3]

    apply_updates(original_file, update_file, output_file)
