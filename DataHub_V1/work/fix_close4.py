with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 直接在 close() 方法前面插入 close_bar_provider_router
marker = '    def close(self):'
if marker in content:
    new_method = '''    def close_bar_provider_router(self) -> None:
        router = getattr(self, '_bar_provider_router', None)
        if router is None:
            return
        close = getattr(router, 'close', None)
        if callable(close):
            close()

'''
    content = content.replace(marker, new_method + marker)
    print('Inserted close_bar_provider_router before close()')
else:
    print('close() marker not found')

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)
