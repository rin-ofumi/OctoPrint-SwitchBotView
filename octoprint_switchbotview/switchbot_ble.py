# coding=utf-8
"""SwitchBot 温湿度計の BLE アドバタイズ受信・解析モジュール.

デバイスへの接続やペアリングは一切行わず、ブロードキャストされている
アドバタイズパケットを受信して解析するだけ。

アドバタイズの解析仕様（サービスデータ UUID、機種コード、温湿度のビット配置）は
pySwitchbot を参照した。実装コードは独自に書き起こしているが、電文フォーマットの
知識は同プロジェクトに拠っている。

    pySwitchbot - https://github.com/sblibs/pySwitchbot
    Copyright (c) Daniel Hjelseth Hoyer, MIT License

Copyright (C) 2026 rin-ofumi

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU Affero General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your option) any
later version. See the LICENSE file for the full license text.
"""

from __future__ import absolute_import, division, unicode_literals

import asyncio
import threading
import time

try:
    from .reception_monitor import ReceptionMonitor
except ImportError:  # tools/ の調査用スクリプトがこのファイルを単体で読み込む場合
    ReceptionMonitor = None

try:
    from bleak import BleakScanner

    BLEAK_IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - bleak 未インストール環境
    BleakScanner = None
    BLEAK_IMPORT_ERROR = exc

# bleak 3.0 でアダプタの指定方法が
#   BleakScanner(adapter="hci0")            … 非推奨
#   BleakScanner(bluez={"adapter": "hci0"}) … 新しい書き方
# に変わったので、どちらの bleak でも動くように実行時に判定する
try:
    from bleak.args.bluez import BlueZScannerArgs as _BlueZScannerArgs

    BLUEZ_ARGS_HAS_ADAPTER = "adapter" in getattr(_BlueZScannerArgs, "__annotations__", {})
except Exception:  # pragma: no cover - bleak < 3.0 など
    BLUEZ_ARGS_HAS_ADAPTER = False


# SwitchBot がサービスデータを載せる UUID（新仕様 fd3d / 旧仕様 0d00）
SERVICE_UUIDS = (
    "0000fd3d-0000-1000-8000-00805f9b34fb",
    "00000d00-0000-1000-8000-00805f9b34fb",
)

# メーカーデータの Company ID（SwitchBot は 0x0969 = 2409）
COMPANY_IDS = (2409, 741, 89)

# パッシブスキャン時に BlueZ の AdvertisementMonitor へ渡す絞り込みパターン。
# (先頭からのオフセット, アドバタイズデータ種別, 一致させるバイト列) の組。
#   0x16 = Service Data - 16bit UUID
#   0xFF = Manufacturer Specific Data
# UUID / Company ID はリトルエンディアンで並ぶので、バイト順が逆になる点に注意。
OR_PATTERN_TUPLES = [
    (0, 0x16, b"\x3d\xfd"),  # サービスデータ UUID 0xFD3D（新仕様）
    (0, 0x16, b"\x00\x0d"),  # サービスデータ UUID 0x0D00（旧仕様）
    (0, 0xFF, b"\x69\x09"),  # メーカーデータ Company ID 0x0969
]

# bleak が用意している OrPattern 型があればそれを使う。素のタプルでも受け付ける
# 仕様だが、D-Bus へ渡すときの扱いを bleak 側の想定に合わせておく。
try:
    from bleak.args.bluez import OrPattern as _OrPattern  # bleak >= 3.0
except Exception:
    try:
        from bleak.backends.bluezdbus.scanner import OrPattern as _OrPattern  # bleak < 3.0
    except Exception:
        _OrPattern = None

if _OrPattern is not None:
    PASSIVE_OR_PATTERNS = [_OrPattern(*pattern) for pattern in OR_PATTERN_TUPLES]
else:
    PASSIVE_OR_PATTERNS = list(OR_PATTERN_TUPLES)

# サービスデータ先頭バイト（下位 7bit）＝機種コード。温湿度計系のみ対象。
TH_MODELS = {
    "T": "Meter",
    "t": "Meter",
    "i": "Meter Plus",
    "I": "Meter Plus",
    "w": "Outdoor Meter",
    "W": "Outdoor Meter",
    "4": "Meter Pro",
    "\x14": "Meter Pro",
    "5": "Meter Pro CO2",
    "\x15": "Meter Pro CO2",
}


