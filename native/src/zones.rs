//! 保留默认排期时区，命名时区在发生时刻解析，回拨与跳时都要复核。
use crate::{Result, check, codec::*, planner};
use chrono::{Duration, FixedOffset, TimeZone};
use serde_json::Value as V;

#[derive(Clone, Debug)]
pub(crate) enum Zone {
    Fixed(FixedOffset),
    #[cfg(windows)]
    Named(Vec<u16>),
}

impl Zone {
    pub fn parse(s: &str, named: bool) -> Result<Self> {
        if matches!(s, "Z" | "UTC") {
            return Ok(Zone::Fixed(FixedOffset::east_opt(0).unwrap()));
        }
        if s.starts_with(['+', '-']) {
            let a = s.as_bytes();
            check(
                a.len() == 6
                    && a[3] == b':'
                    && [1, 2, 4, 5].iter().all(|i| a[*i].is_ascii_digit())
                    && a[4] <= b'5',
                "timezone",
            )?;
            let n = s[1..3].parse::<i32>().unwrap() * 60 + s[4..].parse::<i32>().unwrap();
            check(n <= 840, "timezone")?;
            return Ok(Zone::Fixed(
                FixedOffset::east_opt(if a[0] == b'-' { -60 * n } else { 60 * n }).unwrap(),
            ));
        }
        check(
            named && !s.is_empty() && s.len() <= 256 && s.is_ascii() && !s.contains('\0'),
            "timezone",
        )?;
        #[cfg(windows)]
        {
            use windows_sys::Win32::Globalization::ucal_getCanonicalTimeZoneID;
            let id: Vec<u16> = s.encode_utf16().collect();
            let (mut out, mut system, mut status) = ([0u16; 256], 0i8, 0);
            // 缓冲区容量按 UTF-16 码元给出，忽略 ICU 对未知名称的自动回退。
            let n = unsafe {
                ucal_getCanonicalTimeZoneID(
                    id.as_ptr(),
                    id.len() as i32,
                    out.as_mut_ptr(),
                    out.len() as i32,
                    &mut system,
                    &mut status,
                )
            };
            check(n > 0 && system != 0 && status <= 0, "timezone")?;
            Ok(Zone::Named(id))
        }
        #[cfg(not(windows))]
        Err("timezone")
    }

    pub fn display(&self, at: Time) -> Result<Time> {
        match self {
            Self::Fixed(z) => Ok(at.with_timezone(z)),
            #[cfg(windows)]
            Self::Named(id) => {
                use windows_sys::Win32::Globalization::*;
                let mut status = 0;
                // 日历句柄只在当前调用中存活。完成查询后再检查状态，确保失败路径也释放句柄。
                let ms = unsafe {
                    let cal = ucal_open(
                        id.as_ptr(),
                        id.len() as i32,
                        c"en_US".as_ptr().cast(),
                        UCAL_GREGORIAN,
                        &mut status,
                    );
                    check(!cal.is_null(), "timezone")?;
                    ucal_setMillis(cal, at.timestamp_millis() as f64, &mut status);
                    let std = ucal_get(cal.cast(), UCAL_ZONE_OFFSET, &mut status);
                    let dst = ucal_get(cal.cast(), UCAL_DST_OFFSET, &mut status);
                    ucal_close(cal);
                    std.checked_add(dst).ok_or("timezone")?
                };
                check(status <= 0, "timezone")?;
                Ok(at.with_timezone(&FixedOffset::east_opt(ms / 1000).ok_or("timezone")?))
            }
        }
    }
    pub fn moment(&self, d: &V, clock: &V) -> Result<Option<Time>> {
        if let Self::Fixed(z) = self {
            return planner::moment(d, clock, *z);
        }
        let Some(base) = planner::moment(d, clock, FixedOffset::east_opt(0).unwrap())? else {
            return Ok(None);
        };
        let mut answer = None;
        for delta in [-1, 0, 1] {
            let z = *self.display(base + Duration::days(delta))?.offset();
            let candidate = z
                .from_local_datetime(&base.naive_local())
                .single()
                .ok_or("plan_time_zone")?;
            if self.display(candidate)?.naive_local() == base.naive_local() {
                check(answer.is_none_or(|a| a == candidate), "plan_time_zone")?;
                answer = Some(candidate)
            }
        }
        answer.map(Some).ok_or("plan_time_zone")
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bounds() {
        for s in [
            "+14:01",
            "-15:00",
            "+01:60",
            "local",
            "08:00",
            "+9:0",
            "--0:12",
            "不存在/时区",
            "XXX/YYY",
        ] {
            assert!(Zone::parse(s, true).is_err())
        }
        for s in ["+14:00", "-10:30", "UTC", "Z", "+05:45"] {
            assert!(Zone::parse(s, false).is_ok())
        }
    }
    #[cfg(windows)]
    #[test]
    fn transitions() {
        let ny = Zone::parse("America/New_York", true).unwrap();
        for (day, clock) in [("2026-03-08", "02:30"), ("2026-11-01", "01:30")] {
            assert_eq!(ny.moment(&day.into(), &clock.into()), Err("plan_time_zone"));
        }
        let t = ny
            .moment(&"2026-03-08".into(), &"03:30".into())
            .unwrap()
            .unwrap();
        assert_eq!(stamp(t), "2026-03-08T03:30:00-04:00");
        let local = Zone::parse("Asia/Shanghai", true).unwrap();
        assert_eq!(
            stamp(local.display(t).unwrap()),
            "2026-03-08T15:30:00+08:00"
        );
    }
}
