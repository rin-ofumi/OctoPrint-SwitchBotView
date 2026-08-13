#!/usr/bin/env python3
# coding=utf-8
"""OctoPrint-SwitchBotView 用 Bluetooth 一括設定スクリプト.

パッシブ受信に必要な OS 側の設定をまとめて行う。root 権限が必要なため、
OctoPrint のプラグイン本体からは実行できない。

    sudo python3 tools/setup_bluetooth.py           設定する
    sudo python3 tools/setup_bluetooth.py --check   現在の状態を確認するだけ
    sudo python3 tools/setup_bluetooth.py --revert  設定を元に戻す

行う内容:
  1. bluetoothd を --experimental 付きで起動する設定
     （BlueZ の AdvertisementMonitor = パッシブ受信に必要）
  2. /etc/bluetooth/main.conf の [AdvMon] RSSISamplingPeriod を 0x00 に
     （既定の 0xFF は「1 機器につき 1 回だけ報告」で更新が極端に遅くなる）
  3. 実行ユーザーを bluetooth グループへ追加
  4. rfkill の解除とアダプタの電源投入

いずれも実行前に現状を確認し、既に正しければ何もしない（再実行しても安全）。
main.conf は書き換え前にバックアップを取る。
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import time

DROPIN_DIR = "/etc/systemd/system/bluetooth.service.d"
DROPIN_PATH = os.path.join(DROPIN_DIR, "experimental.conf")
MAIN_CONF = "/etc/bluetooth/main.conf"
BLUETOOTHD_CANDIDATES = (
    "/usr/libexec/bluetooth/bluetoothd",
    "/usr/lib/bluetooth/bluetoothd",
)
SAMPLING_KEY = "RSSISamplingPeriod"
SAMPLING_VALUE = "0x00"

OK = "  [OK]   "
CHANGED = "  [変更] "
WARN = "  [注意] "
FAIL = "  [失敗] "


def run(command):
    """コマンドを実行し (終了コード, 出力) を返す."""
    try:
        proc = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
        )
        return proc.returncode, proc.stdout.strip()
    except FileNotFoundError:
        return 127, "コマンドが見つかりません: {}".format(command[0])


def find_bluetoothd():
    for path in BLUETOOTHD_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


def target_user():
    """sudo の呼び出し元ユーザーを返す."""
    user = os.environ.get("SUDO_USER")
    if user and user != "root":
        return user
    return None


# -- 1. --experimental -----------------------------------------------------


def dropin_contents(bluetoothd):
    return "[Service]\nExecStart=\nExecStart={} --experimental\n".format(bluetoothd)


def check_experimental():
    code, out = run(["systemctl", "show", "bluetooth.service", "-p", "ExecStart"])
    if code != 0:
        return None
    return "--experimental" in out


def ensure_experimental(apply_changes):
    bluetoothd = find_bluetoothd()
    if bluetoothd is None:
        print(FAIL + "bluetoothd が見つかりません: {}".format(", ".join(BLUETOOTHD_CANDIDATES)))
        return False, False

    if check_experimental():
        print(OK + "bluetoothd は --experimental 付きで起動しています")
        return True, False

    if not apply_changes:
        print(WARN + "bluetoothd に --experimental が付いていません（未設定）")
        return False, False

    os.makedirs(DROPIN_DIR, exist_ok=True)
    with open(DROPIN_PATH, "w", encoding="utf-8") as handle:
        handle.write(dropin_contents(bluetoothd))
    print(CHANGED + "{} を作成しました".format(DROPIN_PATH))
    return True, True


def revert_experimental():
    if os.path.exists(DROPIN_PATH):
        os.remove(DROPIN_PATH)
        print(CHANGED + "{} を削除しました".format(DROPIN_PATH))
        return True
    print(OK + "--experimental の設定ファイルはありません")
    return False


# -- 2. RSSISamplingPeriod -------------------------------------------------


def read_main_conf():
    if not os.path.exists(MAIN_CONF):
        return None
    with open(MAIN_CONF, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def current_sampling_period(text):
    """有効化されている RSSISamplingPeriod の値を返す（無ければ None）."""
    if text is None:
        return None
    for line in text.splitlines():
        match = re.match(r"^\s*" + SAMPLING_KEY + r"\s*=\s*(\S+)", line)
        if match:
            return match.group(1)
    return None


def apply_sampling_period(text):
    """[AdvMon] の RSSISamplingPeriod を設定した本文を返す."""
    setting = "{}={}".format(SAMPLING_KEY, SAMPLING_VALUE)
    lines = (text or "").splitlines()

    # 既に有効な行があれば置き換える
    for index, line in enumerate(lines):
        if re.match(r"^\s*" + SAMPLING_KEY + r"\s*=", line):
            lines[index] = setting
            return "\n".join(lines) + "\n"

    # [AdvMon] セクションがあれば、その直後に差し込む
    for index, line in enumerate(lines):
        if re.match(r"^\s*\[AdvMon\]\s*$", line, re.IGNORECASE):
            lines.insert(index + 1, setting)
            return "\n".join(lines) + "\n"

    # セクションごと追記する
    if lines and lines[-1].strip() != "":
        lines.append("")
    lines.append("[AdvMon]")
    lines.append(setting)
    return "\n".join(lines) + "\n"


def ensure_sampling_period(apply_changes):
    text = read_main_conf()
    if text is None:
        print(WARN + "{} が見つかりません".format(MAIN_CONF))
        if not apply_changes:
            return False, False
        text = ""

    current = current_sampling_period(text)
    if current is not None and current.lower() == SAMPLING_VALUE:
        print(OK + "{} は {} です".format(SAMPLING_KEY, SAMPLING_VALUE))
        return True, False

    if current is None:
        print(WARN + "{} が未設定です（BlueZ の既定 0xFF＝1機器1回のみ報告）".format(SAMPLING_KEY))
    else:
        print(WARN + "{} が {} になっています".format(SAMPLING_KEY, current))

    if not apply_changes:
        return False, False

    if os.path.exists(MAIN_CONF):
        backup = "{}.bak-{}".format(MAIN_CONF, time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(MAIN_CONF, backup)
        print(CHANGED + "バックアップを作成しました: {}".format(backup))

    with open(MAIN_CONF, "w", encoding="utf-8") as handle:
        handle.write(apply_sampling_period(text))
    print(CHANGED + "{} を {} に設定しました".format(SAMPLING_KEY, SAMPLING_VALUE))
    return True, True


def revert_sampling_period():
    text = read_main_conf()
    if text is None:
        return False

    lines = text.splitlines()
    changed = False
    for index, line in enumerate(lines):
        if re.match(r"^\s*" + SAMPLING_KEY + r"\s*=", line):
            lines[index] = "#" + line
            changed = True

    if not changed:
        print(OK + "{} は設定されていません".format(SAMPLING_KEY))
        return False

    with open(MAIN_CONF, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print(CHANGED + "{} をコメントアウトしました".format(SAMPLING_KEY))
    return True


# -- 3. bluetooth グループ --------------------------------------------------


def ensure_group(apply_changes):
    user = target_user()
    if user is None:
        print(WARN + "sudo の呼び出し元が判別できないため、グループ設定は飛ばします")
        print("       手動で実行してください: sudo usermod -aG bluetooth <ユーザー名>")
        return True, False

    code, out = run(["id", "-nG", user])
    if code == 0 and "bluetooth" in out.split():
        print(OK + "ユーザー {} は bluetooth グループに所属しています".format(user))
        return True, False

    if not apply_changes:
        print(WARN + "ユーザー {} が bluetooth グループに入っていません".format(user))
        return False, False

    code, out = run(["usermod", "-aG", "bluetooth", user])
    if code != 0:
        print(FAIL + "グループ追加に失敗しました: {}".format(out))
        return False, False

    print(CHANGED + "ユーザー {} を bluetooth グループに追加しました（再起動で反映）".format(user))
    return True, True


# -- 4. アダプタ ------------------------------------------------------------


def ensure_adapter(apply_changes):
    code, out = run(["rfkill", "list", "bluetooth"])
    if code == 0 and "Soft blocked: yes" in out:
        if not apply_changes:
            print(WARN + "Bluetooth が rfkill でソフトブロックされています")
            return False, False
        run(["rfkill", "unblock", "bluetooth"])
        print(CHANGED + "rfkill のブロックを解除しました")

    code, out = run(["hciconfig"])
    if code == 127:
        print(WARN + "hciconfig が無いためアダプタ状態を確認できません")
        return True, False

    if not out:
        print(FAIL + "Bluetooth アダプタが見つかりません（非搭載機の可能性）")
        return False, False

    if "UP RUNNING" in out:
        print(OK + "Bluetooth アダプタは UP RUNNING です")
        return True, False

    if not apply_changes:
        print(WARN + "Bluetooth アダプタが DOWN です")
        return False, False

    run(["hciconfig", "hci0", "up"])
    code, out = run(["hciconfig"])
    if "UP RUNNING" in out:
        print(CHANGED + "Bluetooth アダプタを UP にしました")
        return True, True

    print(FAIL + "Bluetooth アダプタを UP にできませんでした")
    return False, False


# -- メイン -----------------------------------------------------------------


def restart_services():
    print("")
    print("サービスを再起動します...")
    run(["systemctl", "daemon-reload"])
    code, out = run(["systemctl", "restart", "bluetooth"])
    if code != 0:
        print(FAIL + "bluetooth の再起動に失敗しました: {}".format(out))
        return False
    print(OK + "bluetooth を再起動しました")

    code, out = run(["systemctl", "restart", "octoprint"])
    if code == 0:
        print(OK + "octoprint を再起動しました")
    else:
        print(WARN + "octoprint の再起動はご自身で行ってください")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="OctoPrint-SwitchBotView 用の Bluetooth 設定を行います。"
    )
    parser.add_argument("--check", action="store_true", help="確認のみ（変更しない）")
    parser.add_argument("--revert", action="store_true", help="設定を元に戻す")
    args = parser.parse_args()

    if os.geteuid() != 0:
        print("root 権限が必要です。次のように実行してください:")
        print("    sudo python3 {}".format(sys.argv[0]))
        return 1

    print("")
    if args.revert:
        print("=== 設定を元に戻します ===")
        changed = revert_experimental()
        changed = revert_sampling_period() or changed
        print("")
        print(WARN + "bluetooth グループからの除外は行いません。必要なら手動で:")
        print("       sudo gpasswd -d <ユーザー名> bluetooth")
        if changed:
            restart_services()
        return 0

    apply_changes = not args.check
    print("=== 現在の状態 ===" if args.check else "=== 設定を行います ===")

    results = []
    results.append(ensure_experimental(apply_changes))
    results.append(ensure_sampling_period(apply_changes))
    results.append(ensure_group(apply_changes))
    results.append(ensure_adapter(apply_changes))

    all_ok = all(ok for ok, _ in results)
    any_changed = any(changed for _, changed in results)

    print("")
    if args.check:
        if all_ok:
            print("すべて設定済みです。")
        else:
            print("未設定の項目があります。次のコマンドで設定できます:")
            print("    sudo python3 {}".format(sys.argv[0]))
        return 0 if all_ok else 1

    if any_changed:
        restart_services()

    print("")
    if all_ok:
        print("完了しました。OctoPrint の設定画面でデバイス一覧を確認してください。")
        if any(changed for ok, changed in results):
            print("グループを変更した場合は、反映のため再起動してください: sudo reboot")
    else:
        print("一部の設定に失敗しました。上の [失敗] [注意] の行を確認してください。")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
