#!/usr/bin/env python3
# coding=utf-8
"""BLE 受信の切り分け用の診断スクリプト.

パッシブ受信で何も拾えない場合に、どこで止まっているのかを特定するために使う。
3 つの条件で順番にスキャンし、結果を比較する。

    source ~/oprint/bin/activate
    python tools/sb_diag.py

所要時間はおよそ 80 秒。最後に出るサマリをそのまま貼り付ければ切り分けできる。

  フェーズ A: パッシブ + SwitchBot 絞り込み  … 本番と同じ条件
  フェーズ B: パッシブ + 汎用の絞り込み      … パッシブ自体が動くか
  フェーズ C: アクティブ                     … BLE 受信自体が動くか（診断専用）
"""

import asyncio
import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_MODULE_PATH = os.path.join(_HERE, os.pardir, "octoprint_switchbotview", "switchbot_ble.py")

if not os.path.exists(_MODULE_PATH):
    print("解析モジュールが見つかりません: {}".format(_MODULE_PATH))
    sys.exit(1)

_spec = importlib.util.spec_from_file_location("switchbot_ble", _MODULE_PATH)
switchbot_ble = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(switchbot_ble)

if switchbot_ble.BLEAK_IMPORT_ERROR is not None:
    print("bleak をインポートできません: {}".format(switchbot_ble.BLEAK_IMPORT_ERROR))
    print("    source ~/oprint/bin/activate")
    sys.exit(1)

import bleak  # noqa: E402
from bleak import BleakScanner  # noqa: E402

# ほとんどの BLE 機器が載せている Flags(0x01) を狙った汎用パターン。
# SwitchBot は載せていない可能性があるが、「パッシブ受信の経路自体が
# 生きているか」を確かめる目的なので、何か 1 件でも届けばよい。
BROAD_PATTERNS = [
    (0, 0x01, b"\x06"),
    (0, 0x01, b"\x1a"),
    (0, 0x01, b"\x02"),
    (0, 0x01, b"\x04"),
    (0, 0x01, b"\x05"),
    (0, 0x09, b""),
]


class Collector(object):
    def __init__(self, label):
        self.label = label
        self.hits = 0
        self.addresses = set()
        self.switchbots = {}
        self.samples = []

    def callback(self, device, advertisement_data):
        self.hits += 1
        self.addresses.add(device.address)

        if len(self.samples) < 5:
            self.samples.append(
                {
                    "address": device.address,
                    "sd": sorted((advertisement_data.service_data or {}).keys()),
                    "md": sorted((advertisement_data.manufacturer_data or {}).keys()),
                    "rssi": getattr(advertisement_data, "rssi", None),
                }
            )

        try:
            reading = switchbot_ble.parse_advertisement(
                device.address, advertisement_data.local_name or device.name, advertisement_data
            )
        except Exception:
            reading = None

        if reading is not None:
            self.switchbots[reading["address"]] = reading


async def run_phase(label, duration, mode, or_patterns):
    collector = Collector(label)
    kwargs = {"detection_callback": collector.callback, "scanning_mode": mode}
    if or_patterns is not None:
        kwargs["bluez"] = {"or_patterns": or_patterns}

    print("")
    print("=== {} ({} 秒 / mode={}) ===".format(label, duration, mode))

    try:
        scanner = BleakScanner(**kwargs)
        await scanner.start()
        try:
            await asyncio.sleep(duration)
        finally:
            await scanner.stop()
    except Exception as exc:
        print("  失敗: {}: {}".format(type(exc).__name__, exc))
        collector.error = "{}: {}".format(type(exc).__name__, exc)
        return collector

    collector.error = None
    print(
        "  受信 {} 件 / 機器 {} 台 / SwitchBot {} 台".format(
            collector.hits, len(collector.addresses), len(collector.switchbots)
        )
    )
    for sample in collector.samples:
        print(
            "    {}  service_data={}  mfr_data={}  rssi={}".format(
                sample["address"], sample["sd"], sample["md"], sample["rssi"]
            )
        )
    return collector


async def main():
    print("bleak version : {}".format(getattr(bleak, "__version__", "unknown")))
    print("patterns      : {}".format(switchbot_ble.PASSIVE_OR_PATTERNS))

    a = await run_phase(
        "A: パッシブ + SwitchBot 絞り込み", 30, "passive", switchbot_ble.PASSIVE_OR_PATTERNS
    )
    b = await run_phase("B: パッシブ + 汎用の絞り込み", 25, "passive", BROAD_PATTERNS)
    c = await run_phase("C: アクティブ（診断専用）", 25, "active", None)

    print("")
    print("================ サマリ ================")
    for phase in (a, b, c):
        if phase.error:
            print("{:<34} エラー: {}".format(phase.label, phase.error))
        else:
            print(
                "{:<34} 受信 {:>4} / 機器 {:>3} / SwitchBot {:>2}".format(
                    phase.label, phase.hits, len(phase.addresses), len(phase.switchbots)
                )
            )
    print("========================================")
    print("")

    if a.switchbots:
        print("判定: 正常に受信できています。プラグイン側の設定を確認してください。")
    elif b.hits and not a.hits:
        print("判定: パッシブ受信は動作。SwitchBot 向けの絞り込み条件が一致していません。")
    elif not b.hits and c.hits:
        print("判定: パッシブ受信が機能していません。BlueZ / カーネル側の問題です。")
    elif not c.hits:
        print("判定: BLE 受信自体ができていません。アダプタや権限を確認してください。")
    else:
        print("判定: 上記サマリをそのまま報告してください。")


if __name__ == "__main__":
    asyncio.run(main())
