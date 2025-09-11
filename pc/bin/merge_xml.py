def apply_modifications(original, mod_a, mod_b):
    """Apply modifications from mod_b to mod_a based on the original."""
    for unit in mod_b.findall('unit'):
        unit_name = unit.get('name')
        original_unit = original.find(f"unit[@name='{unit_name}']")

        if original_unit is not None:
            # Compare and apply differences from original to mod_b
            for child in original_unit:
                if not isinstance(child, etree.Element):
                    print(f"Skipping non-element child: {child}")
                    continue

                mod_b_child = unit.find(child.tag)
                if mod_b_child is None:
                    # If the child does not exist in mod_b, add it
                    unit.append(child)
                else:
                    # If the child exists, check if it needs to be updated
                    if (child.text or '').strip() != (mod_b_child.text or '').strip():
                        mod_b_child.text = child.text
                    # Update or add attributes if necessary
                    for attr in child.attrib:
                        mod_b_child.set(attr, child.attrib[attr])

            # Handle flags
            original_flags = {flag.text for flag in original_unit.findall('flag')}
            mod_b_flags = {flag.text for flag in unit.findall('flag')}
            for flag_text in original_flags:
                if flag_text not in mod_b_flags:
                    flag_element = etree.Element('flag')
                    flag_element.text = flag_text
                    unit.append(flag_element)

            # Handle actions
            for action in original_unit.findall('action'):
                action_name = action.get('name')
                mod_b_action = unit.find(f"action[@name='{action_name}']")
                if mod_b_action is None:
                    # If the action does not exist in mod_b, add it (deep copy)
                    unit.append(action)
                else:
                    # Update parameters of the action
                    for param in action.findall('param'):
                        param_name = param.get('name')
                        mod_b_param = mod_b_action.find(f"param[@name='{param_name}']")
                        if mod_b_param is None:
                            mod_b_action.append(param)
                        else:
                            # Update attributes of the param if needed
                            for attr in param.attrib:
                                mod_b_param.set(attr, param.attrib[attr])
