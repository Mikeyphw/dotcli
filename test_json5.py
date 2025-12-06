import json5

try:
    with open('/home/mike/.dotfiles/bin/dotsyncrc.json', 'r') as f:
        data = json5.load(f)
    print('Loaded successfully')
    print(data)
except Exception as e:
    print(f'Error: {e}')
