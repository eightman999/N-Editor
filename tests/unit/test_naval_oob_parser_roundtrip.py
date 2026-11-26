# Copyright (c) eightman 2005-2025
# Rights reserved by Furin-lab
# 動作設計: test_naval_oob_parser_roundtrip NavalOOBParserの往復検証テスト
"""NavalOOBParser の往復(round-trip)検証テスト。

NavalOOBParser (parser/NavalOOBParser.py) には parse() の逆方向
(パース結果dict -> OOBテキスト) の serialize APIが存在しない。
書き出しは NavalExportController (controllers/naval_export_controller.py) が
models.data_models の Fleet/TaskForce/Ship を入力として担う別系統になっている。

そのため本テストは「parse -> serialize -> reparse の同一性」を次の3層で検証する:

1. 決定性       : 同一入力を新しいパーサーインスタンスで2回パースして同一構造になること。
                  (PLYの lexer / parser / current_override_name がモジュールグローバルの
                  ため、パース間の状態持ち越しによる回帰をここで検出する)
2. 構造検証     : EXAMPLE/naval_oob.txt (gitignore対象のローカルフィクスチャ) の
                  パース結果が期待する艦隊構造と一致すること。
3. 書き出し往復 : NavalExportController.export_to_hoi4_format() を serialize 相当として、
                  モデル -> テキスト -> parse() -> モデル再構築 -> 再テキスト が
                  固定点(テキスト完全一致)に達し、再パース結果も一致すること。

EXAMPLE/ が無い環境(CI等)でも 1 と 3 はインライン最小フィクスチャで実行される。
"""

import os
import sys
import tempfile
import unittest

# プロジェクトルートをパスに追加
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

try:
    from parser.NavalOOBParser import NavalOOBParser
    _PARSER_IMPORT_ERROR = ""
except Exception as exc:  # plyが未導入の環境ではPLY依存テストをスキップする
    NavalOOBParser = None
    _PARSER_IMPORT_ERROR = str(exc)

from controllers.naval_export_controller import NavalExportController
from models.data_models import Fleet, Ship, TaskForce

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '../..'))
_EXAMPLE_OOB_PATH = os.path.join(_ROOT, 'EXAMPLE', 'naval_oob.txt')

_HAVE_PARSER = NavalOOBParser is not None
_SKIP_REASON = "parser.NavalOOBParser をimportできない(ply未導入等): " + _PARSER_IMPORT_ERROR

# EXAMPLE/naval_oob.txt と同型のインライン最小フィクスチャ
# (EXAMPLE/ はgitignore対象でCIには存在しないため、決定性検証用に最小限を複製する)
MINIMAL_OOB = """units = {
\tfleet = {
\t\tname = "護衛艦隊"
\t\tnaval_base = 1234
\t\ttask_force = {
\t\t\tname = "第一護衛隊"
\t\t\tlocation = 1234
\t\t\tship = {
\t\t\t\tname = "DD Test"
\t\t\t\tdefinition = destroyer
\t\t\t\tequipment = {
\t\t\t\t\tdestroyer_1 = {
\t\t\t\t\t\tamount = 1
\t\t\t\t\t\towner = JAP
\t\t\t\t\t\tversion_name = "Test Class"
\t\t\t\t\t}
\t\t\t\t}
\t\t\t}
\t\t}
\t}
}
"""


def _parse(text):
    """新しいパーサーインスタンスでパースするヘルパー"""
    return NavalOOBParser(text).parse()


def _fleet_from_parsed(parsed):
    """parse()結果dictから書き出し用モデル(Fleet)を再構築するヘルパー。

    エクスポータは models.data_models のオブジェクトを受けるためdictを直接は
    渡せない。往復検証(固定点)用にここで変換する。
    """
    fleet_d = parsed['units']['fleet']
    tf_list = fleet_d['task_force']
    if isinstance(tf_list, dict):
        tf_list = [tf_list]
    task_forces = []
    for tf_d in tf_list:
        ship_list = tf_d['ship']
        if isinstance(ship_list, dict):
            ship_list = [ship_list]
        ships = [
            Ship(
                name=s['name'],
                definition=s['definition'],
                equipment=s.get('equipment', {}),
            )
            for s in ship_list
        ]
        task_forces.append(
            TaskForce(name=tf_d['name'], location=tf_d['location'], ships=ships)
        )
    return Fleet(
        name=fleet_d['name'],
        naval_base=fleet_d['naval_base'],
        task_forces=task_forces,
    )


def _export_text(fleet):
    """NavalExportControllerでテキストへ書き出して内容を返すヘルパー"""
    with tempfile.TemporaryDirectory(prefix='nds_oob_roundtrip_') as tmpdir:
        out_path = os.path.join(tmpdir, 'naval_oob_out.txt')
        ok = NavalExportController().export_to_hoi4_format(fleet, out_path)
        if not ok:
            raise AssertionError('export_to_hoi4_format がFalseを返した')
        with open(out_path, 'r', encoding='utf-8') as f:
            return f.read()


