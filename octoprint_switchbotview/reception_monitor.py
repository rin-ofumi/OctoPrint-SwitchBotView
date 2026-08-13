# coding=utf-8
"""「受信したという事実」だけを拾うための補助モジュール.

bleak は BlueZ の広告監視を登録するが、そのコールバックは D-Bus の
PropertiesChanged 由来で発火する。プロパティの値が変わらなければ通知は出ないため、
温湿度も電波強度も安定している機器は「受信しているのに何も届かない」状態になる。

一方 BlueZ は広告を受信するたびに、監視オブジェクトの DeviceFound メソッドを
呼んでくれている。bleak はこれをデバッグログに出すだけで捨てているので、
ここでは監視をもう 1 つ自前で登録し、DeviceFound と DeviceLost だけを受け取る。

温湿度の取得は従来どおり bleak が担当する。このモジュールが動かなくても
温度表示には影響しない（受信時刻が分からなくなるだけ）。

パッシブ受信のみで、SwitchBot へ問い合わせは一切送らない。
"""

from __future__ import absolute_import, unicode_literals

import os
import re
import time

try:
    from dbus_fast import BusType, Message, MessageType, PropertyAccess
    from dbus_fast.aio import MessageBus
    from dbus_fast.service import ServiceInterface, dbus_property, method

    DBUS_IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - dbus_fast が無い環境
    DBUS_IMPORT_ERROR = exc


BLUEZ_SERVICE = "org.bluez"
ADV_MONITOR_MANAGER = "org.bluez.AdvertisementMonitorManager1"
ADV_MONITOR = "org.bluez.AdvertisementMonitor1"

# /org/bluez/hci0/dev_E3_E6_17_6E_2B_E4 から MAC を取り出す
_DEVICE_PATH_RE = re.compile(r"/dev_([0-9A-Fa-f]{2}(?:_[0-9A-Fa-f]{2}){5})$")


def address_from_path(device_path):
    match = _DEVICE_PATH_RE.search(device_path or "")
    if match is None:
        return None
    return match.group(1).replace("_", ":").upper()


if DBUS_IMPORT_ERROR is None:

    class _MonitorInterface(ServiceInterface):
        """BlueZ に渡す org.bluez.AdvertisementMonitor1 の実装."""

        def __init__(self, patterns, on_found, on_lost, logger):
            super().__init__(ADV_MONITOR)
            self._patterns = [
                [int(start), int(ad_type), bytes(content)]
                for start, ad_type, content in patterns
            ]
            self._on_found = on_found
            self._on_lost = on_lost
            self._logger = logger

        @dbus_property(PropertyAccess.READ)
        def Type(self) -> "s":  # noqa: N802 - D-Bus 側の名前に合わせる
            return "or_patterns"

        @dbus_property(PropertyAccess.READ)
        def Patterns(self) -> "a(yyay)":  # noqa: N802
            return self._patterns

        @method()
        def Release(self):  # noqa: N802
            self._logger.debug("受信監視が BlueZ から解放されました")

        @method()
        def Activate(self):  # noqa: N802
            self._logger.debug("受信監視が有効になりました")

        @method()
        def DeviceFound(self, device: "o"):  # noqa: N802
            # 広告を受信するたびに呼ばれる。値が変化していなくても呼ばれるのが要点。
            address = address_from_path(device)
            if address is None:
                return
            try:
                self._on_found(address, time.time())
            except Exception:
                self._logger.exception("受信通知の処理に失敗しました")

        @method()
        def DeviceLost(self, device: "o"):  # noqa: N802
            # 【既知の制限】この実装では BlueZ から呼ばれない。
            #
            # BlueZ が「見失った」と判断するには、判断基準となる RSSILowThreshold
            # （何 dBm を下回ったら圏外とみなすか）と RSSILowTimeout（その状態が
            # 何秒続いたら見失ったとするか）を監視オブジェクトが公開している
            # 必要がある。ここでは Type と Patterns しか公開していないため、
            # BlueZ は判断できず DeviceLost を呼ばない（実機で確認済み）。
            #
            # 意図的にそうしている。これらを公開すると対になる RSSIHighThreshold /
            # RSSIHighTimeout も BlueZ の判断に入り、DeviceFound の発火条件まで
            # 変わってしまう。DeviceFound は「最終受信」の要であり、表示上の
            # 親切機能 1 つのために危険に晒す取引はしない。
            #
            # 受信が止まったことは「最終受信」が進まなくなることで分かる。
            # 受け口自体は BlueZ の仕様どおりなので、基準を公開する構成に
            # 変えれば動く。そのときのために残してある。
            address = address_from_path(device)
            if address is None or self._on_lost is None:
                return
            try:
                self._on_lost(address, time.time())
            except Exception:
                self._logger.exception("途絶通知の処理に失敗しました")

else:  # pragma: no cover
    _MonitorInterface = None


class ReceptionMonitor(object):
    """BlueZ に自前の広告監視を登録し、受信の有無だけを受け取る."""

    def __init__(self, logger, patterns, on_found, on_lost=None, adapter=None):
        self._logger = logger
        self._patterns = patterns
        self._on_found = on_found
        self._on_lost = on_lost
        self._adapter = adapter or "hci0"

        self._bus = None
        self._path = None

    @property
    def available(self):
        return DBUS_IMPORT_ERROR is None

    async def start(self):
        """登録に成功したら True。失敗しても例外は投げない."""
        if DBUS_IMPORT_ERROR is not None:
            self._logger.warning(
                "dbus_fast が使えないため受信時刻の取得を行いません: %s", DBUS_IMPORT_ERROR
            )
            return False

        try:
            self._bus = await MessageBus(bus_type=BusType.SYSTEM).connect()

            adapter_path = "/org/bluez/{}".format(self._adapter)
            self._path = "/org/octoprint_switchbotview/{}/{}".format(os.getpid(), id(self))

            monitor = _MonitorInterface(
                self._patterns, self._on_found, self._on_lost, self._logger
            )

            reply = await self._bus.call(
                Message(
                    destination=BLUEZ_SERVICE,
                    path=adapter_path,
                    interface=ADV_MONITOR_MANAGER,
                    member="RegisterMonitor",
                    signature="o",
                    body=[self._path],
                )
            )

            if reply.message_type == MessageType.ERROR:
                raise RuntimeError(
                    "{}: {}".format(reply.error_name, reply.body[0] if reply.body else "")
                )

            # bleak と同様、登録の後に export しないと BlueZ が監視を使ってくれない
            self._bus.export(self._path, monitor)

            self._logger.info("受信時刻の取得を開始しました (adapter=%s)", self._adapter)
            return True

        except Exception as exc:
            self._logger.warning(
                "受信時刻の取得を開始できませんでした（温度表示には影響しません）: %s", exc
            )
            await self.stop()
            return False

    async def stop(self):
        bus = self._bus
        path = self._path
        self._bus = None
        self._path = None

        if bus is None:
            return

        try:
            if path is not None:
                adapter_path = "/org/bluez/{}".format(self._adapter)
                await bus.call(
                    Message(
                        destination=BLUEZ_SERVICE,
                        path=adapter_path,
                        interface=ADV_MONITOR_MANAGER,
                        member="UnregisterMonitor",
                        signature="o",
                        body=[path],
                    )
                )
                bus.unexport(path)
        except Exception as exc:
            self._logger.debug("受信監視の解除でエラー: %s", exc)
        finally:
            try:
                bus.disconnect()
            except Exception:
                pass
