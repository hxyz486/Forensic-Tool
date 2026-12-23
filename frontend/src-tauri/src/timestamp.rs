use chrono::{DateTime, FixedOffset, NaiveDate, NaiveDateTime, Offset, SecondsFormat, Utc};
use chrono_tz::Tz;
use serde_json::{json, Value};

const SECOND: i128 = 1_000_000_000;
const APPLE: i128 = 978_307_200 * SECOND;
const WINDOWS: i128 = -11_644_473_600 * SECOND;
const RANGE_ERROR: &str = "时间戳超出可转换的日期范围（公元 1 至 9999 年）";
const PARSE_ERROR: &str = "时间解析失败，请检查输入值和时间戳类型";

fn canonical(kind: &str) -> &str {
    match kind {
        "unix_s" | "seconds" => "unix",
        "milliseconds" => "unix_ms",
        "microseconds" => "unix_us",
        "nanoseconds" => "unix_ns",
        "filetime" => "windows_filetime",
        "chrome" | "chrome_webkit" => "webkit",
        "datetime" => "iso",
        "ios" | "cocoa" | "mac_absolute" | "nsdate" => "apple",
        "" => "auto",
        other => other,
    }
}

fn epoch_and_precision(kind: &str) -> Option<(i128, usize)> {
    Some(match kind {
        "unix" => (0, 9),
        "unix_ms" => (0, 6),
        "unix_us" => (0, 3),
        "unix_ns" => (0, 0),
        "apple" => (APPLE, 9),
        "apple_ms" => (APPLE, 6),
        "apple_us" => (APPLE, 3),
        "apple_ns" => (APPLE, 0),
        "windows_filetime" => (WINDOWS, 2),
        "webkit" => (WINDOWS, 3),
        _ => return None,
    })
}

fn detect(digits: usize, apple: bool) -> &'static str {
    match (apple, digits) {
        (true, 17..) => "apple_ns",
        (true, 14..) => "apple_us",
        (true, 11..) => "apple_ms",
        (true, _) => "apple",
        (false, 19..) => "unix_ns",
        (false, 18) => "windows_filetime",
        (false, 17) => "webkit",
        (false, 16) => "unix_us",
        (false, 12..) => "unix_ms",
        (false, _) => "unix",
    }
}

fn decimal_parts(input: &str) -> Option<(bool, &str, &str)> {
    let digits = input.trim_start_matches(['-', '+']);
    if input.len() - digits.len() > 1 {
        return None;
    }
    let (whole, fraction) = match digits.split_once('.') {
        Some((_, "")) => return None,
        Some(pair) => pair,
        None => (digits, ""),
    };
    if whole.is_empty()
        || !whole
            .bytes()
            .chain(fraction.bytes())
            .all(|b| b.is_ascii_digit())
    {
        return None;
    }
    Some((
        input.starts_with('-'),
        whole.trim_start_matches('0'),
        fraction,
    ))
}

fn scaled_integer(negative: bool, whole: &str, fraction: &str, precision: usize) -> Option<i128> {
    let taken = precision.min(fraction.len());
    let mut digits = format!("{}{}", whole, &fraction[..taken]);
    digits.extend(std::iter::repeat_n('0', precision - taken));
    let digits = digits.trim_start_matches('0');
    let magnitude = if digits.is_empty() {
        0
    } else {
        digits.parse::<i128>().ok()?
    };
    if negative {
        let remainder = fraction[taken..].bytes().any(|b| b != b'0');
        (-magnitude).checked_sub(i128::from(remainder))
    } else {
        Some(magnitude)
    }
}