def _pick_service_data(advertisement_data):
    service_data = getattr(advertisement_data, "service_data", None) or {}
    for uuid in SERVICE_UUIDS:
        data = service_data.get(uuid)
        if data:
            return bytes(data)
    return None


def _pick_manufacturer_data(advertisement_data):
    mfr_data = getattr(advertisement_data, "manufacturer_data", None) or {}
    for company_id in COMPANY_IDS:
        data = mfr_data.get(company_id)
        if data:
            return bytes(data)
    return None


def decode_temp_humidity(temp_data):
    """3 バイトの温湿度ペイロードを解析する.

    byte0 bit0-3 : 温度の小数部（0.1 度単位）
    byte1 bit7   : 温度の符号（1 なら正）
    byte1 bit0-6 : 温度の整数部（摂氏）
    byte2 bit7   : 本体表示が華氏かどうか
    byte2 bit0-6 : 湿度 [%]
    """
    sign = 1 if temp_data[1] & 0b10000000 else -1
    celsius = sign * ((temp_data[1] & 0b01111111) + ((temp_data[0] & 0b00001111) / 10))
    humidity = temp_data[2] & 0b01111111
    return celsius, humidity


def parse_advertisement(address, name, advertisement_data):
    """SwitchBot 温湿度計のアドバタイズなら dict を、それ以外なら None を返す.

    SwitchBot は 2 種類の電文を出しており、載っている情報が異なる。

        アドバタイズ本体 … メーカーデータ（温度・湿度）
        スキャン応答     … サービスデータ（機種コード・電池残量）

    パッシブ受信ではスキャン応答を要求しないため、サービスデータは届かない。
    したがって温湿度はメーカーデータから読むのが主経路で、サービスデータは
    受け取れたときだけ機種名と電池残量を補う扱いとする。
    """

    service_data = _pick_service_data(advertisement_data)
    mfr_data = _pick_manufacturer_data(advertisement_data)

    if service_data is None and mfr_data is None:
        return None

    model_code = None
    model_name = None
    battery = None

    if service_data:
        # 上位ビットは暗号化フラグなどに使われるのでマスクしてから機種を判定
        model_code = chr(service_data[0] & 0b01111111)
        model_name = TH_MODELS.get(model_code)
        if model_name is None:
            # 温湿度計以外の SwitchBot 機器（ボット、カーテン等）
            return None
        if len(service_data) >= 3:
            battery = service_data[2] & 0b01111111

    # メーカーデータは先頭 6 バイトが MAC、続く 2 バイトの後ろに温湿度が載る
    if mfr_data is not None and len(mfr_data) >= 11:
        temp_data = mfr_data[8:11]
    elif service_data is not None and len(service_data) >= 6:
        temp_data = service_data[3:6]
    else:
        return None

    celsius, humidity = decode_temp_humidity(temp_data)

    # サービスデータが無い＝機種を確定できないため、値の妥当性で足切りする。
    # 温湿度計以外の SwitchBot 機器を誤って温度として解釈しないための保険。
    if not (-40.0 <= celsius <= 100.0) or not (0 <= humidity <= 100):
        return None

    # 温度・湿度・電池が全部 0 のパケットは初期化中などの無効値として捨てる
    if celsius == 0 and humidity == 0 and not battery:
        return None

    rssi = getattr(advertisement_data, "rssi", None)

    return {
        "address": address.upper(),
        "name": name or "",
        "model": model_name,
        "model_code": model_code,
        "temperature": round(celsius, 1),
        "humidity": humidity,
        "battery": battery,
        "rssi": rssi,
        "timestamp": time.time(),
    }


