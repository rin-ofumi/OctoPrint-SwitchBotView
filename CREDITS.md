# 出所とライセンス

本プラグインのコードがどこから来たものかを、ファイル単位で明示します。

## 方針

**実装コードはすべて書き下ろしです。** 他プロジェクトからのコードの貼り付けは行っていません。

ただし、BLE の電文フォーマットや BlueZ の作法といった**知識**については、
既存プロジェクトを参照しています。該当箇所と出典を以下に記載します。

## ファイル別の内訳

| ファイル | 出所 |
|----------|------|
| `octoprint_switchbotview/__init__.py` | **独自**。OctoPrint の Mixin API を利用 |
| `octoprint_switchbotview/switchbot_ble.py` | **独自**。ただし電文フォーマットの知識は pySwitchbot を参照（後述） |
| `octoprint_switchbotview/reception_monitor.py` | **独自**。ただし BlueZ への登録手順は bleak の実装を参考（後述） |
| `octoprint_switchbotview/static/js/switchbotview.js` | **独自**。グラフ拡張は OctoPrint の内部 API を呼ぶのみでコードの流用なし |
| `octoprint_switchbotview/static/css/switchbotview.css` | **独自** |
| `octoprint_switchbotview/templates/*.jinja2` | **独自** |
| `tools/*.py` | **独自** |
| `INSTALL.md` / `README.md` / `CREDITS.md` | **独自** |
| `setup.py` | **定型文**。OctoPrint 公式のプラグイン雛形が生成するものとほぼ同一（後述） |
| `LICENSE` | GNU AGPLv3 の原文（FSF による頒布。原文の逐語コピーは許諾されています） |

## 参照した知識の詳細

### 1. SwitchBot の電文フォーマット — pySwitchbot

`switchbot_ble.py` の以下の知識は [pySwitchbot](https://github.com/sblibs/pySwitchbot) を参照しました。

- サービスデータの UUID（`0xFD3D` / `0x0D00`）とメーカーデータの Company ID（`0x0969`）
- 機種コードの一覧
- 温湿度 3 バイトのビット配置

```
Copyright (c) Daniel Hjelseth Hoyer
MIT License
https://github.com/sblibs/pySwitchbot
```

**pySwitchbot は依存ライブラリではありません。** コードも同梱していません。
参照したのは電文の仕様（＝機器が決めた事実）のみで、解析処理は独自に書き起こしています。

なお、ビット演算そのものは仕様が決まれば書き方が一通りに定まる性質のもので、
創作的表現とは言い難い部分です。それでも出典を明示するのが誠実だと考え記載しています。

### 2. BlueZ 広告監視の登録手順 — bleak

`reception_monitor.py` が実装している `org.bluez.AdvertisementMonitor1` は
**BlueZ が公開している D-Bus インターフェース仕様**であり、特定の実装に由来するものではありません。

ただし「監視オブジェクトを D-Bus に公開する前に登録を先に済ませる」という手順は、
[bleak](https://github.com/hbldh/bleak) の実装を参考にしました。順序を誤ると BlueZ が
監視を使ってくれないという、仕様書からは読み取れない挙動です。

```
Copyright (c) 2020, Henrik Blidh
MIT License
https://github.com/hbldh/bleak
```

### 3. プラグインの雛形 — OctoPrint cookiecutter

`setup.py` は [OctoPrint 公式の cookiecutter テンプレート](https://github.com/OctoPrint/cookiecutter-octoprint-plugin)
が生成する定型文とほぼ同一です。公式リポジトリのプラグインが共通して持つ形式です。

**このテンプレート自体にはライセンス表記がありません**（2026 年 8 月時点、GitHub の
ライセンス欄が未設定）。OctoPrint 側がプラグイン作成用に公式配布しているものであり、
慣行として問題視されていませんが、事実として記載しておきます。

### 4. UI の発想 — OctoPrint-NavbarTemp

ナビゲーションバーに温度を表示するという発想は
[OctoPrint-NavbarTemp](https://github.com/imrahil/OctoPrint-NavbarTemp) を参考にしましたが、
**コードの流用は一切ありません**。同プラグインは AGPLv3 です。

参照したのは「navbar テンプレートは OctoPrint 側が `<li>` で包む」という規約の確認のみで、
これは OctoPrint 本体のソースで裏を取っています。

## 依存ライブラリ

インストール時に導入されるものです。

| ライブラリ | ライセンス | 用途 |
|------------|-----------|------|
| [bleak](https://github.com/hbldh/bleak) | MIT | BLE アドバタイズの受信 |
| [dbus-fast](https://github.com/bluetooth-devices/dbus-fast) | MIT | bleak が Linux で使用。本プラグインも受信検出に利用 |

実行環境として [OctoPrint](https://github.com/OctoPrint/OctoPrint)（AGPLv3）と
[BlueZ](http://www.bluez.org/)（GPLv2 / LGPL）を利用します。BlueZ とはプロセス間通信
（D-Bus）で会話しており、ライブラリのリンクは行っていません。

## 本プラグインのライセンス

**AGPLv3** です。全文は [LICENSE](LICENSE) を参照してください。
OctoPrint 本体と同じライセンスで、依存している MIT ライセンスのライブラリとも互換です。

```
Copyright (C) 2026 rin-ofumi
```

## 開発体制について

本プラグインのコードは **Anthropic の Claude（Claude Code）が生成**しました。
仕様策定、方針判断、実機での動作確認は人間が行っています。
