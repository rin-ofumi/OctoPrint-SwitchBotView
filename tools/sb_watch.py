#!/usr/bin/env python3
# coding=utf-8
"""パッシブ受信の受信間隔を実測する調査用スクリプト.

「設定画面の行が数分に一度しか更新されない」といった場合に、
本当に受信間隔が長いのか、それともプラグイン側で止まっているのかを切り分ける。

    source ~/oprint/bin/activate
    python tools/sb_watch.py                       全 SwitchBot を 180 秒観測
    python tools/sb_watch.py 300                   秒数を指定
    python tools/sb_watch.py 300 E3:E6:17:6E:2B:E4 特定の MAC のみ詳細表示

このスクリプトはプラグインと同じパッシブ設定で受信するだけで、
SwitchBot へ問い合わせは一切送らない。
"""

import asyncio
import importlib.util
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_MODULE_PATH = os.path.join(_HERE, os.pardir, "octoprint_switchbotview", "switchbot_ble.py")

_spec = importlib.util.spec_from_file_location("switchbot_ble", _MODULE_PATH)
switchbot_ble = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(switchbot_ble)

if switchbot_ble.BLEAK_IMPORT_ERROR is not None:
    print("bleak をインポートできません: {}".format(switchbot_ble.BLEAK_IMPORT_ERROR))
    sys.exit(1)

from bleak import BleakScanner  # noqa: E402

records = {}
start_time = None
focus = None


def callback(device, advertisement_data):
    reading = switchbot_ble.parse_advertisement(
        device.address, advertisement_data.local_name or device.name, advertisement_data
    )
    if reading is None:
        return

    now = time.monotonic()
    address = reading["address"]
    entry = records.setdefault(address, {"times": [], "last": None})
    if entry["last"] is not None:
        entry["times"].append(now - entry["last"])
    entry["last"] = now

    if focus and address == focus:
        elapsed = now - start_time
        gap = entry["times"][-1] if entry["times"] else 0.0
        print(
            "  {:>6.1f}s  受信  {:>5.1f}℃  {:>3}%  rssi {:>4}  （前回から {:.1f} 秒）".format(
                elapsed, reading["temperature"], reading["humidity"], reading["rssi"], gap
            )
        )


async def main(duration):
    global start_time

    scanner = BleakScanner(
        detection_callback=callback,
        scanning_mode="passive",
        bluez={"or_patterns": switchbot_ble.PASSIVE_OR_PATTERNS},
    )

    print("パッシブ受信で {} 秒間観測します。".format(duration))
    if focus:
        print("対象 MAC: {}".format(focus))
    print("")

    start_time = time.monotonic()
    await scanner.start()
    try:
        await asyncio.sleep(duration)
    finally:
        await scanner.stop()

    print("")
    print("================ 受信間隔の集計 ================")
    print("{:<20} {:>5} {:>8} {:>8} {:>8}".format("MAC アドレス", "回数", "最短", "平均", "最長"))
    print("-" * 54)

    if not records:
        print("1 件も受信できませんでした。")
        return

    for address in sorted(records, key=lambda a: -len(records[a]["times"])):
        gaps = records[address]["times"]
        count = len(gaps) + 1
        if gaps:
            print(
                "{:<20} {:>5} {:>7.1f}s {:>7.1f}s {:>7.1f}s".format(
                    address, count, min(gaps), sum(gaps) / len(gaps), max(gaps)
                )
            )
        else:
            print("{:<20} {:>5} {:>8} {:>8} {:>8}".format(address, count, "-", "-", "-"))

    print("")
    print("平均が数秒なら受信は正常です。数十秒〜数分ならパッシブスキャンの")
    print("受信窓が狭い可能性があります（BlueZ の ScanWindowAdvMonitor）。")


if __name__ == "__main__":
    duration = int(sys.argv[1]) if len(sys.argv) > 1 else 180
    if len(sys.argv) > 2:
        focus = sys.argv[2].strip().upper()
    asyncio.run(main(duration))
