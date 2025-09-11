import os

import xml.etree.ElementTree as ET


def modify_xml_file(file_path):

    try:

        tree = ET.parse(file_path)

        root = tree.getroot()


        modified = False  # Flag to track if any modifications were made


        # Find all <power> elements

        for power in root.findall('.//power'):

            # Check if <recharges> exists

            recharges = power.find('recharges')

            if recharges is None:

                # If it doesn't exist, create it

                recharges = ET.Element('recharges')

                recharges.text = '5'  # Default value

                power.append(recharges)

                modified = True  # Set flag to True

                print(f'Added <recharges> to {file_path}')

            else:

                # If it exists, modify the value

                recharges.text = '10'  # New value

                modified = True  # Set flag to True

                print(f'Modified <recharges> in {file_path}')


            # Check if <rechargetime> exists

            rechargetime = power.find('rechargetime')

            if rechargetime is None:

                # If it doesn't exist, create it

                rechargetime = ET.Element('rechargetime')

                rechargetime.text = '120'  # Default value

                power.append(rechargetime)

                modified = True  # Set flag to True

                print(f'Added <rechargetime> to {file_path}')

            else:

                # If it exists, modify the value

                rechargetime.text = '150'  # New value

                modified = True  # Set flag to True

                print(f'Modified <rechargetime> in {file_path}')


        # Write changes back to the file only if modifications were made

        if modified:

            tree.write(file_path, encoding='utf-8', xml_declaration=True)

            print(f'Modified: {file_path}')

        else:

            print(f'No changes made to: {file_path}')


    except ET.ParseError as e:

        print(f'Error parsing {file_path}: {e}')

    except Exception as e:

        print(f'Error processing {file_path}: {e}')


def traverse_directory(directory):

    for root_dir, _, files in os.walk(directory):

        for file in files:

            if file.endswith('.xml'):

                file_path = os.path.join(root_dir, file)

                modify_xml_file(file_path)


# Usage

if __name__ == '__main__':

    folder_path = input("Enter the folder path containing XML files: ")

    traverse_directory(folder_path)