class SwitchBotScanner(object):
    """専用スレッドの asyncio ループ上で BleakScanner を回し続ける."""

    def __init__(
        self,
        logger,
        on_reading,
        on_status=None,
        on_seen=None,
        on_lost=None,
        adapter=None,
        rescan_interval=300,
    ):
        self._logger = logger
        self._on_reading = on_reading
        self._on_status = on_status
        self._on_seen = on_seen
        self._on_lost = on_lost
        self._adapter = adapter or None
        self._rescan_interval = max(int(rescan_interval or 0), 0)

        self._thread = None
        self._stop_event = threading.Event()

    # -- 制御 ---------------------------------------------------------------

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return

        if BleakScanner is None:
            self._status(False, "bleak がインストールされていません: {}".format(BLEAK_IMPORT_ERROR))
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="SwitchBotViewScanner")
        self._thread.daemon = True
        self._thread.start()

    def stop(self, timeout=10.0):
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout)
        self._thread = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    # -- 内部 ---------------------------------------------------------------

    def _status(self, ok, message):
        if self._on_status is not None:
            try:
                self._on_status(ok, message)
            except Exception:
                self._logger.exception("ステータス通知に失敗しました")

    def _run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main())
        except Exception:
            self._logger.exception("BLE スキャナスレッドが異常終了しました")
        finally:
            try:
                loop.close()
            except Exception:
                pass

    async def _main(self):
        backoff = 5
        while not self._stop_event.is_set():
            try:
                await self._scan_once()
                backoff = 5
            except Exception as exc:
                self._logger.warning("BLE スキャンに失敗しました: %s", exc)
                self._status(False, self._describe_failure(exc))
                await self._sleep_until_stop(backoff)
                backoff = min(backoff * 2, 300)

    @staticmethod
    def _describe_failure(exc):
        """よくある失敗については、対処方法まで含めた文言にする."""
        text = str(exc)

        if "experimental" in text:
            return (
                "パッシブ受信には bluetoothd の --experimental が必要です。"
                "INSTALL.md の「パッシブ受信を有効にする」を参照してください。"
                "（元のエラー: {}）".format(text)
            )
        if "org.bluez" in text and "not found" in text.lower():
            return (
                "Bluetooth アダプタが見つかりません。hciconfig で hci0 が "
                "UP RUNNING になっているか確認してください。（元のエラー: {}）".format(text)
            )
        if "not permitted" in text.lower() or "not authorized" in text.lower():
            return (
                "Bluetooth へのアクセスが拒否されました。OctoPrint の実行ユーザーを "
                "bluetooth グループに追加してください。（元のエラー: {}）".format(text)
            )
        return "BLE スキャン失敗: {}".format(text)

    async def _sleep_until_stop(self, seconds):
        deadline = time.monotonic() + seconds
        while not self._stop_event.is_set() and time.monotonic() < deadline:
            await asyncio.sleep(0.5)

    async def _scan_once(self):
        # 必ずパッシブ（受信専用）で動かす。アクティブスキャンはスキャン要求を
        # 送信してしまい、SwitchBot 側に応答のための送信をさせるため電池を余計に
        # 消耗させる。温度・湿度・電池残量はいずれもアドバタイズに載っているので、
        # 受信するだけで全て取得できる。
        bluez_args = {"or_patterns": PASSIVE_OR_PATTERNS}

        kwargs = {"detection_callback": self._detection_callback, "scanning_mode": "passive"}
        if self._adapter:
            if BLUEZ_ARGS_HAS_ADAPTER:
                bluez_args["adapter"] = self._adapter
            else:
                kwargs["adapter"] = self._adapter
        kwargs["bluez"] = bluez_args

        scanner = BleakScanner(**kwargs)
        await scanner.start()
        self._logger.info(
            "BLE パッシブスキャンを開始しました (adapter=%s)", self._adapter or "default"
        )
        self._status(True, "BLE パッシブ受信中")

        # bleak が捨てている「受信した」という通知を、自前の監視で拾う。
        # 失敗しても温湿度の取得には影響しないので、続行する。
        reception = None
        if self._on_seen is not None and ReceptionMonitor is not None:
            reception = ReceptionMonitor(
                self._logger,
                OR_PATTERN_TUPLES,
                on_found=self._on_seen,
                on_lost=self._on_lost,
                adapter=self._adapter,
            )
            await reception.start()

        try:
            # rescan_interval ごとにスキャンを張り直して、
            # BlueZ 側のキャッシュ滞留やアダプタのハングから復帰できるようにする
            deadline = None
            if self._rescan_interval:
                deadline = time.monotonic() + self._rescan_interval
            while not self._stop_event.is_set():
                if deadline is not None and time.monotonic() >= deadline:
                    break
                await asyncio.sleep(0.5)
        finally:
            if reception is not None:
                await reception.stop()
            try:
                await scanner.stop()
            except Exception as exc:
                self._logger.debug("スキャナ停止時のエラー: %s", exc)

    def _detection_callback(self, device, advertisement_data):
        try:
            reading = parse_advertisement(
                device.address, advertisement_data.local_name or device.name, advertisement_data
            )
        except Exception:
            self._logger.exception("アドバタイズの解析に失敗しました")
            return

        if reading is None:
            return

        try:
            self._on_reading(reading)
        except Exception:
            self._logger.exception("受信データの処理に失敗しました")
