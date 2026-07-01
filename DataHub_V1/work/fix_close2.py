with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 找到 close() 方法
insert_before = '''    def close(self) -> None:
        \"\"\"
        Close DataHub resources.
        \"\"\"
        close_error: BaseException | None = None

        try:
            if hasattr(self, 'sector_manager') and self.sector_manager is not None:
                self.sector_manager.close()

            if hasattr(self, '_industry_sector_manager') and self._industry_sector_manager is not None:
                self._industry_sector_manager.close()

            if hasattr(self, 'baostock_client'):
                self.baostock_client.close()

        except BaseException as exc:
            close_error = exc

        finally:
            try:
                self.close_bar_provider_router()
            except BaseException as exc:
                if close_error is None:
                    close_error = exc

        if close_error is not None:
            raise close_error

    def __enter__(self):'''

insert_text = '''    def close_bar_provider_router(self) -> None:
        router = getattr(self, '_bar_provider_router', None)

        if router is None:
            return

        close = getattr(router, 'close', None)

        if callable(close):
            close()

    def close(self) -> None:
        if hasattr(self, 'sector_manager') and self.sector_manager is not None:
            self.sector_manager.close()

        if hasattr(self, '_industry_sector_manager') and self._industry_sector_manager is not None:
            self._industry_sector_manager.close()

        self.close_bar_provider_router()

        if hasattr(self, 'baostock_client'):
            self.baostock_client.close()

    def __enter__(self):'''

if insert_before in content:
    content = content.replace(insert_before, insert_text)
    print('Replaced successfully')
else:
    print('Pattern NOT found!')
    # Debug: find close method
    idx = content.find('def close(self)')
    if idx >= 0:
        print(f'Found close() at index {idx}')
        print(repr(content[idx:idx+200]))
    else:
        print('close() not found either')

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)