fn parse_iso(input: &str) -> Option<i128> {
    let normalized = input.replace(['T', 't'], " ").replace('Z', "+00:00");
    let date = DateTime::parse_from_rfc3339(input)
        .or_else(|_| DateTime::parse_from_str(&normalized, "%Y-%m-%d %H:%M:%S%.f%#z"))
        .or_else(|_| DateTime::parse_from_str(&normalized, "%Y-%m-%d %H:%M%#z"))
        .map(|date| date.to_utc())
        .ok()
        .or_else(|| {
            ["%Y-%m-%d %H:%M:%S%.f", "%Y-%m-%d %H:%M", "%Y-%m-%d %H"]
                .iter()
                .find_map(|format| NaiveDateTime::parse_from_str(&normalized, format).ok())
                .map(|date| date.and_utc())
        })
        .or_else(|| {
            ["%Y-%m-%d", "%Y%m%d", "%G-W%V-%u"]
                .iter()
                .find_map(|format| NaiveDate::parse_from_str(input, format).ok())
                .and_then(|date| date.and_hms_opt(0, 0, 0))
                .map(|date| date.and_utc())
        })?;
    if date.timestamp_subsec_nanos() >= SECOND as u32 {
        return None;
    }
    Some(i128::from(date.timestamp()) * SECOND + i128::from(date.timestamp_subsec_nanos()))
}

fn date_at(nanos: i128) -> Result<DateTime<Utc>, String> {
    let seconds = i64::try_from(nanos.div_euclid(SECOND)).map_err(|_| RANGE_ERROR)?;
    let micros = nanos.rem_euclid(SECOND) as u32 / 1_000;
    let date = DateTime::from_timestamp(seconds, micros * 1_000).ok_or(RANGE_ERROR)?;
    if !civil_year(date.naive_utc()) {
        return Err(RANGE_ERROR.into());
    }
    Ok(date)
}

fn civil_year(date: NaiveDateTime) -> bool {
    (1..=9999).contains(&chrono::Datelike::year(&date))
}

fn format_date<T: chrono::TimeZone>(date: &DateTime<T>) -> String
where
    T::Offset: std::fmt::Display,
{
    let format = if date.timestamp_subsec_nanos() == 0 {
        SecondsFormat::Secs
    } else {
        SecondsFormat::Micros
    };
    date.to_rfc3339_opts(format, false)
}

fn parse_local_zone(raw: &str, date: DateTime<Utc>) -> Result<(FixedOffset, String), String> {
    let raw = if raw.is_empty() { "UTC+08:00" } else { raw }.trim();
    let normalized = raw.to_uppercase().replace(' ', "");
    if matches!(normalized.as_str(), "UTC" | "GMT" | "Z") {
        return Ok((Utc.fix(), "UTC+00:00".into()));
    }
    let numeric = normalized
        .trim_start_matches("UTC")
        .trim_start_matches("GMT");
    if let Some(rest) = numeric.strip_prefix(['+', '-']) {
        let parts = match rest.split_once(':') {
            Some((hours, minutes)) if minutes.len() == 2 => Some((hours, minutes)),
            None if rest.len() > 2 && rest.is_ascii() => Some(rest.split_at(rest.len() - 2)),
            None => Some((rest, "00")),
            _ => None,
        };
        if let Some((hours, minutes)) = parts {
            if (1..=2).contains(&hours.len())
                && hours.bytes().all(|b| b.is_ascii_digit())
                && minutes.bytes().all(|b| b.is_ascii_digit())
            {
                let hours = hours.parse::<i32>().map_err(|_| "无效的时区偏移")?;
                let minutes = minutes.parse::<i32>().map_err(|_| "无效的时区偏移")?;
                let total = (hours * 60 + minutes) * if numeric.starts_with('-') { -1 } else { 1 };
                if minutes >= 60 || !(-720..=840).contains(&total) {
                    return Err("UTC 时区偏移范围应在 UTC-12:00 到 UTC+14:00 之间".into());
                }
                let offset = FixedOffset::east_opt(total * 60).ok_or("无效的时区偏移")?;
                return Ok((offset, format!("UTC{offset}")));
            }
        }
    }
    let zone = raw
        .parse::<Tz>()
        .map_err(|_| format!("时区无效：{raw}，请使用 UTC+08:00 或 IANA 时区名"))?;
    Ok((date.with_timezone(&zone).offset().fix(), raw.to_owned()))
}

fn json_integer(number: i128) -> Value {
    const SAFE: i128 = 9_007_199_254_740_991;
    if (-SAFE..=SAFE).contains(&number) {
        json!(number as i64)
    } else {
        json!(number.to_string())
    }
}

