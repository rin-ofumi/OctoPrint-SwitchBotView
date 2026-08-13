# tools フォルダについて

**プラグインの動作には不要です。** これらは SSH で Pi にログインして手動で実行する、
セットアップと調査のためのスクリプトです。`pip install` では導入されないため、
使う場合は配布 zip を展開したフォルダから実行してください。

`setup_bluetooth.py` 以外は、OctoPrint の仮想環境を有効にしてから実行します。

```bash
source ~/oprint/bin/activate
```

---

## setup_bluetooth.py — Bluetooth の一括設定（導入時に使用）

パッシブ受信に必要な OS 側の設定をまとめて行います。**root 権限が必要**なため、
プラグイン本体からは実行できません。導入手順の中で 1 回だけ実行します。

```bash
sudo python3 tools/setup_bluetooth.py --check    # 確認のみ（何も変更しない）
sudo python3 tools/setup_bluetooth.py            # 設定する
sudo python3 tools/setup_bluetooth.py --revert   # 元に戻す
```

詳しくは [INSTALL.md の手順 2-A](../INSTALL.md#2-a-一括設定スクリプトで行う推奨) を参照してください。

---

## sb_scan_test.py — 受信できるか確かめる（最初に使う）

プラグインを介さず、単体で SwitchBot の電波を受信できるかを確認します。
「温度が表示されない」ときに、まずこれを実行して原因がどちら側にあるかを切り分けます。

```bash
python tools/sb_scan_test.py 60
```

MAC アドレスと温度が流れれば、BLE 側は正常です。

---

## sb_diag.py — 受信できないときの切り分け

3 つの条件で順に受信を試し、どこで止まっているかを判定します。所要約 80 秒。

```bash
python tools/sb_diag.py
```

| フェーズ | 条件 | 分かること |
|----------|------|-----------|
| A | パッシブ + SwitchBot 絞り込み | 本番と同じ条件 |
| B | パッシブ + 汎用の絞り込み | パッシブ受信の経路自体が生きているか |
| C | **アクティブ** | BLE 受信自体が生きているか |

> **注意**: フェーズ C はアクティブスキャンです。SwitchBot にスキャン要求を送るため、
> 相手側の電池を消耗させます。**切り分けが必要なときだけ**実行してください。

---

## sb_watch.py — 受信間隔を測る

「更新が遅い気がする」ときに、機器ごとの受信間隔を実測します。

```bash
python tools/sb_watch.py 300 AA:BB:CC:DD:EE:FF
```

MAC を省略すると全機器を対象にします。最後に回数・最短・平均・最長を集計表で出します。

---

## sb_hex.py — 電文を生のまま見る

受信した電文を 16 進数で表示します。**新しい SwitchBot 機種が正しく解析されない**
場合など、電文の中身を確認したいときに使います。

```bash
python tools/sb_hex.py
```

---

## 共通の注意

- いずれも**パッシブ受信のみ**です。唯一の例外は `sb_diag.py` のフェーズ C と、
  `sb_scan_test.py` に引数 `active` を明示した場合です
- OctoPrint を動かしたままでも実行できます（BlueZ は複数の受信を同時に受け付けます）
- 実行には `bluetooth` グループへの所属が必要です
