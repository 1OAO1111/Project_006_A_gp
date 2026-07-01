

def _is_transient_akshare_error(exc: Exception) -> bool:
    msg = str(exc)
    transient_keywords = [
        "Connection aborted",
        "Connection reset",
        "RemoteDisconnected",
        "Read timed out",
        "Max retries exceeded",
        "temporarily unavailable",
        "timed out",
        "\u83b7\u53d6\u884c\u4e1a",
        "\u6210\u5206\u80a1\u5931\u8d25",
    ]
    return any(keyword in msg for keyword in transient_keywords)
