import os
import sys
from lxml import etree

def compare_elements(orig_elem, mod_elem, path=''):
    update = []

    # Build identification for this element to append to path
    id_attr = orig_elem.attrib.get('id')
    name_attr_raw = orig_elem.attrib.get('name')
    name_attr = name_attr_raw.strip() if name_attr_raw else None
    if id_attr is not None:
        elem_identifier = f'{orig_elem.tag}[@id="{id_attr}"]'
    elif name_attr:
        elem_identifier = f'{orig_elem.tag}[@name="{name_attr}"]'  # Trim whitespace
    else:
        elem_identifier = orig_elem.tag

    current_path = f"{path}/{elem_identifier}" if path else elem_identifier

    # Compare attributes
    orig_attrib_keys = set(orig_elem.attrib.keys())
    mod_attrib_keys = set(mod_elem.attrib.keys())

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

    # Organize children by tag
    orig_children = {}
    for c in orig_elem:
        orig_children.setdefault(c.tag, []).append(c)
    mod_children = {}
    for c in mod_elem:
        mod_children.setdefault(c.tag, []).append(c)

    all_tags = set(orig_children.keys()).union(mod_children.keys())

    for tag in all_tags:
        orig_list = orig_children.get(tag, [])
        mod_list = mod_children.get(tag, [])
        max_len = max(len(orig_list), len(mod_list))

        for i in range(max_len):
            if i < len(orig_list) and i < len(mod_list):
                update.extend(compare_elements(orig_list[i], mod_list[i], current_path))
            elif i < len(orig_list):
                removed_elem = orig_list[i]
                removed_id = removed_elem.attrib.get('id')
                removed_name_raw = removed_elem.attrib.get('name')
                removed_name = removed_name_raw.strip() if removed_name_raw else None
                if removed_id is not None:
                    removed_path = f"{current_path}/{removed_elem.tag}[@id=\"{removed_id}\"]"
                elif removed_name:
                    removed_path = f"{current_path}/{removed_elem.tag}[@name=\"{removed_name}\"]"
                else:
                    removed_path = f"{current_path}/{removed_elem.tag}"
                update.append({
                    'type': 'element_removed',
                    'path': removed_path,
                    'attrib': dict(removed_elem.attrib),
                    'text': (removed_elem.text or '').strip()
                })
            else:
                added_elem = mod_list[i]
                added_id = added_elem.attrib.get('id', '')
                added_name_raw = added_elem.attrib.get('name', added_elem.text or '')
                added_name = added_name_raw.strip() if isinstance(added_name_raw, str) else ''
                if added_id:
                    added_path = f"{current_path}/{added_elem.tag}[@id=\"{added_id}\"]"
                elif added_name:
                    added_path = f"{current_path}/{added_elem.tag}[@name=\"{added_name}\"]"
                else:
                    added_path = f"{current_path}/{added_elem.tag}"
                update.append({
                    'type': 'element_added',
                    'path': added_path,
                    'attrib': dict(added_elem.attrib),
                    'text': (added_elem.text or '').strip(),
                    'id': added_id,
                    'name': added_name
                })

    return update

def build_update_xml(updates):
    root = etree.Element('update')

    for upd in updates:
        t = upd['type']

        if t == 'attrib_modified':
            elem = etree.SubElement(root, 'attrib_modified', path=upd['path'], name=upd['name'])
            original = etree.SubElement(elem, 'original')
            original.text = upd['original'] if upd['original'] is not None else ''
            modified = etree.SubElement(elem, 'modified')
            modified.text = upd['modified'] if upd['modified'] is not None else ''

        elif t == 'attrib_removed':
            elem = etree.SubElement(root, 'attrib_removed', path=upd['path'], name=upd['name'])
            original = etree.SubElement(elem, 'original')
            original.text = upd['original'] if upd['original'] is not None else ''

        elif t == 'text_modified':
            elem = etree.SubElement(root, 'text_modified', path=upd['path'])
            original = etree.SubElement(elem, 'original')
            original.text = upd['original']
            modified = etree.SubElement(elem, 'modified')
            modified.text = upd['modified']

        elif t == 'element_added':
            elem = etree.SubElement(root, 'element_added', path=upd['path'])
            for k, v in upd['attrib'].items():
                elem.set(k, v)
            elem.text = upd['text']
            # Add id or name as attributes if they exist
            if upd.get('id'):
                elem.set('id', upd['id'])
            if upd.get('name'):
                elem.set('name', upd['name'])

        elif t == 'element_removed':
            elem = etree.SubElement(root, 'element_removed', path=upd['path'])
            for k, v in upd['attrib'].items():
                elem.set(k, v)
            elem.text = upd['text']

    return root

def generate_update_for_file(original_path, modified_path, output_path):
    try:
        original_tree = etree.parse(original_path)
        original_root = original_tree.getroot()
        modified_tree = etree.parse(modified_path)
        modified_root = modified_tree.getroot()

        updates = compare_elements(original_root, modified_root)
        if not updates:
            print(f"No differences found for {os.path.basename(original_path)}")
            return

        update_xml = build_update_xml(updates)
        update_tree = etree.ElementTree(update_xml)
        update_tree.write(output_path, pretty_print=True, xml_declaration=True, encoding='UTF-8')
        print(f"Update file created: {output_path}")
    except Exception as e:
        print(f"Error processing {original_path} and {modified_path}: {e}")

def main(original_folder, modified_folder, output_folder):
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    # List XML files in modified folder
    for filename in os.listdir(modified_folder):
        if filename.lower().endswith('.xml'):
            original_path = os.path.join(original_folder, filename)
            modified_path = os.path.join(modified_folder, filename)

            if os.path.exists(original_path):
                output_path = os.path.join(output_folder, filename.replace('.xml', '_update.xml'))
                generate_update_for_file(original_path, modified_path, output_path)
            else:
                print(f"Skipping {filename}, no matching original file found.")

if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python compare_folders_generate_updates.py <original_folder> <modified_folder> <output_folder>")
        sys.exit(1)

    main(sys.argv[1], sys.argv[2], sys.argv[3])
