import xml.etree.ElementTree as ET
import sys

def elements_equal(e1, e2):
    if e1.tag != e2.tag:
        return False
    if (e1.text or '').strip() != (e2.text or '').strip():
        return False
    if e1.attrib != e2.attrib:
        return False
    if len(e1) != len(e2):
        return False
    return all(elements_equal(c1, c2) for c1, c2 in zip(e1, e2))

def compare_elements(orig_elem, mod_elem, path=''):
    update = []

    # Compose full path for clarity in update XML
    current_path = f"{path}/{orig_elem.tag}" if path else orig_elem.tag

    # Compare attributes
    orig_attrib_keys = set(orig_elem.attrib.keys())
    mod_attrib_keys = set(mod_elem.attrib.keys())

    # Attributes added or modified
    for key in mod_attrib_keys:
        orig_val = orig_elem.attrib.get(key)
        mod_val = mod_elem.attrib.get(key)
        if orig_val != mod_val:
            update.append({
                'type': 'attrib_modified',
                'path': current_path,
                'name': key,
                'original': orig_val,
                'modified': mod_val
            })

    # Attributes removed
    for key in orig_attrib_keys - mod_attrib_keys:
        update.append({
            'type': 'attrib_removed',
            'path': current_path,
            'name': key,
            'original': orig_elem.attrib.get(key)
        })

    # Compare text content
    if (orig_elem.text or '').strip() != (mod_elem.text or '').strip():
        update.append({
            'type': 'text_modified',
            'path': current_path,
            'original': (orig_elem.text or '').strip(),
            'modified': (mod_elem.text or '').strip()
        })

    # Create dict for children for easy lookup by tag+attrib
    def key_func(elem):
        # Use tag and sorted attrib items as key
        attrib_key = tuple(sorted(elem.attrib.items()))
        return (elem.tag, attrib_key)

    orig_children = {}
    for c in orig_elem:
        orig_children.setdefault(c.tag, []).append(c)
    mod_children = {}
    for c in mod_elem:
        mod_children.setdefault(c.tag, []).append(c)

    # Handle children tags in original and modified
    all_tags = set(orig_children.keys()).union(set(mod_children.keys()))

    for tag in all_tags:
        orig_list = orig_children.get(tag, [])
        mod_list = mod_children.get(tag, [])

        # Match children by attributes (or exact position if attributes missing)
        max_len = max(len(orig_list), len(mod_list))
        for i in range(max_len):
            if i < len(orig_list) and i < len(mod_list):
                # Both exist, compare them recursively
                update.extend(compare_elements(orig_list[i], mod_list[i], current_path))
            elif i < len(orig_list):
                # Removed element
                removed_elem = orig_list[i]
                update.append({
                    'type': 'element_removed',
                    'path': f"{current_path}/{removed_elem.tag}",
                    'attrib': removed_elem.attrib,
                    'text': (removed_elem.text or '').strip()
                })
            else:
                # Added element
                added_elem = mod_list[i]
                update.append({
                    'type': 'element_added',
                    'path': f"{current_path}/{added_elem.tag}",
                    'attrib': added_elem.attrib,
                    'text': (added_elem.text or '').strip()
                })

    return update

def build_update_xml(updates):
    root = ET.Element('update')

    for upd in updates:
        t = upd['type']

        if t == 'attrib_modified':
            elem = ET.SubElement(root, 'attrib_modified', path=upd['path'], name=upd['name'])
            original = ET.SubElement(elem, 'original')
            original.text = upd['original'] if upd['original'] is not None else ''
            modified = ET.SubElement(elem, 'modified')
            modified.text = upd['modified'] if upd['modified'] is not None else ''

        elif t == 'attrib_removed':
            elem = ET.SubElement(root, 'attrib_removed', path=upd['path'], name=upd['name'])
            original = ET.SubElement(elem, 'original')
            original.text = upd['original'] if upd['original'] is not None else ''

        elif t == 'text_modified':
            elem = ET.SubElement(root, 'text_modified', path=upd['path'])
            original = ET.SubElement(elem, 'original')
            original.text = upd['original']
            modified = ET.SubElement(elem, 'modified')
            modified.text = upd['modified']

        elif t == 'element_added':
            elem = ET.SubElement(root, 'element_added', path=upd['path'])
            for k,v in upd['attrib'].items():
                elem.set(k, v)
            elem.text = upd['text']

        elif t == 'element_removed':
            elem = ET.SubElement(root, 'element_removed', path=upd['path'])
            for k,v in upd['attrib'].items():
                elem.set(k, v)
            elem.text = upd['text']

    return root

def main(original_file, modified_file, output_file):
    original_tree = ET.parse(original_file)
    original_root = original_tree.getroot()
    modified_tree = ET.parse(modified_file)
    modified_root = modified_tree.getroot()

    updates = compare_elements(original_root, modified_root)
    update_xml = build_update_xml(updates)
    tree = ET.ElementTree(update_xml)
    tree.write(output_file, encoding='utf-8', xml_declaration=True)
    print(f"Update file generated: {output_file}")

if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python generate_xml_update.py <original.xml> <modified.xml> <output_update.xml>")
        sys.exit(1)

    main(sys.argv[1], sys.argv[2], sys.argv[3])
