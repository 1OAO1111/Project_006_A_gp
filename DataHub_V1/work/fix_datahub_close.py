with open('src/datahub.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. 修 close_bar_provider_router - 用 getattr 安全获取
old_close_bar = '''    def close_bar_provider_router(self) -> None:
        \"\"\"
        Close the sidecar bar provider router if it exposes close().
        \"\"\"
        router = self._bar_provider_router
        if router is None:
            return
        close = getattr(router, 'close', None)
        if callable(close):
            close()'''

new_close_bar = '''    def close_bar_provider_router(self) -> None:
        router = getattr(self, '_bar_provider_router', None)

        if router is None:
            return

        close = getattr(router, 'close', None)

        if callable(close):
            close()'''

content = content.replace(old_close_bar, new_close_bar)

# 2. 修 close() - 把 close_bar_provider_router() 移进来，baostock_client 放最后
old_close = '''    def close(self) -> None:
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
            raise close_error'''

new_close = '''    def close(self) -> None:
        if hasattr(self, 'sector_manager') and self.sector_manager is not None:
            self.sector_manager.close()

        if hasattr(self, '_industry_sector_manager') and self._industry_sector_manager is not None:
            self._industry_sector_manager.close()

        self.close_bar_provider_router()

        if hasattr(self, 'baostock_client'):
            self.baostock_client.close()'''

content = content.replace(old_close, new_close)

with open('src/datahub.py', 'w', encoding='utf-8') as f:
    f.write(content)

print('Fixed close_bar_provider_router and close')
