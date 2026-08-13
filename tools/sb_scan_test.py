#!/usr/bin/env python3
# coding=utf-8
"""OctoPrint に入れる前の疎通確認用スクリプト.

Raspberry Pi 上で単体実行して、SwitchBot 温湿度計のアドバタイズを
受信・解析できるかを確認する。

    source ~/oprint/bin/activate
    python tools/sb_scan_test.py 60

第 1 引数はスキャン秒数（省略時 30 秒）。

第 2 引数に active を付けるとアクティブスキャンで試す。これは
「パッシブが駄目なだけなのか、BLE 受信自体が駄目なのか」を切り分けるための
診断専用モードで、SwitchBot にスキャン要求を送るため常用しないこと。

    python tools/sb_scan_test.py 30 active

OctoPrint 本体を読み込まずに済むよう、解析モジュールだけをファイル指定で
直接読み込んでいる（パッケージとして import すると octoprint_switchbotview/__init__.py
が実行され、flask や octoprint が必要になってしまうため）。
"""

import asyncio
import importlib.util
import logging
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_MODULE_PATH = os.path.join(_HERE, os.pardir, "octoprint_switchbotview", "switchbot_ble.py")

if not os.path.exists(_MODULE_PATH):
    print("解析モジュールが見つかりません: {}".format(_MODULE_PATH))
    print("このスクリプトはプロジェクトの tools/ フォルダに置いたまま実行してください。")
    sys.exit(1)

_spec = importlib.util.spec_from_file_location("switchbot_ble", _MODULE_PATH)
switchbot_ble = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(switchbot_ble)

if switchbot_ble.BLEAK_IMPORT_ERROR is not None:
    print("bleak をインポートできません: {}".format(switchbot_ble.BLEAK_IMPORT_ERROR))
    print("OctoPrint の仮想環境を有効にしてから実行してください:")
    print("    source ~/oprint/bin/activate")
    sys.exit(1)

from bleak import BleakScanner  # noqa: E402

parse_advertisement = switchbot_ble.parse_advertisement

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

seen = {}


def callback(device, advertisement_data):
    reading = parse_advertisement(
        device.address, advertisement_data.local_name or device.name, advertisement_data
    )
    if reading is None:
        return

    key = reading["address"]
    previous = seen.get(key)
    seen[key] = reading

    if (
        previous is None
        or previous["temperature"] != reading["temperature"]
        or previous["humidity"] != reading["humidity"]
    ):
        print(
            "{address}  {model:<14} {temperature:>6.1f}C  {humidity:>3}%  batt {battery}%  rssi {rssi}".format(
                **reading
            )
        )


async def main(duration, mode):
    kwargs = {"detection_callback": callback, "scanning_mode": mode}
    if mode == "passive":
        kwargs["bluez"] = {"or_patterns": switchbot_ble.PASSIVE_OR_PATTERNS}

    scanner = BleakScanner(**kwargs)
    print("{} 秒間スキャンします（モード: {}）...".format(duration, mode))
    await scanner.start()
    try:
        await asyncio.sleep(duration)
    finally:
        await scanner.stop()

    print("")
    if not seen:
        print("SwitchBot 温湿度計は見つかりませんでした。")
        print("  - hciconfig で hci0 が UP RUNNING になっているか")
        print("      sudo rfkill unblock bluetooth")
        print("      sudo hciconfig hci0 up")
        print("  - 電池が入っているか / 電波が届く距離か")
        print("  - 実行ユーザーが bluetooth グループに入っているか (id)")
        if mode == "passive":
            print("  - アクティブスキャンなら拾えるか（診断用）")
            print("      python tools/sb_scan_test.py 30 active")
    else:
        print("見つかったデバイス:")
        for address, reading in seen.items():
            print("  {}  {}".format(address, reading["model"]))


if __name__ == "__main__":
    duration = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    mode = "active" if len(sys.argv) > 2 and sys.argv[2] == "active" else "passive"

    if mode == "active":
        print("※ 診断用のアクティブスキャンです。SwitchBot へスキャン要求を送るため、")
        print("  常用は避けてください。")

    try:
        asyncio.run(main(duration, mode))
    except Exception as exc:
        text = str(exc)
        print("")
        print("スキャンに失敗しました: {}".format(text))
        if "experimental" in text:
            print("")
            print("パッシブ受信には bluetoothd の --experimental が必要です。")
            print("INSTALL.md の「4. パッシブ受信を有効にする」を実施してください。")
            print("現在の状態は次で確認できます:")
            print("    systemctl status bluetooth")
        else:
            print("hci0 が DOWN の場合は次を実行してから再試行してください:")
            print("    sudo rfkill unblock bluetooth")
            print("    sudo hciconfig hci0 up")
        sys.exit(1)
