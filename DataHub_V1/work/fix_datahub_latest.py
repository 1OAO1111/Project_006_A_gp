import os

base = r'D:\Workspace\Projects\Project_006_A_gp\DataHub_V1'
work = os.path.join(base, 'work')

# Read methods file
methods_path = os.path.join(base, 'GPT????', 'datahub_latest_update_methods.py')
with open(methods_path, 'r', encoding='utf-8') as f:
    methods_text = f.read()

# Read datahub.py
dh_path = os.path.join(base, 'src', 'datahub.py')
with open(dh_path, 'r', encoding='utf-8') as f:
    dh_text = f.read()

# Find insertion point
marker = '    def _fetch_one_range('
idx = dh_text.index(marker)

# Parse methods and indent
lines = methods_text.split(chr(10))
cleaned = []
in_method = False
skip_header = True
for line in lines:
    if skip_header:
        stripped = line.strip()
        if stripped.startswith('from ') or stripped.startswith('import '):
            continue
        if stripped.startswith('"""') or stripped.startswith('''''):
            continue
        if stripped.startswith('def ') or stripped.startswith('class '):
            skip_header = False
            in_method = True
        continue

    if line.startswith('def ') or line.startswith('    def '):
        cleaned.append('    ' + line.lstrip())
    elif in_method and line.strip():
        if line.startswith('        '):
            cleaned.append('        ' + line.lstrip())
        elif line.startswith('    def ') or line.startswith('def '):
            cleaned.append('    ' + line.lstrip())
        else:
            cleaned.append('        ' + line)
    elif line.strip() == '':
        cleaned.append('')

final = chr(10).join(cleaned)
while chr(10)*3 in final:
    final = final.replace(chr(10)*3, chr(10)*2)

insertion = chr(10) + final + chr(10)
dh_text = dh_text[:idx] + insertion + dh_text[idx:]

with open(dh_path, 'w', encoding='utf-8') as f:
    f.write(dh_text)
print('Methods inserted successfully')