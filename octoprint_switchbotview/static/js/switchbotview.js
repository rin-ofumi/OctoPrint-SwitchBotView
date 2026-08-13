/*
 * OctoPrint-SwitchBotView
 *
 * ナビゲーションバーに SwitchBot 温湿度計の温度を表示し、
 * 設定画面で対象デバイス（MAC アドレス）を選べるようにする。
 */
$(function () {
    function SwitchBotViewViewModel(parameters) {
        var self = this;

        self.settings = parameters[0];
        self.temperatureModel = parameters[1];
        self.pluginSettings = ko.observable(null);

        self.reading = ko.observable(null);
        self.devices = ko.observableArray([]);
        self.statusOk = ko.observable(false);
        self.statusMessage = ko.observable("読み込み中...");
        self.refreshing = ko.observable(false);
        // 機器を問わず最後に何か受信できたサーバ時刻。受信機が生きているかの指標。
        self.lastAny = ko.observable(null);

        // 最後にサーバから値を受け取ったブラウザ側の時刻（ミリ秒）
        self.lastMessageAt = ko.observable(0);
        // 経過時間表示と鮮度判定を定期的に再評価させるためのカウンタ
        self.tick = ko.observable(Date.now());

        // サーバとブラウザの時計のずれ（秒）
        var serverOffset = 0;
        var tickTimer = null;
        var settingsPollTimer = null;

        // -- 設定値の取り出し ------------------------------------------------

        function settingValue(name, fallback) {
            var settings = self.pluginSettings();
            if (!settings || settings[name] === undefined) {
                return fallback;
            }
            var value = ko.unwrap(settings[name]);
            return value === undefined || value === null ? fallback : value;
        }

        self.staleAfter = ko.pureComputed(function () {
            var value = parseInt(settingValue("stale_after", 900), 10);
            return isNaN(value) ? 900 : value;
        });

        // -- 表示の組み立て --------------------------------------------------

        self.formatTemperature = function (celsius) {
            if (celsius === null || celsius === undefined) {
                return "-";
            }
            var decimals = parseInt(settingValue("decimals", 1), 10);
            if (isNaN(decimals)) {
                decimals = 1;
            }
            return celsius.toFixed(decimals) + "°C";
        };

        self.isStale = ko.pureComputed(function () {
            self.tick();
            if (!self.reading()) {
                return true;
            }
            if (!self.lastMessageAt()) {
                return true;
            }
            return (Date.now() - self.lastMessageAt()) / 1000 > self.staleAfter();
        });

        self.navbarLabel = ko.pureComputed(function () {
            return settingValue("label", "") || "";
        });

        self.navbarText = ko.pureComputed(function () {
            var reading = self.reading();
            if (!reading) {
                return "--°C";
            }

            // BlueZ は「値が変化したとき」しか通知を出さないため、室温が安定していると
            // 受信が途絶えたように見える。実際には値が正しいままなので、鮮度切れでも
            // 数値は消さずに薄字（.sbv-stale）で出し続ける。経過時間はツールチップで見せる。
            var text = self.formatTemperature(reading.temperature);

            if (settingValue("show_humidity", true) && reading.humidity !== null && reading.humidity !== undefined) {
                text += " " + reading.humidity + "%";
            }
            return text;
        });

        self.navbarTooltip = ko.pureComputed(function () {
            var reading = self.reading();
            if (!reading) {
                return "SwitchBot View: " + self.statusMessage();
            }

            var lines = [
                reading.model ? "SwitchBot " + reading.model : "SwitchBot 温湿度計",
                "MAC: " + reading.address,
                "温度: " + self.formatTemperature(reading.temperature)
            ];
            if (reading.humidity !== null && reading.humidity !== undefined) {
                lines.push("湿度: " + reading.humidity + " %");
            }
            if (reading.battery !== null && reading.battery !== undefined) {
                lines.push("電池: " + reading.battery + " %");
            }
            if (reading.rssi !== null && reading.rssi !== undefined) {
                lines.push("RSSI: " + reading.rssi + " dBm");
            }
            lines.push("最終受信: " + self.formatAge(reading.timestamp));
            if (reading.changed_at && reading.changed_at !== reading.timestamp) {
                lines.push("値の変化: " + self.formatAge(reading.changed_at));
            }
            if (reading.lost_at) {
                lines.push("※ 受信が途絶えています（" + self.formatAge(reading.lost_at) + "）");
            }
            return lines.join("\n");
        });

        // 「この機器の値が最後に変わった時刻」ではなく「受信機が最後に何か受けた時刻」。
        // 受信そのものが止まっているのかどうかを、これで見分けられる。
        self.receiverText = ko.pureComputed(function () {
            if (!self.lastAny()) {
                return "まだ 1 件も受信していません";
            }
            return "直近の受信（全機器）: " + self.formatAge(self.lastAny());
        });

        self.formatAge = function (timestamp) {
            self.tick();
            if (!timestamp) {
                return "-";
            }
            var seconds = Math.max(0, Math.round(Date.now() / 1000 - serverOffset - timestamp));
            if (seconds < 60) {
                return seconds + " 秒前";
            }
            if (seconds < 3600) {
                return Math.floor(seconds / 60) + " 分前";
            }
            return Math.floor(seconds / 3600) + " 時間前";
        };

        // -- 設定画面の操作 --------------------------------------------------

        self.isSelected = function (address) {
            var settings = self.pluginSettings();
            if (!settings) {
                return false;
            }
            var selected = (ko.unwrap(settings.address) || "").trim().toUpperCase();
            return selected !== "" && selected === (address || "").toUpperCase();
        };

        self.selectDevice = function (address) {
            var settings = self.pluginSettings();
            if (settings && ko.isObservable(settings.address)) {
                settings.address(address);
            }
        };

        self.applyState = function (response) {
            if (!response) {
                return;
            }
            if (response.server_time) {
                serverOffset = Date.now() / 1000 - response.server_time;
            }
            self.devices(response.devices || []);
            self.lastAny(response.last_any || null);
            if (response.history_seconds) {
                historySeconds = response.history_seconds;
            }
            historyGeneration = response.history_generation;
            self.rebuildGraph(response.history);
            if (response.reading) {
                self.reading(response.reading);
                self.lastMessageAt(Date.now());
            }
            self.refreshGraph();
            self.applyStatus(response.status);
            if (response.bleak_available === false) {
                self.statusOk(false);
                self.statusMessage("bleak がインストールされていません: " + (response.bleak_error || ""));
            }
        };

        self.applyStatus = function (status) {
            if (!status) {
                return;
            }
            self.statusOk(!!status.ok);
            self.statusMessage(status.message || "");
        };

        self.refreshDevices = function () {
            self.refreshing(true);
            return OctoPrint.simpleApiGet("switchbotview")
                .done(self.applyState)
                .always(function () {
                    self.refreshing(false);
                });
        };

        // 表にマウスが乗っている間は自動更新を止める。
        // 更新のたびに行が作り直されるため、選択ボタンを押す瞬間と重なると押しにくい。
        var refreshPaused = false;

        self.pauseRefresh = function () {
            refreshPaused = true;
            return true;
        };

        self.resumeRefresh = function () {
            refreshPaused = false;
            return true;
        };

        self.autoRefresh = function () {
            if (refreshPaused) {
                return;
            }
            self.refreshDevices();
        };

        self.rescan = function () {
            self.refreshing(true);
            self.devices([]);
            return OctoPrint.simpleApiCommand("switchbotview", "rescan", {})
                .done(self.applyState)
                .always(function () {
                    self.refreshing(false);
                });
        };

        // -- 温度グラフへの重ね描き ------------------------------------------
        //
        // OctoPrint は温度グラフの系列を _getPlotInfo() で組み立てている。これは
        // 公式に用意された拡張点ではないが self に生えているため、元の処理を包んで
        // 自分の系列を 1 本足せる。プリンタ側の系列には触れない。
        // 失敗してもグラフに線が出ないだけで、他の機能には影響させない。

        var graphPoints = [];
        var historySeconds = 1800;
        var historyGeneration = null;
        var plotPatched = false;
        var lastPlotUpdate = 0;

        // サーバ側で履歴が捨てられたら（表示するデバイスの変更など）、
        // こちらが持っているグラフ用データも捨てる。捨てないと別の機器の線が繋がる。
        function syncHistoryGeneration(generation) {
            if (generation === undefined || generation === null) {
                return false;
            }
            if (historyGeneration !== null && historyGeneration !== generation) {
                graphPoints = [];
                historyGeneration = generation;
                return true;
            }
            historyGeneration = generation;
            return false;
        }

        function toClientMs(serverSeconds) {
            return (serverSeconds + serverOffset) * 1000;
        }

        function trimGraph() {
            var limit = Date.now() - historySeconds * 1000;
            while (graphPoints.length && graphPoints[0][0] < limit) {
                graphPoints.shift();
            }
        }

        self.rebuildGraph = function (history) {
            graphPoints = [];
            if (!history || !history.length) {
                return;
            }
            for (var i = 0; i < history.length; i++) {
                graphPoints.push([toClientMs(history[i][0]), history[i][1]]);
            }
            trimGraph();
        };

        self.appendGraphPoint = function (reading) {
            if (!reading || reading.temperature === null || reading.temperature === undefined) {
                return;
            }
            var at = toClientMs(reading.timestamp);
            var last = graphPoints.length ? graphPoints[graphPoints.length - 1] : null;
            if (last) {
                if (at - last[0] < 4000) {
                    return;
                }
                // 受信が長く途切れていた区間は線を繋がない（null で線が切れる）
                if (at - last[0] > 60000) {
                    graphPoints.push([last[0] + 1000, null]);
                }
            }
            graphPoints.push([at, reading.temperature]);
            trimGraph();
        };

        self.graphLabel = function () {
            var name = settingValue("label", "") || "SwitchBot";
            var reading = self.reading();
            if (!reading) {
                return name;
            }
            return name + ": " + self.formatTemperature(reading.temperature);
        };

        self.patchTemperatureGraph = function () {
            if (plotPatched || !self.temperatureModel) {
                return;
            }
            if (typeof self.temperatureModel._getPlotInfo !== "function") {
                // OctoPrint 側の実装が変わった場合。重ね描きを諦めるだけ。
                return;
            }

            var original = self.temperatureModel._getPlotInfo;
            self.temperatureModel._getPlotInfo = function () {
                var info = original.apply(this, arguments);
                try {
                    if (settingValue("graph_enabled", true) && graphPoints.length && info && info.data) {
                        info.data.push({
                            label: self.graphLabel(),
                            color: settingValue("graph_color", "#2e8b57"),
                            data: graphPoints.slice()
                        });
                    }
                } catch (e) {
                    // 何もしない（プリンタ側の系列は既に info に入っている）
                }
                return info;
            };
            plotPatched = true;
        };

        self.refreshGraph = function () {
            if (!plotPatched || !self.temperatureModel) {
                return;
            }
            var now = Date.now();
            if (now - lastPlotUpdate < 4000) {
                return;
            }
            lastPlotUpdate = now;
            try {
                self.temperatureModel.updatePlot();
            } catch (e) {
                // グラフがまだ描画されていない場合など
            }
        };

        self.openSettings = function () {
            if (self.settings && typeof self.settings.show === "function") {
                self.settings.show("#settings_plugin_switchbotview");
            }
            return false;
        };

        // -- ライフサイクル --------------------------------------------------

        self.onBeforeBinding = function () {
            self.pluginSettings(self.settings.settings.plugins.switchbotview);
        };

        self.onAfterBinding = function () {
            self.patchTemperatureGraph();
            self.refreshDevices();
            tickTimer = setInterval(function () {
                self.tick(Date.now());
            }, 5000);
        };

        self.onSettingsShown = function () {
            self.refreshDevices();
            settingsPollTimer = setInterval(self.autoRefresh, 5000);
        };

        self.onSettingsHidden = function () {
            refreshPaused = false;
            if (settingsPollTimer !== null) {
                clearInterval(settingsPollTimer);
                settingsPollTimer = null;
            }
        };

        self.onDataUpdaterPluginMessage = function (plugin, data) {
            if (plugin !== "switchbotview" || !data) {
                return;
            }

            if (data.type === "reading") {
                if (data.server_time) {
                    serverOffset = Date.now() / 1000 - data.server_time;
                }
                self.reading(data.reading || null);
                self.lastAny(data.last_any || null);
                self.lastMessageAt(data.reading ? Date.now() : 0);
                self.applyStatus(data.status);
                var wasReset = syncHistoryGeneration(data.history_generation);
                self.appendGraphPoint(data.reading);
                if (wasReset) {
                    // 古い線を確実に消すため、間引きを飛ばして描き直す
                    lastPlotUpdate = 0;
                }
                self.refreshGraph();
            } else if (data.type === "heartbeat") {
                // 表示対象以外の機器を受信したときに届く。受信機が動いていることだけを伝える。
                if (data.server_time) {
                    serverOffset = Date.now() / 1000 - data.server_time;
                }
                self.lastAny(data.last_any || null);
                self.applyStatus(data.status);
            } else if (data.type === "status") {
                self.applyStatus(data.status);
            }
        };
    }

    OCTOPRINT_VIEWMODELS.push({
        construct: SwitchBotViewViewModel,
        dependencies: ["settingsViewModel", "temperatureViewModel"],
        elements: ["#navbar_plugin_switchbotview", "#settings_plugin_switchbotview"]
    });
});
