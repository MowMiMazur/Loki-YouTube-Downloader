"""Loki — YouTube Downloader. Entry point; logic lives in the loki package."""

import sys


def main() -> int:
    # `Loki.exe --self-test <report.json>`: run by the updater on a freshly
    # downloaded version before it replaces this one. No window, no side effects.
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        from loki.updater import self_test

        return self_test(sys.argv[2])

    from loki.updater import boot

    try:
        if boot():      # a failing new version rolled itself back and restarted
            return 0
    except Exception:   # noqa: BLE001 — the updater must never keep the app from starting
        pass

    from loki.app import run

    # `--update-now`: restarted as administrator to install an update.
    run(update_now="--update-now" in sys.argv[1:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