@unittest.skipUnless(_HAVE_PARSER, _SKIP_REASON)
class TestNavalOOBParserDeterminism(unittest.TestCase):
    """同一入力の再パース決定性 (serialize不在時の代替検証 その1)"""

    def test_minimal_fixture_parsed_twice_is_identical(self):
        first = _parse(MINIMAL_OOB)
        second = _parse(MINIMAL_OOB)
        self.assertEqual(first, second)

    def test_minimal_fixture_structure(self):
        parsed = _parse(MINIMAL_OOB)
        fleet = parsed['units']['fleet']
        self.assertEqual(fleet['name'], '護衛艦隊')
        self.assertEqual(fleet['naval_base'], 1234)
        tf = fleet['task_force']
        self.assertEqual(tf['name'], '第一護衛隊')
        self.assertEqual(tf['location'], 1234)
        ship = tf['ship']
        self.assertEqual(ship['name'], 'DD Test')
        self.assertEqual(ship['definition'], 'destroyer')
        equip = ship['equipment']['destroyer_1']
        self.assertEqual(equip['amount'], 1)
        self.assertEqual(equip['owner'], 'JAP')
        self.assertEqual(equip['version_name'], 'Test Class')


@unittest.skipUnless(_HAVE_PARSER, _SKIP_REASON)
@unittest.skipUnless(os.path.exists(_EXAMPLE_OOB_PATH),
                     'EXAMPLE/naval_oob.txt が無い環境(CI等)ではスキップ')
class TestNavalOOBParserExampleFixture(unittest.TestCase):
    """EXAMPLE/naval_oob.txt の構造検証 (serialize不在時の代替検証 その2)"""

    @classmethod
    def setUpClass(cls):
        with open(_EXAMPLE_OOB_PATH, 'r', encoding='utf-8') as f:
            cls.example_text = f.read()

    def test_parsed_twice_is_identical(self):
        self.assertEqual(_parse(self.example_text), _parse(self.example_text))

    def test_fleet_structure(self):
        parsed = _parse(self.example_text)
        fleet = parsed['units']['fleet']
        self.assertEqual(fleet['name'], '連合艦隊')
        self.assertEqual(fleet['naval_base'], 6542)
        tf = fleet['task_force']
        self.assertEqual(tf['name'], '第一戦艦部隊')
        self.assertEqual(tf['location'], 6542)
        ships = tf['ship']
        self.assertIsInstance(ships, list)  # 同一キーの重複はリストに畳まれる仕様
        self.assertEqual([s['name'] for s in ships], ['IJN Yamato', 'IJN Musashi'])
        for ship in ships:
            self.assertEqual(ship['definition'], 'battleship')
            equip = ship['equipment']['battleship_1']
            self.assertEqual(equip['amount'], 1)
            self.assertEqual(equip['owner'], 'JAP')
            self.assertEqual(equip['version_name'], 'Yamato Class')

    def test_extract_helpers(self):
        fleets = NavalOOBParser(self.example_text).extract_fleets()
        self.assertEqual(len(fleets), 1)
        self.assertEqual(fleets[0]['name'], '連合艦隊')
        ships = NavalOOBParser(self.example_text).extract_ships()
        self.assertEqual(len(ships), 2)
        self.assertEqual(ships[0]['type'], 'battleship')
        self.assertEqual(ships[0]['design'], 'Yamato Class')
        self.assertEqual(ships[0]['fleet'], '連合艦隊')


@unittest.skipUnless(_HAVE_PARSER, _SKIP_REASON)
class TestNavalOOBExportParseRoundtrip(unittest.TestCase):
    """書き出し(serialize相当) -> parse -> 再書き出し の往復検証 その3"""

    def test_sample_fleet_export_then_parse(self):
        fleet = NavalExportController().create_sample_fleet()
        text = _export_text(fleet)
        parsed = _parse(text)
        fleet_d = parsed['units']['fleet']
        self.assertEqual(fleet_d['name'], '連合艦隊')
        self.assertEqual(fleet_d['naval_base'], 6542)
        ships = fleet_d['task_force']['ship']
        self.assertEqual([s['name'] for s in ships], ['IJN Yamato', 'IJN Musashi'])

    def test_export_parse_reexport_fixed_point(self):
        """serialize -> parse -> モデル再構築 -> serialize がテキスト完全一致になること"""
        fleet1 = NavalExportController().create_sample_fleet()
        text1 = _export_text(fleet1)
        parsed1 = _parse(text1)
        fleet2 = _fleet_from_parsed(parsed1)
        text2 = _export_text(fleet2)
        self.assertEqual(text1, text2)
        self.assertEqual(_parse(text2), parsed1)

    @unittest.skipUnless(os.path.exists(_EXAMPLE_OOB_PATH),
                         'EXAMPLE/naval_oob.txt が無い環境(CI等)ではスキップ')
    def test_export_of_sample_fleet_matches_example_fixture(self):
        """サンプル艦隊の書き出しのパース結果が EXAMPLE/naval_oob.txt のパース結果と一致すること"""
        with open(_EXAMPLE_OOB_PATH, 'r', encoding='utf-8') as f:
            example_text = f.read()
        exported_text = _export_text(NavalExportController().create_sample_fleet())
        self.assertEqual(_parse(exported_text), _parse(example_text))


if __name__ == '__main__':
    unittest.main()
