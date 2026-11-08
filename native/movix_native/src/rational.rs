//! Exact rational arithmetic for source-local presentation times.
//!
//! Program time is never a float.  Presentation time is
//! `(pts - start_time) * stream_time_base`, so it stays an exact fraction of
//! a second for any stream time base.  All comparisons use cross
//! multiplication over `i128`, never floating point.

use std::cmp::Ordering;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Rational {
    pub num: i64,
    pub den: i64,
}

fn gcd(a: i128, b: i128) -> i128 {
    let (mut a, mut b) = (a.abs(), b.abs());
    while b != 0 {
        let t = b;
        b = a % b;
        a = t;
    }
    if a == 0 {
        1
    } else {
        a
    }
}

impl Rational {
    pub fn new(num: i64, den: i64) -> Self {
        assert!(den != 0, "rational denominator must be non-zero");
        let sign = if den < 0 { -1 } else { 1 };
        let g = gcd(num as i128, den as i128);
        Rational {
            num: ((num as i128 * sign) / g) as i64,
            den: ((den as i128 * sign).abs() / g) as i64,
        }
    }

    pub fn from_i128(num: i128, den: i128) -> Self {
        assert!(den != 0, "rational denominator must be non-zero");
        let sign = if den < 0 { -1 } else { 1 };
        let g = gcd(num, den);
        Rational {
            num: ((num * sign) / g) as i64,
            den: ((den * sign).abs() / g) as i64,
        }
    }

    /// Fallible exact construction.
    ///
    /// Returns `None` when the denominator is zero or the reduced numerator or
    /// denominator is not representable as `i64`.  Geometry callers use this so
    /// an unrepresentable canvas/source extent becomes a typed failure instead
    /// of a truncated or wrapped value.
    pub fn checked_from_i128(num: i128, den: i128) -> Option<Rational> {
        if den == 0 {
            return None;
        }
        let sign = if den < 0 { -1 } else { 1 };
        let g = gcd(num, den);
        let reduced_num = (num * sign) / g;
        let reduced_den = (den * sign).abs() / g;
        Some(Rational {
            num: i64::try_from(reduced_num).ok()?,
            den: i64::try_from(reduced_den).ok()?,
        })
    }

    pub fn from_i32s(num: i32, den: i32) -> Self {
        Rational::new(num as i64, den as i64)
    }

    pub fn from_u32(value: u32) -> Self {
        Rational::new(value as i64, 1)
    }

    pub fn from_i64(value: i64) -> Self {
        Rational::new(value, 1)
    }

    pub fn checked_mul(&self, other: &Rational) -> Option<Rational> {
        Rational::checked_from_i128(
            self.num as i128 * other.num as i128,
            self.den as i128 * other.den as i128,
        )
    }

    pub fn checked_div(&self, other: &Rational) -> Option<Rational> {
        if other.num == 0 {
            return None;
        }
        Rational::checked_from_i128(
            self.num as i128 * other.den as i128,
            self.den as i128 * other.num as i128,
        )
    }

    /// Round to the nearest integer, with an exact half rounded up.
    ///
    /// This is only used at the renderer sampling boundary: every geometry
    /// decision before this point stays an exact rational.  Returns `None`
    /// when the rounded value is not representable as `i64`.
    pub fn checked_round_to_i64(&self) -> Option<i64> {
        if self.den == 0 {
            return None;
        }
        let num = self.num as i128;
        let den = self.den as i128;
        let quotient = num.div_euclid(den);
        let remainder = num.rem_euclid(den);
        let rounded = if remainder * 2 >= den {
            quotient + 1
        } else {
            quotient
        };
        i64::try_from(rounded).ok()
    }

    pub fn is_positive(&self) -> bool {
        (self.num > 0 && self.den > 0) || (self.num < 0 && self.den < 0)
    }

    pub fn cmp_to(&self, other: &Rational) -> Ordering {
        (self.num as i128 * other.den as i128).cmp(&(other.num as i128 * self.den as i128))
    }

    pub fn sub(&self, other: &Rational) -> Rational {
        Rational::from_i128(
            self.num as i128 * other.den as i128 - other.num as i128 * self.den as i128,
            self.den as i128 * other.den as i128,
        )
    }

    /// Floor of `self / other`, exact for non-zero `other`.
    pub fn div_floor(&self, other: &Rational) -> i64 {
        let num = self.num as i128 * other.den as i128;
        let den = self.den as i128 * other.num as i128;
        assert!(den != 0, "division by zero rational");
        let mut q = num / den;
        if (num % den != 0) && ((num < 0) != (den < 0)) {
            q -= 1;
        }
        q as i64
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reduces_signs_and_common_factors() {
        assert_eq!(Rational::new(2, 4), Rational { num: 1, den: 2 });
        assert_eq!(Rational::new(-2, 4), Rational { num: -1, den: 2 });
        assert_eq!(Rational::new(2, -4), Rational { num: -1, den: 2 });
    }

    #[test]
    fn compares_exactly_without_float() {
        let a = Rational::new(1, 3);
        let b = Rational::new(1, 2);
        assert_eq!(a.cmp_to(&b), Ordering::Less);
        assert_eq!(b.cmp_to(&a), Ordering::Greater);
        assert_eq!(a.cmp_to(&a), Ordering::Equal);
    }

    #[test]
    fn subtracts_exactly() {
        assert_eq!(
            Rational::new(1, 2).sub(&Rational::new(1, 3)),
            Rational::new(1, 6)
        );
    }

    #[test]
    fn floors_positive_and_negative_ratios() {
        assert_eq!(Rational::new(1, 2).div_floor(&Rational::new(1, 10)), 5);
        assert_eq!(Rational::new(-1, 2).div_floor(&Rational::new(1, 10)), -5);
        assert_eq!(Rational::new(-3, 10).div_floor(&Rational::new(1, 10)), -3);
    }

    #[test]
    fn checked_multiplication_keeps_representable_values_and_rejects_overflow() {
        assert_eq!(
            Rational::new(2, 3).checked_mul(&Rational::new(3, 4)),
            Some(Rational::new(1, 2))
        );
        let huge = Rational::new(i64::MAX, 1);
        assert_eq!(huge.checked_mul(&Rational::new(2, 1)), None);
        // The product reduces to a representable value even though the raw
        // intermediate numerator is out of range.
        assert_eq!(
            Rational::new(i64::MAX, 2).checked_mul(&Rational::new(2, 1)),
            Some(Rational::new(i64::MAX, 1))
        );
    }

    #[test]
    fn checked_division_rejects_zero_and_overflow() {
        assert_eq!(
            Rational::new(1, 2).checked_div(&Rational::new(1, 4)),
            Some(Rational::new(2, 1))
        );
        assert_eq!(Rational::new(1, 2).checked_div(&Rational::new(0, 1)), None);
        assert_eq!(
            Rational::new(i64::MAX, 1).checked_div(&Rational::new(1, i64::MAX)),
            None
        );
    }

    #[test]
    fn checked_rounding_and_construction_reject_unrepresentable_values() {
        assert_eq!(Rational::new(5, 2).checked_round_to_i64(), Some(3));
        assert_eq!(Rational::new(-5, 2).checked_round_to_i64(), Some(-2));
        assert_eq!(
            Rational::new(i64::MAX, 2).checked_round_to_i64(),
            Some(i64::MAX / 2 + 1)
        );
        assert_eq!(
            Rational::checked_from_i128(i64::MAX as i128 + 1, 1),
            None
        );
        assert_eq!(
            Rational::checked_from_i128(1, i64::MIN as i128),
            None
        );
    }
}
