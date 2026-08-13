#!/usr/bin/env python3
# coding=utf-8
"""パッシブ受信で届く SwitchBot の電文を生のまま表示する調査用スクリプト.

パッシブ受信ではサービスデータが届かず、メーカーデータだけが届くことが
分かったため、そのメーカーデータに何が入っているかを確認する。

    source ~/oprint/bin/activate
    python tools/sb_hex.py

20 秒間受信し、SwitchBot（Company ID 0x0969 = 2409）の電文を
機器ごとに 1 件ずつ 16 進数で表示する。出力をそのまま報告すればよい。
"""

import asyncio
import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_MODULE_PATH = os.path.join(_HERE, os.pardir, "octoprint_switchbotview", "switchbot_ble.py")

_spec = importlib.util.spec_from_file_location("switchbot_ble", _MODULE_PATH)
switchbot_ble = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(switchbot_ble)

if switchbot_ble.BLEAK_IMPORT_ERROR is not None:
    print("bleak をインポートできません: {}".format(switchbot_ble.BLEAK_IMPORT_ERROR))
    sys.exit(1)

from bleak import BleakScanner  # noqa: E402

SWITCHBOT_COMPANY_ID = 2409

seen = {}


def hexdump(data):
    if data is None:
        return "-"
    return " ".join("{:02x}".format(b) for b in data)


def callback(device, advertisement_data):
    mfr = (advertisement_data.manufacturer_data or {}).get(SWITCHBOT_COMPANY_ID)
    if mfr is None:
        return
    if device.address in seen:
        return

    service_data = advertisement_data.service_data or {}
    seen[device.address] = True

    print("")
    print("{}  rssi={}".format(device.address, getattr(advertisement_data, "rssi", None)))
    print("  local_name    : {}".format(advertisement_data.local_name or device.name or "-"))
    print("  mfr_data(2409): len={:<3} {}".format(len(mfr), hexdump(mfr)))
    if service_data:
        for uuid, data in service_data.items():
            print("  service_data  : {} len={:<3} {}".format(uuid, len(data), hexdump(data)))
    else:
        print("  service_data  : （なし）")


async def main(duration):
    scanner = BleakScanner(
        detection_callback=callback,
        scanning_mode="passive",
        bluez={"or_patterns": switchbot_ble.PASSIVE_OR_PATTERNS},
    )
    print("パッシブ受信で {} 秒間、SwitchBot の電文を収集します...".format(duration))
    await scanner.start()
    try:
        await asyncio.sleep(duration)
    finally:
        await scanner.stop()

    print("")
    print("SwitchBot 機器 {} 台分を表示しました。".format(len(seen)))
    print("お手元の温湿度計が表示している温度・湿度も併せて報告してください。")


if __name__ == "__main__":
    duration = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    asyncio.run(main(duration))
