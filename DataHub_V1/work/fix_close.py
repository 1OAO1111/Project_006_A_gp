with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 在 close() 方法之前插入 close_bar_provider_router
old_close = '''    def close(self) -> None:
        \"\"\"
        Close DataHub resources.
        \"\"\"
        close_error: BaseException | None = None'''

new_close = '''    def close_bar_provider_router(self) -> None:
        \"\"\"
        Close the sidecar bar provider router if it exposes close().
        \"\"\"
        router = self._bar_provider_router
        if router is None:
            return
        close = getattr(router, 'close', None)
        if callable(close):
            close()

    def close(self) -> None:
        \"\"\"
        Close DataHub resources.
        \"\"\"
        close_error: BaseException | None = None'''

content = content.replace(old_close, new_close)

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Added close_bar_provider_router method')
