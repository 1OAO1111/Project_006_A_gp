with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

old_close = '''    def close(self):
        if hasattr(self, 'sector_manager') and self.sector_manager is not None:
            self.sector_manager.close()

        if hasattr(self, '_industry_sector_manager') and self._industry_sector_manager is not None:
            self._industry_sector_manager.close()

        if hasattr(self, '_bar_provider_router') and self._bar_provider_router is not None:
            close = getattr(self._bar_provider_router, 'close', None)
            if callable(close):
                close()

        if hasattr(self, 'baostock_client'):
            self.baostock_client.close()'''

new_close = '''    def close_bar_provider_router(self) -> None:
        router = getattr(self, '_bar_provider_router', None)
        if router is None:
            return
        close = getattr(router, 'close', None)
        if callable(close):
            close()

    def close(self):
        if hasattr(self, 'sector_manager') and self.sector_manager is not None:
            self.sector_manager.close()

        if hasattr(self, '_industry_sector_manager') and self._industry_sector_manager is not None:
            self._industry_sector_manager.close()

        self.close_bar_provider_router()

        if hasattr(self, 'baostock_client'):
            self.baostock_client.close()'''

if old_close in content:
    content = content.replace(old_close, new_close)
    print('OK: replaced')
else:
    print('NOT FOUND')
    # Try with double quotes
    old_close2 = old_close.replace(\"'\", '\"')
    if old_close2 in content:
        content = content.replace(old_close2, new_close.replace(\"'\", '\"'))
        print('OK: replaced (double quotes)')
    else:
        print('STILL NOT FOUND')

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)
