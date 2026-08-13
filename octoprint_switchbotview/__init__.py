# coding=utf-8
"""OctoPrint-SwitchBotView

SwitchBot 温湿度計の BLE アドバタイズを受信して、ナビゲーションバーに温度を表示する。

Copyright (C) 2026 rin-ofumi

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU Affero General Public License as published by the Free
Software Foundation, either version 3 of the License, or (at your option) any
later version. See the LICENSE file for the full license text.
"""

from __future__ import absolute_import, division, unicode_literals

import threading
import time

import flask
import octoprint.plugin

from .switchbot_ble import BLEAK_IMPORT_ERROR, SwitchBotScanner

__plugin_name__ = "SwitchBot View"
__plugin_pythoncompat__ = ">=3.8,<4"

# 値が変わらなくても最低限これだけの間隔では UI に送る（秒）
MIN_PUSH_INTERVAL = 2.0
# 一覧から落とすまでの猶予（秒）
DEVICE_FORGET_AFTER = 1800
# 受信機が生きていることをブラウザへ伝える間隔（秒）
HEARTBEAT_INTERVAL = 15.0
# グラフ用の履歴を積む最短間隔（秒）
HISTORY_MIN_INTERVAL = 5.0
# これ以上受信が空いたら、グラフの線を繋がず切る（秒）
HISTORY_GAP_SECONDS = 60.0
# OctoPrint 側の設定が読めなかった場合の履歴保持時間（分）
HISTORY_FALLBACK_MINUTES = 30


