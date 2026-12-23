import json
import unittest

from fastapi import HTTPException

from backend.app import main


UNIX_EPOCH = '1970-01-01T00:00:00+00:00'
APPLE_EPOCH = '2001-01-01T00:00:00+00:00'
WINDOWS_EPOCH = '1601-01-01T00:00:00+00:00'


class TimestampConversionTests(unittest.TestCase):
    def convert(self, value, input_type='auto', timezone_name='UTC+08:00'):
        request = main.TimestampConvertRequest(
            value=str(value), input_type=input_type, timezone_name=timezone_name
        )
        return main.toolbox_timestamp_convert(request)

    def assert_bad_request(self, value, input_type='auto', timezone_name='UTC+08:00'):
        with self.assertRaises(HTTPException) as raised:
            self.convert(value, input_type, timezone_name)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertTrue(raised.exception.detail)

    def test_ios_example_uses_2001_epoch(self):
        result = self.convert('766545003', 'apple')
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03+00:00')
        self.assertEqual(result['local'], '2025-04-17T09:10:03+08:00')
        self.assertEqual(result['timezone'], 'UTC+08:00')
        self.assertEqual(result['input_type'], 'apple')
        self.assertEqual(result['requested_type'], 'apple')
        self.assertEqual(result['epoch'], APPLE_EPOCH)
        self.assertEqual(result['unix_seconds'], 1744852203)
        self.assertEqual(result['apple_seconds'], 766545003)

    def test_generic_auto_preserves_unix_interpretation(self):
        result = self.convert('766545003')
        self.assertEqual(result['utc'], '1994-04-17T01:10:03+00:00')
        self.assertEqual(result['local'], '1994-04-17T09:10:03+08:00')
        self.assertEqual(result['input_type'], 'unix')
        self.assertEqual(result['requested_type'], 'auto')
        self.assertEqual(result['epoch'], UNIX_EPOCH)
        self.assertEqual(result['unix_seconds'], 766545003)

    def test_generic_auto_identifies_numeric_units(self):
        for value, detected, expected in (
            ('1704067200', 'unix', '2024-01-01T00:00:00+00:00'),
            ('766545003000', 'unix_ms', '1994-04-17T01:10:03+00:00'),
            ('1704067200000', 'unix_ms', '2024-01-01T00:00:00+00:00'),
            ('1704067200123456', 'unix_us', '2024-01-01T00:00:00.123456+00:00'),
            ('1704067200123456789', 'unix_ns', '2024-01-01T00:00:00.123456+00:00'),
            ('13348540800123456', 'webkit', '2024-01-01T00:00:00.123456+00:00'),
            ('133485408001234560', 'windows_filetime', '2024-01-01T00:00:00.123456+00:00'),
        ):
            with self.subTest(value=value):
                result = self.convert(value)
                self.assertEqual(result['input_type'], detected)
                self.assertEqual(result['requested_type'], 'auto')
                self.assertEqual(result['utc'], expected)

    def test_auto_uses_magnitude_instead_of_leading_zero_count(self):
        result = self.convert('+000766545003')
        self.assertEqual(result['input_type'], 'unix')
        self.assertEqual(result['unix_seconds'], 766545003)
        self.assertEqual(result['utc'], '1994-04-17T01:10:03+00:00')

    def test_iso_preserves_offset_and_microseconds(self):
        result = self.convert('2025-04-17T09:10:03.123456+08:00', 'iso')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03.123456+00:00')
        self.assertEqual(result['local'], '2025-04-17T09:10:03.123456+08:00')
        self.assertEqual(result['input_type'], 'iso')
        self.assertIsNone(result['epoch'])
        self.assertEqual(result['unix_microseconds'], 1744852203123456)
        self.assertEqual(result['unix_nanoseconds'], '1744852203123456000')

    def test_auto_identifies_iso_utc_string(self):
        result = self.convert('2025-04-17T01:10:03Z')
        self.assertEqual(result['input_type'], 'iso')
        self.assertEqual(result['requested_type'], 'auto')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03+00:00')
        self.assertEqual(result['local'], '2025-04-17T09:10:03+08:00')

    def test_naive_iso_keeps_existing_utc_assumption(self):
        result = self.convert('2025-04-17 01:10:03', 'iso')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03+00:00')
        self.assertEqual(result['local'], '2025-04-17T09:10:03+08:00')

    def test_apple_seconds_aliases(self):
        for alias in ('ios', 'cocoa', 'mac_absolute', 'nsdate'):
            with self.subTest(alias=alias):
                result = self.convert('766545003', alias)
                self.assertEqual(result['input_type'], 'apple')
                self.assertEqual(result['requested_type'], alias)
                self.assertEqual(result['epoch'], APPLE_EPOCH)
                self.assertEqual(result['local'], '2025-04-17T09:10:03+08:00')

    def test_apple_milliseconds_keep_fraction(self):
        result = self.convert('766545003123', 'apple_ms')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03.123000+00:00')
        self.assertEqual(result['input_type'], 'apple_ms')
        self.assertEqual(result['epoch'], APPLE_EPOCH)
        self.assertEqual(result['unix_milliseconds'], 1744852203123)
        self.assertEqual(result['apple_milliseconds'], 766545003123)
        self.assertEqual(result['apple_nanoseconds'], '766545003123000000')

    def test_apple_microseconds_keep_fraction(self):
        result = self.convert('766545003123456', 'apple_us')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03.123456+00:00')
        self.assertEqual(result['input_type'], 'apple_us')
        self.assertEqual(result['epoch'], APPLE_EPOCH)
        self.assertEqual(result['apple_microseconds'], 766545003123456)
        self.assertEqual(result['apple_nanoseconds'], '766545003123456000')

    def test_apple_nanoseconds_preserve_all_digits(self):
        result = self.convert('766545003123456789', 'apple_ns')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03.123456+00:00')
        self.assertEqual(result['local'], '2025-04-17T09:10:03.123456+08:00')
        self.assertEqual(result['apple_nanoseconds'], '766545003123456789')
        self.assertEqual(result['unix_nanoseconds'], '1744852203123456789')
        self.assertEqual(result['unix_microseconds'], 1744852203123456)
        self.assertEqual(result['epoch'], APPLE_EPOCH)
        self.assertTrue(result['precision_note'])

    def test_apple_auto_identifies_supported_units(self):
        for value, detected in (
            ('766545003', 'apple'),
            ('766545003000', 'apple_ms'),
            ('766545003000000', 'apple_us'),
            ('766545003000000000', 'apple_ns'),
        ):
            with self.subTest(value=value):
                result = self.convert(value, 'apple_auto')
                self.assertEqual(result['utc'], '2025-04-17T01:10:03+00:00')
                self.assertEqual(result['input_type'], detected)
                self.assertEqual(result['requested_type'], 'apple_auto')
                self.assertEqual(result['epoch'], APPLE_EPOCH)
                self.assertTrue(result['detection_note'])

    def test_epoch_zero_and_negative_apple_seconds(self):
        for value, expected in (
            ('0', '2001-01-01T00:00:00+00:00'),
            ('-1', '2000-12-31T23:59:59+00:00'),
        ):
            with self.subTest(value=value):
                result = self.convert(value, 'apple')
                self.assertEqual(result['utc'], expected)
                self.assertEqual(result['apple_seconds'], int(value))

    def test_negative_unix_fraction_uses_floor(self):
        result = self.convert('-0.5', 'unix')
        self.assertEqual(result['utc'], '1969-12-31T23:59:59.500000+00:00')
        self.assertEqual(result['unix_seconds'], -1)
        self.assertEqual(result['unix_milliseconds'], -500)
        self.assertEqual(result['unix_microseconds'], -500000)
        self.assertEqual(result['unix_nanoseconds'], -500000000)

    def test_negative_apple_nanosecond_crosses_epoch_exactly(self):
        result = self.convert('-1', 'apple_ns')
        self.assertEqual(result['utc'], '2000-12-31T23:59:59.999999+00:00')
        self.assertEqual(result['apple_seconds'], -1)
        self.assertEqual(result['apple_milliseconds'], -1)
        self.assertEqual(result['apple_nanoseconds'], -1)
        self.assertEqual(result['unix_nanoseconds'], '978307199999999999')

    def test_unix_microseconds_do_not_pass_through_float(self):
        result = self.convert('1704067200123456', 'unix_us')
        self.assertEqual(result['utc'], '2024-01-01T00:00:00.123456+00:00')
        self.assertEqual(result['unix_microseconds'], 1704067200123456)
        self.assertEqual(result['unix_nanoseconds'], '1704067200123456000')
        self.assertEqual(result['windows_filetime'], '133485408001234560')
        self.assertEqual(result['chrome_webkit'], '13348540800123456')

    def test_unix_nanoseconds_round_trip_exactly(self):
        result = self.convert('1704067200123456789', 'unix_ns')
        self.assertEqual(result['utc'], '2024-01-01T00:00:00.123456+00:00')
        self.assertEqual(result['unix_nanoseconds'], '1704067200123456789')
        self.assertEqual(result['unix_microseconds'], 1704067200123456)
        self.assertTrue(result['precision_note'])

    def test_filetime_retains_microseconds_and_100ns_ticks(self):
        for ticks, nanoseconds in (
            ('133485408001234560', '1704067200123456000'),
            ('133485408001234567', '1704067200123456700'),
        ):
            with self.subTest(ticks=ticks):
                result = self.convert(ticks, 'windows_filetime')
                self.assertEqual(result['utc'], '2024-01-01T00:00:00.123456+00:00')
                self.assertEqual(result['windows_filetime'], ticks)
                self.assertEqual(result['unix_nanoseconds'], nanoseconds)
                self.assertEqual(result['epoch'], WINDOWS_EPOCH)

    def test_webkit_uses_windows_epoch_and_exact_microseconds(self):
        result = self.convert('13348540800123456', 'webkit')
        self.assertEqual(result['utc'], '2024-01-01T00:00:00.123456+00:00')
        self.assertEqual(result['chrome_webkit'], '13348540800123456')
        self.assertEqual(result['epoch'], WINDOWS_EPOCH)

    def test_json_integer_safety_boundary(self):
        for value, expected in (
            ('9007199254740991', 9007199254740991),
            ('9007199254740992', '9007199254740992'),
        ):
            with self.subTest(value=value):
                result = self.convert(value, 'unix_us')
                self.assertEqual(result['unix_microseconds'], expected)
                self.assertIs(type(result['unix_microseconds']), type(expected))
                encoded = json.loads(json.dumps(result))
                self.assertEqual(encoded['unix_microseconds'], expected)

    def test_offset_changes_display_without_changing_timestamp(self):
        result = self.convert('766545003', 'apple', 'UTC-05:30')
        self.assertEqual(result['utc'], '2025-04-17T01:10:03+00:00')
        self.assertEqual(result['local'], '2025-04-16T19:40:03-05:30')
        self.assertEqual(result['unix_seconds'], 1744852203)

    def test_invalid_numbers_return_http_400(self):
        for value in ('', 'not a timestamp', 'NaN', 'Infinity', '1.2.3'):
            with self.subTest(value=value):
                self.assert_bad_request(value, 'apple')

    def test_out_of_range_returns_http_400(self):
        for input_type in ('auto', 'unix', 'unix_ms', 'unix_us', 'unix_ns',
                           'apple', 'apple_ms', 'apple_ns', 'windows_filetime', 'webkit'):
            for value in ('9999999999999999999999999999999999999999',
                          '-9999999999999999999999999999999999999999'):
                with self.subTest(input_type=input_type, value=value):
                    self.assert_bad_request(value, input_type)

    def test_invalid_timezone_returns_http_400(self):
        self.assert_bad_request('766545003', 'apple', 'UTC+25:00')

    def test_unknown_type_returns_http_400(self):
        self.assert_bad_request('766545003', 'unknown_format')

    def test_invalid_iso_date_returns_http_400(self):
        self.assert_bad_request('2025-02-30T00:00:00Z', 'iso')

    def test_timezone_conversion_overflow_returns_http_400(self):
        self.assert_bad_request('9999-12-31T23:59:59Z', 'iso', 'UTC+08:00')


if __name__ == '__main__':
    unittest.main()
