# インストール手順書

OctoPrint-SwitchBotView を Raspberry Pi の OctoPrint（OctoPi）に導入する手順です。
**Linux やコマンド操作に不慣れな方向け**に、1 手順ずつ説明します。

所要時間はおよそ 30 分です。途中で失敗しても Pi が壊れることはありません。

---

## 目次

- [0. はじめに確認すること](#0-はじめに確認すること)
- [1. Pi にログインする](#1-pi-にログインする)
- [2. Bluetooth を準備する](#2-bluetooth-を準備する) ← **ここで 2 つの進め方から選びます**
  - [2-A. 一括設定スクリプトで行う（推奨）](#2-a-一括設定スクリプトで行う推奨)
  - [2-B. 手動で行う](#2-b-手動で行う)
- [3. プラグインをインストールする](#3-プラグインをインストールする)
- [4. 受信できるか単体で確認する](#4-受信できるか単体で確認する)
- [5. プラグインを設定する](#5-プラグインを設定する)
- [6. うまくいかないとき](#6-うまくいかないとき)
- [7. アンインストール](#7-アンインストール)

---

## 0. はじめに確認すること

### 必要なもの

| 項目 | 条件 |
|------|------|
| Raspberry Pi | **Bluetooth 内蔵機（Pi 3 以降、Pi Zero W 以降）**。非搭載機は USB の Bluetooth アダプタが必要 |
| OS | OctoPi（Raspberry Pi OS ベース）。Linux カーネル 5.10 以降 |
| OctoPrint | 1.5.0 以降 |
| Python | 3.8 以降（OctoPi には最初から入っています） |
| BlueZ | 5.56 以降（同じく最初から入っています） |
| SwitchBot | 温湿度計、防水温湿度計、温湿度計 Pro、温湿度計 Pro CO2 で動作確認済み（温湿度計プラスなど他の温湿度計でも動作すると考えられます） |

SwitchBot 側の準備は**何も要りません**。電池が入っていれば、設定を変えなくても
常時 BLE で温湿度を発信しています。本プラグインはそれを受信するだけです。
SwitchBot アプリでの操作、アカウント、API キー、インターネット接続はいずれも不要です。

### 用語のごく簡単な説明

はじめての方向けに、この手順書に出てくる言葉だけ説明します。

- **SSH（エスエスエイチ）** … 手元の PC から Pi を遠隔操作する仕組み。画面は文字だけです
- **コマンド** … 文字で打ち込む命令。この手順書の黒い枠の中身をそのまま貼り付けます
- **`sudo`（スードゥー）** … 「管理者として実行する」という意味の接頭辞。パスワードを聞かれます
- **`~`（チルダ）** … 自分のホームフォルダを表す記号。`/home/ユーザー名` の省略形です
- **仮想環境** … OctoPrint 専用の Python 置き場。OctoPi では `~/oprint` にあります

### この手順書の書き方

コマンドは 1 つずつ枠に入れてあります。**枠の中身をそのままコピーして貼り付け、Enter を押してください。**
`$` や `#` といった記号は先頭に付けていないので、余計な文字を消す必要はありません。

手順 2 だけ、**「スクリプトにまかせる」か「手動で行う」かを選ぶ**構成になっています。
どちらか一方だけを読めば済むようにしてあるので、両方読む必要はありません。

---

## 1. Pi にログインする

手元の PC でターミナル（Windows なら PowerShell、Mac なら「ターミナル」）を開き、
次のように打ちます。`ユーザー名` はご自身のものに置き換えてください。

```bash
ssh ユーザー名@octopi.local
```

`octopi.local` で繋がらない場合は、Pi の IP アドレス（例 `192.168.1.50`）を使います。

```bash
ssh ユーザー名@192.168.1.50
```

パスワードを入力してログインできたら、次に進みます。

> **補足**: OctoPi のユーザー名は、以前は `pi` が既定でしたが、現在の Raspberry Pi OS では
> 初回セットアップ時に自分で決めます。ご自身が設定した名前を使ってください。
> 分からなくなったら、ログイン後に `whoami` と打つと表示されます。

---

## 2. Bluetooth を準備する

**ここが一番つまずきやすい箇所です。** 先に片付けておきます。

本プラグインは **パッシブスキャン（受信専用）** で動作します。こちらから電波を出さず、
SwitchBot が勝手に発信している電波を聞くだけなので、**SwitchBot 側の電池を余計に
消耗させません**。

そのために、Pi 側で次の 4 つを整えます。

| # | 内容 | なぜ必要か |
|---|------|-----------|
| 1 | Bluetooth アダプタを使える状態にする | 電源が入っていない／無線がロックされていることがある |
| 2 | OctoPrint の実行ユーザーを `bluetooth` グループに入れる | Bluetooth を使う権限を得るため |
| 3 | bluetoothd を `--experimental` 付きで起動する | この指定が無いとパッシブ受信を開始できない |
| 4 | BlueZ の報告頻度を変更する | 既定は「1 台につき 1 回だけ報告」で、温度がほとんど更新されない |

### 進め方を選んでください

| 進め方 | 内容 | こんな方に |
|--------|------|-----------|
| **[2-A. スクリプトにまかせる](#2-a-一括設定スクリプトで行う推奨)（推奨）** | 上の 4 つを 1 コマンドで済ませます | 早く動かしたい |
| **[2-B. 手動で行う](#2-b-手動で行う)** | 4 つを 1 つずつ自分で設定します | 中身を理解しながら進めたい。トラブル時に自力で直したい |

**どちらか一方だけを実施してください。結果は同じです。**
2-A を選んだ方は 2-B を読む必要はありません（逆も同様です）。

迷ったら 2-A をお勧めします。スクリプトには変更内容の一覧・確認だけ行うモード・
元に戻すモードが用意されています。

---

## 2-A. 一括設定スクリプトで行う（推奨）

### このスクリプトが行うこと

**中身が分からないものを `sudo` で実行するのは危険**です。何をするか先に説明します。
`tools/setup_bluetooth.py` をテキストエディタで開けば、実際のコードも確認できます。

| # | 変更する対象 | 内容 |
|---|-------------|------|
| 1 | `rfkill` の解除とアダプタの**電源投入** | `rfkill unblock bluetooth` と `hciconfig hci0 up` 相当 |
| 2 | ユーザーを `bluetooth` **グループに追加** | `sudo usermod -aG bluetooth <実行者>` 相当 |
| 3 | `/etc/systemd/system/bluetooth.service.d/experimental.conf` を**新規作成** | bluetoothd に `--experimental` を付けて起動する設定 |
| 4 | `/etc/bluetooth/main.conf` に `[AdvMon] RSSISamplingPeriod=0x00` を**追記** | 受信した広告をすべて報告させる |
| 5 | `bluetooth` と `octoprint` サービスの**再起動** | 変更を反映するため |

**触らないもの**: プリンタの設定、ネットワーク設定、OctoPrint の設定ファイル、
ファイアウォール、その他 Bluetooth と無関係な箇所には一切手を出しません。
外部との通信も行いません（ダウンロードもアップロードもしません）。

### 安全のための作り

- **冪等です。** 既に正しい設定なら何もしません。何度実行しても壊れません
- `/etc/bluetooth/main.conf` は書き換え前に**タイムスタンプ付きでバックアップ**します
  （例: `main.conf.bak-20260811-181530`）
- `[AdvMon]` セクションが既にある場合はその中に追記し、**セクションを二重に作りません**。
  他のセクションや既存の設定行も保持します
- **変更前に確認だけできます**（`--check`）
- **元に戻せます**（`--revert`）

### zip を入手する

手元の PC のブラウザで配布ページを開きます。

```
https://github.com/rin-ofumi/OctoPrint-SwitchBotView
```

緑色の **`<> Code`** ボタン → **「Download ZIP」** を押すと、次の名前で保存されます。

```
OctoPrint-SwitchBotView-main.zip
```

末尾の `-main` はブランチ名です。GitHub が自動で付けるもので、**これで正しい**です。

> **Releases ページに `OctoPrint-SwitchBotView.zip` が添付されている場合**は、
> そちらでも構いません。後述の名前を揃える操作が不要になります。

### zip を Raspberry Pi に転送する

ダウンロードした zip を Pi のホームフォルダへ送ります。

> **重要**: 以下は **Pi にログインした画面ではなく、手元の PC** で実行します。
> SSH でログイン中のウィンドウとは別に、**もう 1 つターミナルを開いて**ください。
> （Pi 側で実行しても、Pi の中にそのファイルは無いので失敗します）

**方法 A: コマンドで送る（Windows 10/11、Mac、Linux 共通）**

Windows 10/11 には転送コマンド `scp` が標準で入っています。
手元の PC で PowerShell（Mac / Linux ならターミナル）を開いて実行します。

```powershell
scp "C:\Users\自分\Downloads\OctoPrint-SwitchBotView-main.zip" ユーザー名@octopi.local:~/
```

Mac / Linux の場合はこちらです。

```bash
scp ~/Downloads/OctoPrint-SwitchBotView-main.zip ユーザー名@octopi.local:~/
```

- 前半は**手元の PC 上の zip の場所**です。エクスプローラでファイルを右クリック →
  「パスのコピー」で正確に貼り付けられます
- `ユーザー名` は Pi にログインするときのものに置き換えます
- 末尾の **`:~/` は「相手のホームフォルダへ」**という意味です。**この記号を省くと転送されません**
- パスワードを聞かれたら Pi のパスワードを入力します

**方法 B: 画面上の操作で送る（WinSCP）**

コマンドに抵抗がある場合は、[WinSCP](https://winscp.net/) などの転送ソフトが使えます。

1. WinSCP を起動する
2. プロトコルに **SFTP**、ホスト名に `octopi.local`（または Pi の IP アドレス）、
   ユーザー名とパスワードを入力してログインする
3. 左側が手元の PC、右側が Pi です。**zip を右側へドラッグ**する

### 展開してフォルダ名を揃える

ここから先は **Pi にログインした画面**での操作に戻ります。まず転送できたか確認します。

```bash
ls ~/OctoPrint-SwitchBotView-main.zip
```

ファイル名がそのまま表示されれば成功です。`No such file or directory` と出た場合は
転送できていないので、上の手順をやり直してください。

展開します。

```bash
cd ~ && unzip -o OctoPrint-SwitchBotView-main.zip
```

**フォルダ名から `-main` を取り除きます。** 以降の手順のパスをこれで統一します。

```bash
mv OctoPrint-SwitchBotView-main OctoPrint-SwitchBotView
```

> **Releases から `OctoPrint-SwitchBotView.zip` を落とした方**は、展開した時点で
> 既に `OctoPrint-SwitchBotView` になっています。上の名前変更は**不要**です
> （実行すると「そんなファイルは無い」と言われますが、害はありません）。

正しいフォルダができたか確認します。

```bash
ls ~/OctoPrint-SwitchBotView
```

`setup.py` や `tools` が見えれば成功です。

### 実行する

まず、**何も変更せずに現状だけ確認**します。ここで各項目の状態が分かります。

```bash
sudo python3 ~/OctoPrint-SwitchBotView/tools/setup_bluetooth.py --check
```

こういう表示になります。

```
=== 現在の状態 ===
  [OK]   bluetoothd は --experimental 付きで起動しています
  [注意] RSSISamplingPeriod が未設定です（BlueZ の既定 0xFF＝1機器1回のみ報告）
  [OK]   ユーザー xxxx は bluetooth グループに所属しています
  [OK]   Bluetooth アダプタは UP RUNNING です
```

| 表示 | 意味 |
|------|------|
| `[OK]` | 設定済み。何もしません |
| `[注意]` | 未設定。実行すると設定されます |
| `[失敗]` | 問題あり。メッセージに理由が出ます |

内容を確認したら、設定を実行します。

```bash
sudo python3 ~/OctoPrint-SwitchBotView/tools/setup_bluetooth.py
```

変更した項目が `[変更]` として表示され、最後にサービスが再起動されます。
すべて `[OK]` になれば完了です。

グループを変更した場合のみ、反映のため再起動が必要です（その旨が表示されます）。

```bash
sudo reboot
```

> **`[失敗] Bluetooth アダプタが見つかりません` と出た場合**
> Bluetooth 非搭載の機種か、設定で無効化されています。
> [2-B-1 の「何も表示されない場合」](#何も表示されない場合)を参照してください。

**完了したら [手順 3](#3-プラグインをインストールする) へ進んでください。**
（2-B は読む必要がありません）

### 元に戻したいとき

`--revert` を付けると、`--experimental` の設定を削除し、`RSSISamplingPeriod` の行を
コメントアウト（無効化）します。

```bash
sudo python3 ~/OctoPrint-SwitchBotView/tools/setup_bluetooth.py --revert
```

**グループからの除外は行いません**——他のソフトが Bluetooth を使っている可能性があるためです。
必要なら手動で実行してください。

```bash
sudo gpasswd -d $USER bluetooth
```

---

## 2-B. 手動で行う

> **2-A のスクリプトを実行した方は、この節を読む必要はありません。**
> [手順 3](#3-プラグインをインストールする) へ進んでください。

以下の 4 つを順に行います。

### 2-B-1. Bluetooth アダプタを使える状態にする

まず状態を見ます。

```bash
hciconfig
```

こういう表示が出れば、Bluetooth 機能は存在します。

```
hci0:   Type: Primary  Bus: UART
        BD Address: XX:XX:XX:XX:XX:XX  ACL MTU: 1021:8  SCO MTU: 64:1
        UP RUNNING
```

見るべきは最後の行です。

| 表示 | 意味 | やること |
|------|------|----------|
| `UP RUNNING` | 使える状態 | **2-B-2 へ進む** |
| `DOWN` | 機能はあるが電源が入っていない | 下の「`DOWN` だった場合」へ |
| 何も表示されない | Bluetooth 非搭載、または無効化されている | 下の「何も表示されない場合」へ |

#### `DOWN` だった場合

多くは `rfkill`（無線機能のソフト的なロック）が原因です。まず状態を見ます。

```bash
rfkill list
```

`Soft blocked: yes` と出ていたらロックされています。解除します。

```bash
sudo rfkill unblock bluetooth
```

続けてアダプタの電源を入れます。

```bash
sudo hciconfig hci0 up
```

もう一度確認して、`UP RUNNING` に変われば成功です。

```bash
hciconfig
```

> **補足**: この設定は通常、再起動しても保持されます。念のため後で再起動したときに
> もう一度 `hciconfig` を確認しておくと安心です。

#### 何も表示されない場合

2 つの可能性があります。

**(a) Bluetooth 非搭載の機種**（Pi 1 / Pi 2 など）
USB の Bluetooth アダプタ（BLE 対応品）を挿してください。挿した後に `hciconfig` で
`hci0` が現れれば OK です。

**(b) 設定で無効化されている**
設定ファイルを確認します。

```bash
grep -i disable-bt /boot/firmware/config.txt /boot/config.txt
```

`dtoverlay=disable-bt` という行が見つかったら、それが原因です。
ただし **Pi 3 / Pi Zero W では、Bluetooth と GPIO のシリアル通信が同じ回路を取り合います。**
3D プリンタを GPIO ピン経由で接続している場合、この行を消すとプリンタ側の通信に
影響が出ることがあります（USB 接続なら影響ありません）。
心当たりがある場合は、無理に消さず USB の Bluetooth アダプタを追加する方が安全です。

#### サービスが動いているかの確認

```bash
systemctl is-active bluetooth
```

`active` と出れば問題ありません。`inactive` の場合は起動します。

```bash
sudo systemctl enable --now bluetooth
```

### 2-B-2. bluetooth グループに追加する

OctoPrint を動かしているユーザーが `bluetooth` グループに属している必要があります。
現在の所属を確認します。

```bash
id
```

出力の中に `bluetooth` という文字があれば、この手順は飛ばして構いません。
無い場合は追加します（`$USER` は「今ログインしているユーザー」に自動で置き換わるので、
そのままコピーして大丈夫です）。

```bash
sudo usermod -aG bluetooth $USER
```

**グループの変更は再起動しないと反映されません。**

```bash
sudo reboot
```

再起動後、再度 SSH でログインし直して確認します。

```bash
id
```

`bluetooth` が含まれていれば完了です。

### 2-B-3. bluetoothd に `--experimental` を付ける

Linux でパッシブスキャンを使うには、Bluetooth の管理プログラム（bluetoothd）を
`--experimental` オプション付きで起動する必要があります。

> **これは安全な変更ですか?**
> `--experimental` は BlueZ の「まだ標準扱いになっていない機能」を有効にするオプションです。
> パッシブスキャンに必要な機能がここに含まれています。Home Assistant など多くの
> Bluetooth 連携ソフトが同じ設定を要求しており、広く使われている構成です。
> 元に戻したくなったら、[7-4](#7-4-bluetooth-まわりの設定を元に戻す) の 1 行のコマンドで削除できます。

**まず bluetoothd の場所を確認します。**

```bash
ls /usr/libexec/bluetooth/bluetoothd
```

パスがそのまま表示されれば OK です。`No such file or directory` と出た場合は、
代わりに次を試してください。

```bash
ls /usr/lib/bluetooth/bluetoothd
```

**どちらで見つかったかを覚えておいてください。** 次で使います。

設定用のフォルダを作ります。

```bash
sudo mkdir -p /etc/systemd/system/bluetooth.service.d
```

`/usr/libexec/...` の方が見つかった場合は、次をそのまま貼り付けます。
（`EOF` までが 1 つのコマンドです。最後の `EOF` まで含めてコピーしてください）

```bash
sudo tee /etc/systemd/system/bluetooth.service.d/experimental.conf > /dev/null <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/libexec/bluetooth/bluetoothd --experimental
EOF
```

`/usr/lib/...` の方だった場合は、こちらを使います。

```bash
sudo tee /etc/systemd/system/bluetooth.service.d/experimental.conf > /dev/null <<'EOF'
[Service]
ExecStart=
ExecStart=/usr/lib/bluetooth/bluetoothd --experimental
EOF
```

> **`ExecStart=` が 2 行あるのはなぜ?**
> 1 行目の空の `ExecStart=` は「元の起動コマンドを取り消す」という意味です。
> これを書かないと元のコマンドと 2 重になってエラーになります。systemd の作法です。

設定を反映します。

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl restart bluetooth
```

反映されたか確認します。表示の中に `--experimental` を含む行があれば成功です。
`q` キーで表示を閉じます。

```bash
systemctl status bluetooth
```

```
Main PID: 1234 (bluetoothd)
  CGroup: /system.slice/bluetooth.service
          └─1234 /usr/libexec/bluetooth/bluetoothd --experimental
```

### 2-B-4. 報告頻度を上げる

**この設定を飛ばすと、温度がほとんど更新されません。** 必ず行ってください。

BlueZ には「1 台につき広告を何回報告するか」の設定があり、既定値は
`0xFF`＝**監視期間中に 1 回だけ**です。これを「すべて報告する」に変更します。

現在の設定を確認します。

```bash
grep -A3 "\[AdvMon\]" /etc/bluetooth/main.conf
```

`RSSISamplingPeriod` の行が無い、またはコメント（先頭が `#`）になっていれば、
次を実行して追記します。

```bash
sudo tee -a /etc/bluetooth/main.conf > /dev/null <<'EOF'

[AdvMon]
RSSISamplingPeriod=0x00
EOF
```

> **注意**: 既に `[AdvMon]` セクションがある場合は、上のコマンドではなく
> `sudo nano /etc/bluetooth/main.conf` で該当箇所を直接編集してください。
> セクションが 2 つあると正しく読まれません。

```bash
sudo systemctl restart bluetooth
```

これは「受信した広告をすべて報告する」設定です。こちらから電波を出すわけでは
ないので、**SwitchBot 側の電池消費には影響しません**。

---

## 3. プラグインをインストールする

方法が 2 つあります。**方法 A の方が簡単です。**

### 方法 A: OctoPrint の画面から入れる（推奨）

1. ブラウザで OctoPrint を開きます
2. 右上のレンチアイコン →「プラグインマネージャ」
3. 「さらに入手...」ボタンを押す
4. 一番下の「**URL から...**」に次を貼り付けます

```
https://github.com/rin-ofumi/OctoPrint-SwitchBotView/archive/main.zip
```

5. 「インストール」を押す
6. 完了後、再起動を促されるので従う

**ダウンロードもファイル転送も不要**で、OctoPrint が直接取得します。

> 手元にダウンロード済みの zip がある場合は、「URL から...」の代わりに
> 「**ファイルから...**」を選んでその zip を指定しても構いません。
> ファイル名は `-main` が付いたままで問題ありません。

### 方法 B: コマンドから入れる

手順 2-A で zip を転送・展開済みであることが前提です。まだの場合は
[zip を入手する](#zip-を入手する)から順に実施してください。

**`setup.py` があることを必ず確認してください。** ここが最重要です。

```bash
ls ~/OctoPrint-SwitchBotView
```

`setup.py` が一覧に見えれば正しい状態です。見えない場合は zip の中身が違います。

次に OctoPrint 専用の Python 環境に切り替えます。

```bash
source ~/oprint/bin/activate
```

行の先頭が `(oprint)` に変われば成功です。**この表示が出ている状態でインストールします。**

```bash
pip install ~/OctoPrint-SwitchBotView
```

必要なライブラリ（bleak）も自動で一緒に入ります。32bit の Pi では、その場で
ビルドが走って**数分から十数分かかる**ことがあります。焦らず待ってください。

エラーで止まった場合は、ビルドに必要な道具を入れてからやり直します。

```bash
sudo apt install -y python3-dev build-essential
```

最後に OctoPrint を再起動します。

```bash
sudo service octoprint restart
```

---

## 4. 受信できるか単体で確認する

zip を Pi に展開してある場合、OctoPrint を通さずに受信テストができます。
問題の切り分けに便利です。

```bash
source ~/oprint/bin/activate
```

```bash
python ~/OctoPrint-SwitchBotView/tools/sb_scan_test.py 60
```

60 秒間スキャンし、こういう行が流れれば成功です。

```
XX:XX:XX:XX:XX:XX  Meter           24.8C   38%  batt 100%  rssi -55
```

何も出ない場合は、[6. うまくいかないとき](#6-うまくいかないとき) を参照してください。

---

## 5. プラグインを設定する

ブラウザで OctoPrint を開き、レンチアイコン → 左メニューの一番下あたりにある
**SwitchBot View** を選びます。

### 5-1. 表示するデバイスを選ぶ

画面上部の「受信状態」が **「BLE パッシブ受信中」** になっていることを確認します。

しばらく待つと「デバイス一覧」に、受信できた SwitchBot 温湿度計が並びます。
近所の他家の機器も拾うことがあるので、**自分の機器を見分ける目安**は次の 2 つです。

- **RSSI**（電波の強さ）の数値が大きい（`-50` は近い、`-90` は遠い）
- 温度・湿度が手元の SwitchBot 本体の表示と一致している

見つけたら、その行の右端の「選択」ボタンを押します。MAC アドレス欄に自動入力されます。

MAC アドレスが分かっている場合は、直接入力しても構いません。

**最後に画面右下の「Save」を必ず押してください。**

### 5-2. 表示内容を調整する

| 設定 | 説明 |
|------|------|
| ラベル | 温度の前に出す文字（例: `室温`、`庫内温度`）。空欄なら何も出ません |
| 小数桁数 | `1` なら 24.8℃、`0` なら 25℃ |
| 湿度も表示する | 温度の後ろに `38%` のように付けます |
| 温度グラフに重ねて表示する | Temperature タブのグラフに線を追加します |
| グラフの線の色 | 色見本から選ぶか `#RRGGBB` で直接指定します |

設定後、画面上部のバーに温度が出れば完了です。

---

## 6. うまくいかないとき

まず OctoPrint の設定画面（SwitchBot View）の **「受信状態」の文言**を見てください。
原因と対処が書かれています。

| 症状・表示 | 原因 | 対処 |
|------|------|------|
| `--℃` のまま変わらない | まだ 1 度も受信できていない | 以下の項目を順に確認 |
| 受信状態に `--experimental が必要` と出る | 手順 2 が未実施か失敗している | [2-A](#2-a-一括設定スクリプトで行う推奨) または [2-B-3](#2-b-3-bluetoothd-に---experimental-を付ける) をやり直す |
| 受信状態に `bluetooth グループ` と出る | グループ追加が未実施 | [2-B-2](#2-b-2-bluetooth-グループに追加する) をやり直す |
| 受信状態に `アダプタが見つかりません` と出る | Bluetooth が `DOWN` | [2-B-1](#2-b-1-bluetooth-アダプタを使える状態にする) をやり直す |
| 受信状態に `bleak がインストールされていません` と出る | 別の Python 環境に入れてしまった | `(oprint)` が付いた状態で入れ直す |
| デバイス一覧が空のまま | 電波が届いていない | SwitchBot を Pi に近づけて 1 分待つ |
| **温度の数値が変わらない** | 室温が安定していて値に変化がない（**多くはこれです。正常な状態です**） | 設定画面の「最終受信」を見てください。進んでいれば受信できています。数値は**変化したときだけ**動きます |
| **「最終受信」が進まない** | その機器からの電波が届いていない、または電池切れ | 下記「電波が届いているかの確認」へ |
| 表示される温度が本体の表示と違う | 別の機器（近隣の SwitchBot など）を選んでいる | 一覧の温度・湿度が本体の表示と一致する行を探し、選び直してください |
| **受信までに数分かかる / 更新が遅い** | `RSSISamplingPeriod` が既定の `0xFF`（1台1回のみ報告） | [2-B-4](#2-b-4-報告頻度を上げる) を実施 |

### 電波が届いているかの確認

対象の機器の行にある **RSSI**（電波の強さ）を見ます。単位は dBm で、**0 に近いほど強い**信号です。

| RSSI の目安 | 状態 |
|-------------|------|
| `-50` 〜 `-70` | 良好 |
| `-70` 〜 `-85` | やや弱い。受信が途切れがちになることがある |
| `-85` 以下 | 弱い。受信できない時間が増える |

弱い場合は、**機器を選び直すのではなく、電波環境の方を改善**してください。

- SwitchBot と Pi の距離を縮める
- 間にある金属（プリンタの筐体、ラック、アルミ枠など）を避ける
- Pi の Bluetooth は基板上の小さなアンテナなので、**金属ケースに入れていると大きく弱まります**

RSSI が十分強いのに「最終受信」が進まない場合は、**SwitchBot 本体の電池**を確認してください。
本体の液晶が消えている、表示が薄いといった症状があれば電池切れです。

設定の過不足は、次のコマンドでまとめて確認できます（何も変更しません）。

```bash
sudo python3 ~/OctoPrint-SwitchBotView/tools/setup_bluetooth.py --check
```

さらに詳しく調べたい場合は、OctoPrint のログを見ます。

```bash
tail -n 50 ~/.octoprint/logs/octoprint.log
```

`switchbotview` を含む行に、より詳しい情報が出ています。

調査用のスクリプトが他にもあります。用途は
[tools/README.md](tools/README.md) を参照してください。

Bluetooth の設定を元に戻したい場合は、
[7-4. Bluetooth まわりの設定を元に戻す](#7-4-bluetooth-まわりの設定を元に戻す) を参照してください。

---

## 7. アンインストール

「どこまで消したいか」で作業量が変わります。まず下の表で目的を決めてください。
**上から順に、後戻りしやすい順番**に並んでいます。

| 目的 | 作業 | 元に戻すのは |
|------|------|--------------|
| 一時的に表示を止めたい | [7-1](#7-1-一時的に止める一番手軽) 無効化のみ | 数秒（スイッチを戻すだけ） |
| プラグインを消したい | [7-2](#7-2-プラグインをアンインストールする) アンインストール | 数分（入れ直し） |
| 設定値も消したい | 7-2 ＋ [7-3](#7-3-設定値を消す) | 設定し直しが必要 |
| Pi を導入前の状態に戻したい | 7-2 ＋ 7-3 ＋ [7-4](#7-4-bluetooth-まわりの設定を元に戻す) ＋ [7-5](#7-5-残りのファイルを消す) | 手順書のやり直し |

通常は **7-1 か 7-2 で十分**です。7-4 以降は Pi 全体の設定に触るので、他の用途で
Bluetooth を使っていないことを確認してから実施してください。

---

### 7-1. 一時的に止める（一番手軽）

「しばらく使わないが、また使うかもしれない」場合はこちらです。

1. ブラウザで OctoPrint を開く
2. レンチアイコン →「プラグインマネージャ」
3. 一覧の **SwitchBot View** の行にあるトグルスイッチを OFF にする
4. 再起動を促されたら従う

これで画面上部の温度表示が消え、BLE の受信も止まります。
設定値（MAC アドレスなど）はそのまま残るので、**スイッチを ON に戻すだけで元通り**です。

---

### 7-2. プラグインをアンインストールする

#### 方法 A: 画面から（推奨）

1. レンチアイコン →「プラグインマネージャ」
2. 一覧の **SwitchBot View** の行、右端のゴミ箱アイコンを押す
3. 確認ダイアログで「アンインストール」を選ぶ
4. 完了後、再起動を促されるので従う

SSH もコマンドも不要です。

#### 方法 B: コマンドから

OctoPrint 専用の Python 環境に切り替えます。行頭が `(oprint)` に変わることを確認してください。

```bash
source ~/oprint/bin/activate
```

```bash
pip uninstall -y OctoPrint-SwitchBotView
```

```bash
sudo service octoprint restart
```

> **`(oprint)` が付いていないとどうなる?**
> 別の Python 環境を探しに行き、「そんなパッケージは無い」と言われます。
> その場合は消えていないので、`source` からやり直してください。

#### 画面が開かなくなってアンインストールできない場合

プラグインが原因で OctoPrint 自体が起動しなくなった場合の緊急手段です。

```bash
sudo service octoprint stop
```

設定ファイルを開きます（`nano` は文字だけの簡易エディタです）。

```bash
nano ~/.octoprint/config.yaml
```

`plugins:` という行を探し、その下に次の 2 行を追加します（インデントの半角スペースも
そのまま入れてください）。

```yaml
  _disabled:
  - switchbotview
```

`Ctrl` + `O` → `Enter` で保存、`Ctrl` + `X` で終了します。

```bash
sudo service octoprint start
```

プラグインを読み込まずに起動するので、画面からアンインストールできるようになります。

---

### 7-3. 設定値を消す

MAC アドレスなどの設定は、アンインストールしても `~/.octoprint/config.yaml` に残ります。
再インストールの予定があるならむしろ残しておくと便利です。消す場合は次のようにします。

```bash
sudo service octoprint stop
```

```bash
nano ~/.octoprint/config.yaml
```

`plugins:` の下にある `switchbotview:` から始まるブロック（その下のインデントされた行も
まとめて）を削除し、保存して終了します。

```bash
sudo service octoprint start
```

> **不安な場合**: 編集前にバックアップを取っておくと安全です。
> ```bash
> cp ~/.octoprint/config.yaml ~/config.yaml.backup
> ```

---

### 7-4. Bluetooth まわりの設定を元に戻す

手順 2 で行った **Pi 全体に関わる設定** を戻します。
**他のソフトで Bluetooth を使っている場合は実施しないでください。**

一括設定スクリプト（2-A）を使った場合は、次の 1 コマンドで戻せます
（`--experimental` の削除と `RSSISamplingPeriod` の無効化を行います）。

```bash
sudo python3 ~/OctoPrint-SwitchBotView/tools/setup_bluetooth.py --revert
```

以下は手動で戻す場合の手順です。

#### `--experimental` の設定を削除する

```bash
sudo rm /etc/systemd/system/bluetooth.service.d/experimental.conf
```

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl restart bluetooth
```

消えたことを確認します。表示の中に `--experimental` が無ければ完了です（`q` で閉じます）。

```bash
systemctl status bluetooth
```

#### bluetooth グループから外す

```bash
sudo gpasswd -d $USER bluetooth
```

グループの変更は再起動で反映されます。

```bash
sudo reboot
```

---

### 7-5. 残りのファイルを消す

#### 一緒に入ったライブラリ

プラグインと一緒に `bleak` と `dbus-fast` が入っています。これらは自動では消えません。
**他のプラグインが使っていないことを確認してから**実行してください（通常は使っていません）。

```bash
source ~/oprint/bin/activate
```

```bash
pip uninstall -y bleak dbus-fast
```

#### 展開したソースフォルダ

方法 B でインストールした場合、展開したフォルダが残っています。
インストール後は不要なので削除できます。

```bash
rm -rf ~/OctoPrint-SwitchBotView
```

転送した zip ファイルも残っていれば削除します。

```bash
rm -f ~/OctoPrint-SwitchBotView-main.zip ~/OctoPrint-SwitchBotView.zip
```

> **`rm -rf` は取り消せません。** 打ち込む前に、パスが合っているか必ず確認してください。
> 不安な場合は先に `ls ~/OctoPrint-SwitchBotView` で中身を見てからにしましょう。