class SwitchBotViewPlugin(
    octoprint.plugin.StartupPlugin,
    octoprint.plugin.ShutdownPlugin,
    octoprint.plugin.SettingsPlugin,
    octoprint.plugin.AssetPlugin,
    octoprint.plugin.TemplatePlugin,
    octoprint.plugin.SimpleApiPlugin,
):
    def __init__(self):
        self._scanner = None
        self._lock = threading.RLock()
        # address(大文字) -> reading。設定画面のデバイス一覧に使う
        self._devices = {}
        self._current = None
        self._auto_address = None
        # 機器を問わず最後に何か受信できた時刻。受信機自体が生きているかの指標。
        # 個々の機器の「最終更新」は値が変化しないと進まないため、これと区別する。
        self._last_any_at = None
        self._last_heartbeat_at = 0.0

        # グラフ用の履歴。OctoPrint 本体の Bed/Tool と同じくメモリ上のみで保持し、
        # ディスクには書かない（Raspberry Pi の microSD を摩耗させないため）。
        # 表示対象の機器の分だけ持つ。
        self._history = []
        self._history_address = None
        self._history_last_at = 0.0
        # 履歴を捨てるたびに増やす。ブラウザ側も自前にグラフ用データを持っているため、
        # これが変わったら向こうでも捨ててもらう必要がある。
        self._history_generation = 0
        self._last_pushed = None
        self._last_push_at = 0.0
        self._status = {"ok": False, "message": "未開始"}

    # -- SettingsPlugin -----------------------------------------------------

    def get_settings_defaults(self):
        return {
            "address": "",           # 空なら最初に見つかった温湿度計を自動採用
            "adapter": "hci0",
            "label": "",             # 温度の前に付ける任意の文字列（例: 室温）
            "show_humidity": True,
            "decimals": 1,
            "graph_enabled": True,     # 温度グラフに重ねて表示する
            "graph_color": "#2e8b57",  # プリンタ系列（赤・青）と紛れない緑系
            "stale_after": 900,      # この秒数更新が無ければ薄字表示（値は消さない）
            # アダプタが固まったときの復帰用。張り直しの間は受信が途切れるので短くしない。
            "rescan_interval": 300,
            "push_interval": 30,     # 値が変わらない場合の UI 更新間隔
        }

    def get_settings_version(self):
        return 1

    def on_settings_save(self, data):
        watched = ("address", "adapter", "rescan_interval")
        before = {key: self._settings.get([key]) for key in watched}

        octoprint.plugin.SettingsPlugin.on_settings_save(self, data)

        after = {key: self._settings.get([key]) for key in watched}

        if before != after:
            with self._lock:
                self._auto_address = None
                self._current = None
                self._last_pushed = None
                self._clear_history()
            self._logger.info("設定が変更されたので BLE スキャナを再起動します")
            self._restart_scanner()

        self._push_state(force=True)

    # -- StartupPlugin / ShutdownPlugin -------------------------------------

    def on_after_startup(self):
        if BLEAK_IMPORT_ERROR is not None:
            self._logger.error(
                "bleak をインポートできませんでした。OctoPrint の仮想環境に "
                "'pip install bleak' が必要です: %s",
                BLEAK_IMPORT_ERROR,
            )
        self._restart_scanner()

    def on_shutdown(self):
        scanner = self._scanner
        self._scanner = None
        if scanner is not None:
            scanner.stop()

    # -- スキャナ制御 -------------------------------------------------------

    def _restart_scanner(self):
        scanner = self._scanner
        self._scanner = None
        if scanner is not None:
            scanner.stop()

        self._scanner = SwitchBotScanner(
            self._logger,
            on_reading=self._on_reading,
            on_status=self._on_status,
            on_seen=self._on_seen,
            on_lost=self._on_lost,
            adapter=self._settings.get(["adapter"]),
            rescan_interval=self._settings.get_int(["rescan_interval"]),
        )
        self._scanner.start()

    def _on_status(self, ok, message):
        self._status = {"ok": bool(ok), "message": message}
        self._plugin_manager.send_plugin_message(
            self._identifier, {"type": "status", "status": self._status}
        )

    def _on_reading(self, reading):
        address = reading["address"]

        with self._lock:
            # timestamp     … この機器から最後に電文を受け取った時刻
            # changed_at    … 温度か湿度が最後に変わった時刻
            # 値が変わらない限り BlueZ は通知を出さないので通常この 2 つは一致するが、
            # スキャンを張り直すと「値は同じだが受信はした」という状態が発生する。
            previous = self._devices.get(address)
            if (
                previous is not None
                and previous.get("temperature") == reading["temperature"]
                and previous.get("humidity") == reading["humidity"]
            ):
                reading["changed_at"] = previous.get("changed_at", previous["timestamp"])
            else:
                reading["changed_at"] = reading["timestamp"]

            # 一覧の並び順に使う。受信のたびに順番が入れ替わると選びにくいので、
            # 最初に見つけた順に固定し、新しく見つかった機器だけが下に増えるようにする。
            if previous is not None:
                reading["first_seen"] = previous.get("first_seen", previous["timestamp"])
            else:
                reading["first_seen"] = reading["timestamp"]

            self._devices[address] = reading
            self._last_any_at = reading["timestamp"]
            self._forget_old_devices()

            now = time.time()
            # 表示対象“以外”の機器を受信したときも、受信機が動いていることだけは
            # ブラウザへ伝える。これが無いと、対象機器の値が変わらない間は
            # 「直近の受信」まで一緒に古くなり、生死判定に使えない。
            send_heartbeat = (now - self._last_heartbeat_at) >= HEARTBEAT_INTERVAL
            if send_heartbeat:
                self._last_heartbeat_at = now

            should_push = False
            if self._is_selected(address):
                self._current = reading
                self._record_history(reading, now)
                should_push = self._should_push(reading)
                if should_push:
                    # 後から timestamp を書き換えるので、比較用には複製を持つ
                    self._last_pushed = dict(reading)
                    self._last_push_at = now

        if should_push:
            # 通常の更新にも last_any は含まれるので、心拍は省略してよい
            self._push_state()
        elif send_heartbeat:
            self._send_heartbeat()

    def _on_seen(self, address, seen_at):
        """広告を受信した（値が変わっていなくても呼ばれる）."""
        should_push = False

        with self._lock:
            self._last_any_at = seen_at
            reading = self._devices.get(address)
            if reading is None:
                # まだ中身を一度も解析できていない機器。時刻だけ持っていても表示できない。
                return

            reading["timestamp"] = seen_at
            reading.pop("lost_at", None)

            if self._is_selected(address):
                self._current = reading
                self._record_history(reading, seen_at)
                should_push = self._should_push(reading)
                if should_push:
                    self._last_pushed = dict(reading)
                    self._last_push_at = seen_at

        if should_push:
            self._push_state()

    def _on_lost(self, address, lost_at):
        """BlueZ がその機器を見失った."""
        should_push = False

        with self._lock:
            reading = self._devices.get(address)
            if reading is None:
                return

            reading["lost_at"] = lost_at
            self._logger.info("%s の受信が途絶えました", address)

            if self._is_selected(address):
                self._current = reading
                should_push = True
                self._last_pushed = dict(reading)
                self._last_push_at = lost_at

        if should_push:
            self._push_state()

    # -- グラフ用の履歴 -----------------------------------------------------

    def _history_seconds(self):
        """OctoPrint の温度グラフと同じ保持時間を使う."""
        minutes = None
        try:
            minutes = self._settings.global_get_int(["temperature", "cutoff"])
        except Exception:
            pass
        if not minutes or minutes <= 0:
            minutes = HISTORY_FALLBACK_MINUTES
        return minutes * 60

    def _clear_history(self, address=None):
        """呼び出し側でロックを取っていること."""
        self._history = []
        self._history_address = address
        self._history_last_at = 0.0
        self._history_generation += 1

    def _record_history(self, reading, now):
        """呼び出し側でロックを取っていること."""
        address = reading["address"]

        if self._history_address != address:
            self._clear_history(address)

        if now - self._history_last_at < HISTORY_MIN_INTERVAL:
            return
        self._history_last_at = now

        # 電池切れなどで受信が長く途切れた区間は、線を繋がずに切る。
        # 値を None にすると Flot 側で線が途切れて描かれる。繋いでしまうと
        # 受信できていない間も測れていたように見えてしまう。
        if self._history:
            previous_at = self._history[-1][0]
            if now - previous_at > HISTORY_GAP_SECONDS:
                self._history.append([previous_at + 1, None])

        self._history.append([now, reading["temperature"]])
        self._trim_history(now)

    def _trim_history(self, now):
        """呼び出し側でロックを取っていること."""
        oldest = now - self._history_seconds()
        while self._history and self._history[0][0] < oldest:
            self._history.pop(0)

    def _is_selected(self, address):
        """表示対象の機器か。呼び出し側でロックを取っていること."""
        target = (self._settings.get(["address"]) or "").strip().upper()
        if target:
            return address == target

        # MAC 未指定なら最初に見つかった 1 台に固定する
        if self._auto_address is None:
            self._auto_address = address
            self._logger.info("MAC 未指定のため %s を自動選択しました", address)
            return True
        return self._auto_address == address

    def _send_heartbeat(self):
        with self._lock:
            last_any = self._last_any_at

        self._plugin_manager.send_plugin_message(
            self._identifier,
            {
                "type": "heartbeat",
                "last_any": last_any,
                "server_time": time.time(),
                "status": self._status,
            },
        )

    def _forget_old_devices(self):
        threshold = time.time() - DEVICE_FORGET_AFTER
        stale = [
            address
            for address, reading in self._devices.items()
            if reading.get("timestamp", 0) < threshold
        ]
        for address in stale:
            del self._devices[address]

    def _should_push(self, reading):
        now = time.time()
        elapsed = now - self._last_push_at

        if elapsed < MIN_PUSH_INTERVAL:
            return False

        if self._last_pushed is None:
            return True

        for key in ("temperature", "humidity", "battery", "address"):
            if self._last_pushed.get(key) != reading.get(key):
                return True

        return elapsed >= max(float(self._settings.get_int(["push_interval"]) or 30), MIN_PUSH_INTERVAL)

    def _push_state(self, force=False):
        with self._lock:
            reading = self._current
            if force:
                self._last_pushed = reading
                self._last_push_at = time.time()

        self._plugin_manager.send_plugin_message(
            self._identifier,
            {
                "type": "reading",
                "reading": reading,
                "status": self._status,
                "last_any": self._last_any_at,
                "history_generation": self._history_generation,
                "server_time": time.time(),
            },
        )

    # -- SimpleApiPlugin ----------------------------------------------------

    def is_api_protected(self):
        # 受信状況の参照にはログインを要求する（OctoPrint 1.11.2 以降の推奨）
        return True

    def get_api_commands(self):
        return {"rescan": []}

    def on_api_command(self, command, data):
        if command == "rescan":
            with self._lock:
                self._devices = {}
                self._auto_address = None
            self._restart_scanner()
            return flask.jsonify(self._state_payload())
        return None

    def on_api_get(self, request):
        return flask.jsonify(self._state_payload())

    def _state_payload(self):
        with self._lock:
            # 発見順に並べる。受信のたびに並び替えると選択操作の邪魔になるため。
            devices = sorted(
                self._devices.values(),
                key=lambda reading: (reading.get("first_seen", 0), reading.get("address", "")),
            )
            current = self._current
            auto_address = self._auto_address
            last_any = self._last_any_at
            # 受信が完全に途絶えると _record_history が呼ばれず古い点が残るため、
            # 読み出し時にも保持時間を超えたものを落とす
            self._trim_history(time.time())
            history = list(self._history)

        return {
            "devices": devices,
            "reading": current,
            "last_any": last_any,
            "history": history,
            "history_seconds": self._history_seconds(),
            "history_generation": self._history_generation,
            "selected": (self._settings.get(["address"]) or "").strip().upper(),
            "auto_selected": auto_address,
            "status": self._status,
            "server_time": time.time(),
            "bleak_available": BLEAK_IMPORT_ERROR is None,
            "bleak_error": str(BLEAK_IMPORT_ERROR) if BLEAK_IMPORT_ERROR else None,
        }

    # -- TemplatePlugin / AssetPlugin ---------------------------------------

    def is_template_autoescaped(self):
        # テンプレートに HTML を変数経由で流し込んでいないため、自動エスケープで問題ない
        return True

    def get_template_configs(self):
        return [
            {"type": "navbar", "custom_bindings": True},
            {"type": "settings", "custom_bindings": True, "name": "SwitchBot View"},
        ]

    def get_assets(self):
        return {
            "js": ["js/switchbotview.js"],
            "css": ["css/switchbotview.css"],
        }

    # -- ソフトウェア更新 ---------------------------------------------------

    def get_update_information(self):
        return {
            "switchbotview": {
                "displayName": "SwitchBot View",
                "displayVersion": self._plugin_version,
                "type": "github_release",
                "user": "rin-ofumi",
                "repo": "OctoPrint-SwitchBotView",
                "current": self._plugin_version,
                "stable_branch": {
                    "name": "Stable",
                    "branch": "main",
                    "comittish": ["main"],
                },
                "prerelease_branches": [
                    {
                        "name": "Development",
                        "branch": "develop",
                        "comittish": ["develop", "main"],
                    }
                ],
                "pip": "https://github.com/rin-ofumi/OctoPrint-SwitchBotView/archive/{target_version}.zip",
            }
        }


__plugin_implementation__ = SwitchBotViewPlugin()
__plugin_hooks__ = {
    "octoprint.plugin.softwareupdate.check_config": __plugin_implementation__.get_update_information
}
