# coding=utf-8

########################################################################################

plugin_identifier = "switchbotview"
plugin_package = "octoprint_switchbotview"
plugin_name = "OctoPrint-SwitchBotView"
plugin_version = "0.4.1"
plugin_description = "SwitchBot 温湿度計の BLE アドバタイズを受信し、ナビゲーションバーに温度を表示します"
plugin_author = "rin-ofumi"
plugin_author_email = "rin-ofumi@users.noreply.github.com"
plugin_url = "https://github.com/rin-ofumi/OctoPrint-SwitchBotView"
plugin_license = "AGPLv3"

# BLE アドバタイズ受信に bleak (MIT) を使う。BlueZ に D-Bus 経由でアクセスする。
# 4.0 での破壊的変更を避けるため上限を付けておく。
plugin_requires = ["bleak>=0.21.0,<4"]

plugin_additional_data = []
plugin_additional_packages = []
plugin_ignored_packages = []
additional_setup_parameters = {"python_requires": ">=3.8,<4"}

########################################################################################

from setuptools import setup

try:
    import octoprint_setuptools
except Exception:
    print(
        "Could not import OctoPrint's setuptools, are you sure you are running that "
        "under the same python installation that OctoPrint is installed under?"
    )
    import sys

    sys.exit(-1)

setup_parameters = octoprint_setuptools.create_plugin_setup_parameters(
    identifier=plugin_identifier,
    package=plugin_package,
    name=plugin_name,
    version=plugin_version,
    description=plugin_description,
    author=plugin_author,
    mail=plugin_author_email,
    url=plugin_url,
    license=plugin_license,
    requires=plugin_requires,
    additional_packages=plugin_additional_packages,
    ignored_packages=plugin_ignored_packages,
    additional_data=plugin_additional_data,
)

if len(additional_setup_parameters):
    from octoprint.util import dict_merge

    setup_parameters = dict_merge(setup_parameters, additional_setup_parameters)

setup(**setup_parameters)