pub fn convert_timestamp(
    value: String,
    input_type: String,
    timezone_name: String,
) -> Result<Value, String> {
    let raw = value.trim();
    if raw.is_empty() {
        return Err("请输入时间戳或时间字符串".into());
    }
    if raw.chars().count() > 256 {
        return Err("时间戳输入过长".into());
    }

    let requested = input_type.trim().to_ascii_lowercase();
    let requested = if requested.is_empty() {
        "auto"
    } else {
        &requested
    };
    let mut kind = canonical(requested);
    if !matches!(kind, "iso" | "auto" | "apple_auto") && epoch_and_precision(kind).is_none() {
        return Err(format!("不支持的时间戳类型：{input_type}"));
    }
    let parts = decimal_parts(raw);
    let (nanos, epoch) = if kind == "iso" || (kind == "auto" && parts.is_none()) {
        kind = "iso";
        (parse_iso(raw).ok_or(PARSE_ERROR)?, None)
    } else {
        let (negative, whole, fraction) = parts.ok_or("该时间戳类型需要十进制数字")?;
        if matches!(kind, "auto" | "apple_auto") {
            kind = detect(whole.len().max(1), kind == "apple_auto");
        }
        let (epoch, precision) = epoch_and_precision(kind).ok_or(PARSE_ERROR)?;
        let nanos = scaled_integer(negative, whole, fraction, precision)
            .and_then(|nanos| nanos.checked_add(epoch))
            .ok_or(RANGE_ERROR)?;
        (nanos, Some(format_date(&date_at(epoch)?)))
    };

    let utc = date_at(nanos)?;
    let (offset, zone) = parse_local_zone(&timezone_name, utc)?;
    let local = utc.with_timezone(&offset);
    if !civil_year(local.naive_local()) {
        return Err("转换到目标时区后日期超出范围，请调整输入值或时区".into());
    }
    let unix = |divisor| json_integer(nanos.div_euclid(divisor));
    let apple = |divisor| json_integer((nanos - APPLE).div_euclid(divisor));
    let windows = |divisor| json_integer((nanos - WINDOWS).div_euclid(divisor));
    let mut result = json!({
        "status": "completed", "input": value, "input_type": kind, "requested_type": requested,
        "epoch": epoch, "timezone": zone, "utc": format_date(&utc), "local": format_date(&local),
        "unix_seconds": unix(SECOND), "unix_milliseconds": unix(1_000_000),
        "unix_microseconds": unix(1_000), "unix_nanoseconds": unix(1),
        "apple_seconds": apple(SECOND), "apple_milliseconds": apple(1_000_000),
        "apple_microseconds": apple(1_000), "apple_nanoseconds": apple(1),
        "windows_filetime": windows(100), "chrome_webkit": windows(1_000),
        "precision_note": "日期显示到微秒。整数时间戳保留纳秒精度，较低单位向下取整。"
    });
    if matches!(requested, "auto" | "apple_auto") && kind != "iso" {
        result["detection_note"] = json!("自动识别依据数字位数推测单位，请结合时间戳来源核对。");
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preserves_filetime_and_floors_negative_values() {
        let convert = |value: &str, unit: &str| {
            convert_timestamp(value.into(), unit.into(), "Asia/Shanghai".into()).unwrap()
        };
        let filetime = convert("133848288000000007", "filetime");
        assert_eq!(filetime["windows_filetime"], "133848288000000007");
        assert_eq!(filetime["unix_nanoseconds"], "1740355200000000700");
        let negative = convert("-0.0000000001", "unix");
        assert_eq!(negative["unix_nanoseconds"], -1);
        assert_eq!(negative["unix_seconds"], -1);
        assert_eq!(negative["utc"], "1969-12-31T23:59:59.999999+00:00");
        assert_eq!(
            convert("2024-01-02 12:34:56.123456+08:00", "auto")["utc"],
            "2024-01-02T04:34:56.123456+00:00"
        );
    }
}
