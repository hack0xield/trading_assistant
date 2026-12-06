"""Print the terminal's account as one JSON line. Runs only under Windows Python in Wine (D-4)."""

import json

import MetaTrader5 as mt5

TERMINAL = r"C:\Program Files\MetaTrader 5\terminal64.exe"


def main() -> None:
    if not mt5.initialize(path=TERMINAL, portable=True, timeout=10_000):
        print(json.dumps({"connected": False, "error": list(mt5.last_error())}))
        return
    try:
        terminal, account = mt5.terminal_info(), mt5.account_info()
        connected = bool(terminal and terminal.connected and account and account.login)
        print(
            json.dumps(
                {
                    "connected": connected,
                    "login": account.login if account else None,
                    "server": account.server if account else None,
                    "trade_mode": account.trade_mode if account else None,
                    "build": terminal.build if terminal else None,
                }
            )
        )
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
