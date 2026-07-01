with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 在 DataHubError 类之后添加
old_class = 'class DataHubError(Exception):\n    \"\"\"DataHub 统一异常。\"\"\"'
new_classes = '''class DataHubError(Exception):
    \"\"\"DataHub 统一异常。\"\"\"


class BarProviderRouterNotConfiguredError(RuntimeError):
    \"\"\"Raised when trying to enable bar provider router without a configured router.\"\"\"'''

content = content.replace(old_class, new_classes)

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Added BarProviderRouterNotConfiguredError')
