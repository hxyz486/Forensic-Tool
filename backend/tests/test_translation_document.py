import plistlib
import unittest
from unittest.mock import Mock, patch

from backend.app.translation_document import (
    MAX_DOCUMENT_CHARS,
    MAX_TEXT_CHARS,
    annotate_plist,
    is_plist_document,
    looks_like_plist_document,
    validate_translation_input,
)


HEADER = ('<?xml version="1.0" encoding="UTF-8"?>\n'
          '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
          '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n')


def document(body):
    return HEADER + '<plist version="1.0">' + body + '</plist>'


class TranslationDocumentTests(unittest.TestCase):
    def test_large_data_is_preserved_without_decoding_or_sending_to_model(self):
        original = document('<dict><key>cachedData</key><data>' + 'QUJD' * 25_000
                            + '</data><key>lastLaunch</key><date>2026-10-11T01:02:03Z</date></dict>')
        translate = Mock(side_effect=['缓存数据', '上次启动时间'])
        with patch('base64.b64decode', side_effect=AssertionError('must not decode data')):
            self.assertEqual(validate_translation_input(' \n' + original + '\n '), original)
            self.assertTrue(is_plist_document(original))
            result = annotate_plist(original, translate)
        self.assertEqual([call.args[0] for call in translate.call_args_list], ['cachedData', 'lastLaunch'])
        self.assertEqual(plistlib.loads(original.encode()), plistlib.loads(result.encode()))
        self.assertEqual(result.replace('<!-- 中文：缓存数据 -->', '').replace('<!-- 中文：上次启动时间 -->', ''), original)

    def test_nested_dict_array_and_all_value_types_keep_parsed_evidence(self):
        original = document('''<dict>
<key>outer</key><array><dict><key>count</key><integer>12</integer>
<key>ratio</key><real>1.125</real><key>on</key><true/>
<key>off</key><false/><key>timestamp</key><date>2026-10-11T01:02:03Z</date>
<key>text</key><string>secret &amp; literal -- &lt;key&gt;notAKey&lt;/key&gt;</string>
<key>bytes</key><data>QUJD\nREVG</data></dict><string>array value</string></array></dict>''')
        result = annotate_plist(original, lambda label: '字段 ' + label)
        self.assertEqual(plistlib.loads(original.encode()), plistlib.loads(result.encode()))
        self.assertEqual(result.count('<!-- 中文：'), 8)

    def test_actual_key_events_ignore_comments_string_cdata_and_processing_instructions(self):
        original = document('''<dict><!-- <key>commentFake</key> -->
<?note fake="<key>instructionFake</key>"?>
<key>actual</key><string><![CDATA[<key>cdataFake</key>]]> &lt;key&gt;stringFake&lt;/key&gt;</string>
</dict>''')
        translate = Mock(return_value='真实字段')
        result = annotate_plist(original, translate)
        translate.assert_called_once_with('actual')
        self.assertEqual(result.replace('<!-- 中文：真实字段 -->', ''), original)
        self.assertEqual(plistlib.loads(original.encode()), plistlib.loads(result.encode()))

    def test_escaped_and_cdata_key_names_are_decoded_and_duplicate_labels_cached(self):
        original = document('<dict><key>A &amp; B</key><string>1</string>'
                            '<key><![CDATA[A & B]]></key><string>2</string>'
                            '<key>用户名</key><integer>3</integer></dict>')
        translate = Mock(side_effect=['甲与乙', '用户名称'])
        result = annotate_plist(original, translate)
        self.assertEqual([call.args[0] for call in translate.call_args_list], ['A & B', '用户名'])
        self.assertEqual(result.count('<!-- 中文：甲与乙 -->'), 2)
        self.assertIn('<key>A &amp; B</key><!-- 中文：甲与乙 -->', result)
        self.assertIn('<key><![CDATA[A & B]]></key><!-- 中文：甲与乙 -->', result)
        self.assertEqual(plistlib.loads(original.encode()), plistlib.loads(result.encode()))

    def test_empty_and_whitespace_key_labels_are_not_translated(self):
        original = document('<dict><key/><true/><key></key><false/><key> \t </key><string>x</string></dict>')
        translate = Mock(side_effect=AssertionError('empty labels must be skipped'))
        self.assertEqual(annotate_plist(original, translate), original)
        translate.assert_not_called()

    def test_model_output_is_sanitized_to_a_valid_xml_comment(self):
        original = document('<dict><key>label</key><string>unchanged</string></dict>')
        result = annotate_plist(original, lambda _: '说明 -- <!-- nested --> 末尾-\x00\ud800\ufffe')
        self.assertEqual(plistlib.loads(original.encode()), plistlib.loads(result.encode()))
        comment = result.split('<!-- 中文：', 1)[1].split(' -->', 1)[0]
        self.assertNotIn('--', comment)
        self.assertNotIn('\x00', comment)
        self.assertNotIn('\ud800', comment)
        self.assertNotIn('\ufffe', comment)

    def test_annotation_preserves_unicode_offsets_and_original_formatting(self):
        original = '\ufeff' + document('<dict>\r\n  <key>中文 &amp; English</key>\r\n'
                                      ' <string>字值</string> <key>next</key><real>0.0</real>\r\n</dict>')
        result = annotate_plist(' \n' + original + '\n ', lambda _: '译名')
        self.assertEqual(result.replace('<!-- 中文：译名 -->', ''), original)
        self.assertEqual(plistlib.loads(original.encode()), plistlib.loads(result.encode()))

    def test_standard_apple_doctype_is_not_fetched(self):
        with patch('urllib.request.urlopen', side_effect=AssertionError('must not fetch DTD')):
            original = document('<array><string>Hello</string></array>')
            self.assertTrue(is_plist_document(original))
            self.assertEqual(annotate_plist(original, lambda _: self.fail('no keys')), original)

    def test_xml_without_doctype_and_scalar_root_are_valid(self):
        for original in ('<plist><string>Hello</string></plist>',
                         '<plist version="1.0"><integer>0xFF</integer></plist>',
                         '<plist><dict/></plist>'):
            with self.subTest(original=original):
                self.assertTrue(is_plist_document(original))
                self.assertEqual(annotate_plist(original, lambda _: self.fail('no keys')), original)

    def test_small_regular_text_keeps_original_limit_and_trimming(self):
        self.assertEqual(validate_translation_input(' \nHello\n '), 'Hello')
        self.assertEqual(validate_translation_input('x' * MAX_TEXT_CHARS), 'x' * MAX_TEXT_CHARS)
        self.assertFalse(is_plist_document('An example includes <plist> words'))

    def test_short_suspected_plist_is_validated_without_falling_back_to_plain_text(self):
        invalid = ('<plist', '<!DOCTYPE plist', '<plist><dict><key>incomplete</key>',
                   '<!DOCTYPE plist [<!ENTITY local SYSTEM "file:///C:/secret.txt">]><plist><string>&local;</string></plist>',
                   '<plist><dict><key>wrong order</key><key>not a value</key></dict></plist>',
                   '<?xml version="1.0"?><root><plist><dict/></plist></root>')
        for original in invalid:
            with self.subTest(original=original):
                self.assertLess(len(original), MAX_TEXT_CHARS)
                self.assertTrue(looks_like_plist_document(original))
                with self.assertRaises(ValueError):
                    validate_translation_input(original)
        self.assertFalse(looks_like_plist_document('Explain the <plist> tag.'))
        self.assertEqual(validate_translation_input('Explain the <plist> tag.'), 'Explain the <plist> tag.')
        self.assertTrue(looks_like_plist_document('\ufeff \n' + document('<dict/>')))

    def test_non_utf8_declarations_are_rejected_before_translating(self):
        for encoding in ('UTF-16', 'US-ASCII', 'ISO-8859-1'):
            with self.subTest(encoding=encoding):
                original = f'<?xml version="1.0" encoding="{encoding}"?><plist><dict><key>name</key><string>value</string></dict></plist>'
                translate = Mock()
                self.assertFalse(is_plist_document(original))
                with self.assertRaisesRegex(ValueError, '编码声明必须为 UTF-8'):
                    validate_translation_input(original)
                with self.assertRaisesRegex(ValueError, '编码声明必须为 UTF-8'):
                    annotate_plist(original, translate)
                translate.assert_not_called()
        for encoding in ('UTF-8', 'utf-8', 'UTF8'):
            original = f'<?xml version="1.0" encoding="{encoding}"?><plist><string>中文</string></plist>'
            self.assertTrue(is_plist_document(original))

    def test_oversized_regular_or_invalid_xml_text_is_rejected(self):
        for original, message in (('x' * (MAX_TEXT_CHARS + 1), '普通文本不能超过'),
                                  ('<plist><string>' + 'x' * MAX_TEXT_CHARS + '</string>', 'plist XML 无效'),
                                  ('<root><string>' + 'x' * MAX_TEXT_CHARS + '</string></root>', '普通文本不能超过')):
            with self.subTest(prefix=original[:25]):
                with self.assertRaisesRegex(ValueError, message):
                    validate_translation_input(original)

    def test_maximum_document_limit_applies_before_xml_parse_and_translation(self):
        original = '<plist><string>' + 'x' * MAX_DOCUMENT_CHARS + '</string></plist>'
        translate = Mock()
        with self.assertRaisesRegex(ValueError, '文档不能超过'):
            validate_translation_input(original)
        with self.assertRaisesRegex(ValueError, '文档不能超过'):
            annotate_plist(original, translate)
        self.assertFalse(is_plist_document(original))
        translate.assert_not_called()

    def test_empty_and_nonstring_input_is_rejected(self):
        for original in ('', ' \r\n\t', None, 12):
            with self.subTest(original=original):
                with self.assertRaises(ValueError):
                    validate_translation_input(original)
                self.assertFalse(is_plist_document(original))

    def test_custom_or_internal_dtd_and_entities_are_rejected_before_callback(self):
        inputs = (
            '<!DOCTYPE plist SYSTEM "https://invalid.example/data.dtd"><plist><dict/></plist>',
            '<!DOCTYPE plist PUBLIC "custom" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist><dict/></plist>',
            '<!DOCTYPE plist [<!ENTITY label "expanded">]><plist><dict><key>&label;</key><string>x</string></dict></plist>',
            '<!DOCTYPE plist [<!ENTITY local SYSTEM "file:///C:/secret.txt">]><plist><string>&local;</string></plist>',
            '<!DOCTYPE plist [<!ENTITY % remote SYSTEM "https://invalid.example/entity">%remote;]><plist><dict/></plist>',
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd" []><plist><dict/></plist>',
        )
        for original in inputs:
            with self.subTest(original=original):
                translate = Mock()
                self.assertFalse(is_plist_document(original))
                with self.assertRaisesRegex(ValueError, 'DTD|实体'):
                    annotate_plist(original, translate)
                translate.assert_not_called()

    def test_wrong_root_and_key_lookalikes_are_rejected(self):
        inputs = ('<root><plist><dict/></plist></root>',
                  '<plist xmlns="urn:example"><dict/></plist>',
                  '<p:plist xmlns:p="urn:example"><p:dict/></p:plist>',
                  '<plist><dict><keyed>x</keyed><string>y</string></dict></plist>',
                  '<plist><dict><string>x</string><key>y</key></dict></plist>',
                  '<plist><array><key>x</key></array></plist>',
                  '<plist><key>x</key></plist>')
        for original in inputs:
            with self.subTest(original=original):
                self.assertFalse(is_plist_document(original))
                with self.assertRaises(ValueError):
                    annotate_plist(original, Mock())

    def test_invalid_structure_and_scalar_values_are_rejected_before_translation(self):
        inputs = ('<plist/>', '<plist><string>x</string><integer>2</integer></plist>',
                  '<plist><dict><key>missing</key></dict></plist>',
                  '<plist><dict><key><string>nested</string></key><string>x</string></dict></plist>',
                  '<plist><dict><key>good</key><integer>1_2</integer></dict></plist>',
                  '<plist><real>not numeric</real></plist>',
                  '<plist><date>2026-02-30T01:02:03Z</date></plist>',
                  '<plist><date>2026-10-11</date></plist>',
                  '<plist><data>QUJ</data></plist>', '<plist><data>Q===</data></plist>',
                  '<plist><data><![CDATA[<key>fake</key>]]></data></plist>',
                  '<plist><true>yes</true></plist>',
                  '<plist><dict>not whitespace</dict></plist>',
                  '<plist version="2.0"><dict/></plist>',
                  '<plist><dict><key custom="yes">x</key><string>y</string></dict></plist>')
        for original in inputs:
            with self.subTest(original=original):
                translate = Mock()
                self.assertFalse(is_plist_document(original))
                with self.assertRaises(ValueError):
                    annotate_plist(original, translate)
                translate.assert_not_called()

    def test_malformed_xml_and_unresolved_entity_report_parse_location(self):
        for original in ('<plist><dict></plist>', '<plist><string>&unknown;</string></plist>'):
            with self.assertRaisesRegex(ValueError, '第 .* 行'):
                annotate_plist(original, Mock())

    def test_excessive_nesting_has_a_clear_error(self):
        original = '<plist>' + '<array>' * 130 + '</array>' * 130 + '</plist>'
        with self.assertRaisesRegex(ValueError, '嵌套层数'):
            annotate_plist(original, Mock())

    def test_empty_translation_is_reported_and_callback_failure_propagates(self):
        original = document('<dict><key>label</key><string>value</string></dict>')
        for output in ('', ' \n ', None):
            with self.subTest(output=output):
                with self.assertRaisesRegex(RuntimeError, '未返回有效结果'):
                    annotate_plist(original, lambda _: output)
        with self.assertRaisesRegex(RuntimeError, 'model failure'):
            annotate_plist(original, Mock(side_effect=RuntimeError('model failure')))


if __name__ == '__main__':
    unittest.main()
