//! Program loudness and true-peak measurement (ITU-R BS.1770-4 / EBU R128).
//!
//! Owner: the shared native measurement boundary used by loudness analysis. It
//! never touches the Project, the Timeline or the media: the caller feeds the
//! exact PCM the shared Preview/Export mixer produced for one Audio Element
//! window, so the measurement always describes the signal the user actually
//! hears instead of a second decode path.
//!
//! Implementation notes, kept deliberate and small:
//!
//! * K-weighting is the two-stage BS.1770 pre-filter (a high shelf followed by
//!   the RLB high pass), derived from the published analogue prototype with the
//!   well-known closed-form design at the *actual* sample rate, so 44.1 kHz and
//!   48 kHz both measure correctly instead of assuming one rate.
//! * Integrated loudness uses 400 ms blocks with 75% overlap (100 ms sub-blocks)
//!   and the two-stage gate: an absolute -70 LUFS gate and a relative gate 10 LU
//!   below the level of the blocks that passed the absolute gate.
//! * True peak is measured with 4x oversampling per BS.1770-4 Annex 2 using a
//!   windowed-sinc polyphase interpolator; sample peak is reported separately so
//!   the two are never confused.
//! * Channel weights are 1.0 for the first two channels, which is the BS.1770
//!   value for L/R (the only Program output layout of this generation).

use crate::audio_effects::{BiquadCoefficients, BiquadState};

/// The K-weighting pre-filter of BS.1770-4 at one sample rate.
#[derive(Debug, Clone, Copy)]
pub struct KWeighting {
    shelf: BiquadCoefficients,
    high_pass: BiquadCoefficients,
}

impl KWeighting {
    pub fn at(sample_rate: f64) -> KWeighting {
        KWeighting {
            shelf: _shelf(sample_rate),
            high_pass: _high_pass(sample_rate),
        }
    }

    /// One K-weighted sample of one channel.
    #[inline]
    fn process(&self, shelf: &mut BiquadState, high_pass: &mut BiquadState, value: f64) -> f64 {
        high_pass.process(self.high_pass, shelf.process(self.shelf, value))
    }
}

/// The BS.1770 high-shelf stage of the K-weighting filter.
fn _shelf(sample_rate: f64) -> BiquadCoefficients {
    if !sample_rate.is_finite() || sample_rate <= 0.0 {
        return BiquadCoefficients::IDENTITY;
    }
    let f0 = 1681.974450955533;
    let gain_db = 3.999843853973347;
    let q = 0.7071752369554196;
    let k = (std::f64::consts::PI * f0 / sample_rate).tan();
    let vh = 10.0f64.powf(gain_db / 20.0);
    let vb = vh.powf(0.4996667741545416);
    let a0 = 1.0 + k / q + k * k;
    BiquadCoefficients {
        b0: (vh + vb * k / q + k * k) / a0,
        b1: 2.0 * (k * k - vh) / a0,
        b2: (vh - vb * k / q + k * k) / a0,
        a1: 2.0 * (k * k - 1.0) / a0,
        a2: (1.0 - k / q + k * k) / a0,
    }
}

/// The BS.1770 RLB high-pass stage of the K-weighting filter.
fn _high_pass(sample_rate: f64) -> BiquadCoefficients {
    if !sample_rate.is_finite() || sample_rate <= 0.0 {
        return BiquadCoefficients::IDENTITY;
    }
    let f0 = 38.13547087602444;
    let q = 0.5003270373238773;
    let k = (std::f64::consts::PI * f0 / sample_rate).tan();
    let a0 = 1.0 + k / q + k * k;
    BiquadCoefficients {
        b0: 1.0,
        b1: -2.0,
        b2: 1.0,
        a1: 2.0 * (k * k - 1.0) / a0,
        a2: (1.0 - k / q + k * k) / a0,
    }
}

/// 4x oversampling true-peak detector for one channel.
#[derive(Debug, Clone)]
struct TruePeakChannel {
    history: [f64; OVERSAMPLE_TAPS],
    position: usize,
    peak: f64,
}

/// Taps of one polyphase branch of the 4x interpolator.
///
/// An odd tap count keeps the zero-fraction branch an exact unit impulse while
/// still resolving inter-sample peaks to a few tenths of a dB even for tones
/// close to Nyquist.
const OVERSAMPLE_TAPS: usize = 25;
/// Interpolation factor of the true-peak detector.
const OVERSAMPLE_FACTOR: usize = 4;

impl TruePeakChannel {
    fn new() -> TruePeakChannel {
        TruePeakChannel {
            history: [0.0; OVERSAMPLE_TAPS],
            position: 0,
            peak: 0.0,
        }
    }

    fn push(&mut self, value: f64) {
        self.history[self.position] = value;
        self.position = (self.position + 1) % OVERSAMPLE_TAPS;
        self.peak = self.peak.max(value.abs());
        let branches = _interpolator();
        for branch in branches.iter().skip(1) {
            let mut total = 0.0;
            for tap in 0..OVERSAMPLE_TAPS {
                let index = (self.position + tap) % OVERSAMPLE_TAPS;
                total += branch[tap] * self.history[index];
            }
            self.peak = self.peak.max(total.abs());
        }
    }
}

/// The 4x windowed-sinc interpolation branches used by the true-peak detector.
///
/// Every branch evaluates the band-limited signal at one quarter-sample phase
/// inside the filter window; branch 0 lands on the original sample and is an
/// exact unit impulse because the tap count is odd. Each branch is normalized to
/// unit DC gain, so the detector cannot invent level.
fn _interpolator() -> [[f64; OVERSAMPLE_TAPS]; OVERSAMPLE_FACTOR] {
    let mut branches = [[0.0f64; OVERSAMPLE_TAPS]; OVERSAMPLE_FACTOR];
    let centre = (OVERSAMPLE_TAPS as f64 - 1.0) / 2.0;
    for (branch, coefficients) in branches.iter_mut().enumerate() {
        let fraction = branch as f64 / OVERSAMPLE_FACTOR as f64;
        let mut total = 0.0;
        for (tap, coefficient) in coefficients.iter_mut().enumerate() {
            // ``tap`` indexes the history oldest first, so the distance in the
            // past of this tap is ``OVERSAMPLE_TAPS - 1 - tap``.
            let distance =
                (OVERSAMPLE_TAPS - 1 - tap) as f64 - centre + fraction;
            let sinc = if distance.abs() < 1.0e-12 {
                1.0
            } else {
                let arg = std::f64::consts::PI * distance;
                arg.sin() / arg
            };
            let window_position = distance / (OVERSAMPLE_TAPS as f64 / 2.0);
            let window = if window_position.abs() >= 1.0 {
                0.0
            } else {
                let phase = std::f64::consts::PI * (window_position + 1.0);
                0.42 - 0.5 * phase.cos() + 0.08 * (2.0 * phase).cos()
            };
            *coefficient = sinc * window;
            total += *coefficient;
        }
        if total.abs() > 0.0 {
            for coefficient in coefficients.iter_mut() {
                *coefficient /= total;
            }
        }
    }
    branches
}

/// One incremental BS.1770 loudness and peak meter.
#[derive(Debug, Clone)]
pub struct LoudnessMeter {
    sample_rate: f64,
    channels: usize,
    sub_block_length: usize,
    weighting: KWeighting,
    filters: Vec<(BiquadState, BiquadState)>,
    sub_block_sums: Vec<f64>,
    sub_block_frames: usize,
    ring: Vec<Vec<f64>>,
    ring_position: usize,
    ring_filled: usize,
    blocks: Vec<(f64, f64)>,
    sample_peak: f64,
    true_peak: Vec<TruePeakChannel>,
    total_frames: i64,
}

impl LoudnessMeter {
    pub fn new(sample_rate: i64, channel_count: i64) -> Result<LoudnessMeter, String> {
        if sample_rate <= 0 || !(1..=2).contains(&channel_count) {
            return Err(
                "loudness measurement requires a positive rate and one or two channels"
                    .to_string(),
            );
        }
        let sample_rate = sample_rate as f64;
        let channels = channel_count as usize;
        let sub_block_length = (sample_rate / 10.0).round().max(1.0) as usize;
        Ok(LoudnessMeter {
            sample_rate,
            channels,
            sub_block_length,
            weighting: KWeighting::at(sample_rate),
            filters: vec![(BiquadState::default(), BiquadState::default()); channels],
            sub_block_sums: vec![0.0; channels],
            sub_block_frames: 0,
            ring: vec![vec![0.0; 4]; channels],
            ring_position: 0,
            ring_filled: 0,
            blocks: Vec::new(),
            sample_peak: 0.0,
            true_peak: vec![TruePeakChannel::new(); channels],
            total_frames: 0,
        })
    }

    pub fn channels(&self) -> usize {
        self.channels
    }

    pub fn total_frames(&self) -> i64 {
        self.total_frames
    }

    /// Feed interleaved normalized `f32` PCM on the meter's own grid.
    pub fn feed(&mut self, samples: &[f32]) -> Result<(), String> {
        if samples.len() % self.channels != 0 {
            return Err("loudness PCM does not contain whole frames".to_string());
        }
        for frame in samples.chunks_exact(self.channels) {
            for (channel, value) in frame.iter().enumerate() {
                let value = *value as f64;
                if !value.is_finite() {
                    return Err("loudness PCM contains a non-finite sample".to_string());
                }
                self.sample_peak = self.sample_peak.max(value.abs());
                self.true_peak[channel].push(value);
                let (shelf, high_pass) = &mut self.filters[channel];
                let weighted =
                    self.weighting.process(shelf, high_pass, value);
                self.sub_block_sums[channel] += weighted * weighted;
            }
            self.sub_block_frames += 1;
            self.total_frames += 1;
            if self.sub_block_frames >= self.sub_block_length {
                self._close_sub_block();
            }
        }
        Ok(())
    }

    fn _close_sub_block(&mut self) {
        let frames = self.sub_block_frames.max(1) as f64;
        for channel in 0..self.channels {
            self.ring[channel][self.ring_position] =
                self.sub_block_sums[channel] / frames;
            self.sub_block_sums[channel] = 0.0;
        }
        self.ring_position = (self.ring_position + 1) % 4;
        self.ring_filled = (self.ring_filled + 1).min(4);
        self.sub_block_frames = 0;
        if self.ring_filled == 4 {
            self._close_block();
        }
    }

    fn _close_block(&mut self) {
        let mut mean_square = 0.0;
        for channel in 0..self.channels {
            let total: f64 = self.ring[channel].iter().sum();
            mean_square += total / 4.0;
        }
        if mean_square <= 0.0 {
            self.blocks.push((-f64::INFINITY, 0.0));
            return;
        }
        let loudness = -0.691 + 10.0 * mean_square.log10();
        self.blocks.push((loudness, mean_square));
    }

    /// Finish the measurement and return the gated values.
    ///
    /// A window shorter than one 400 ms gating block, or one whose blocks all
    /// fall below the absolute gate, yields ``None`` for the integrated
    /// loudness: silence is not reported as a very quiet number, and a
    /// normalization request on such a window is refused instead of guessing.
    pub fn finish(&self) -> LoudnessResult {
        let absolute_gate = -70.0;
        let above_absolute: Vec<(f64, f64)> = self
            .blocks
            .iter()
            .copied()
            .filter(|(loudness, _)| *loudness > absolute_gate)
            .collect();
        let integrated = if above_absolute.is_empty() {
            None
        } else {
            let mean: f64 = above_absolute.iter().map(|(_, z)| *z).sum::<f64>()
                / above_absolute.len() as f64;
            let relative_gate = -0.691 + 10.0 * mean.log10() - 10.0;
            let gated: Vec<f64> = above_absolute
                .iter()
                .filter(|(loudness, _)| *loudness > relative_gate)
                .map(|(_, z)| *z)
                .collect();
            if gated.is_empty() {
                None
            } else {
                let mean = gated.iter().sum::<f64>() / gated.len() as f64;
                Some(-0.691 + 10.0 * mean.log10())
            }
        };
        let gated_blocks = if let Some(_) = integrated {
            let mean: f64 = above_absolute.iter().map(|(_, z)| *z).sum::<f64>()
                / above_absolute.len().max(1) as f64;
            let relative_gate = -0.691 + 10.0 * mean.log10() - 10.0;
            above_absolute
                .iter()
                .filter(|(loudness, _)| *loudness > relative_gate)
                .count() as i64
        } else {
            0
        };
        let true_peak = self
            .true_peak
            .iter()
            .fold(0.0f64, |current, channel| current.max(channel.peak));
        LoudnessResult {
            integrated_lufs: integrated,
            sample_peak_db: _db(self.sample_peak),
            true_peak_db: _db(true_peak),
            block_count: self.blocks.len() as i64,
            gated_block_count: gated_blocks,
            sample_rate: self.sample_rate,
        }
    }
}

/// The measured facts of one loudness window.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LoudnessResult {
    pub integrated_lufs: Option<f64>,
    pub sample_peak_db: f64,
    pub true_peak_db: f64,
    pub block_count: i64,
    pub gated_block_count: i64,
    pub sample_rate: f64,
}

impl LoudnessResult {
    pub fn into_tuple(
        self,
    ) -> (Option<f64>, f64, f64, i64, i64) {
        (
            self.integrated_lufs,
            self.sample_peak_db,
            self.true_peak_db,
            self.block_count,
            self.gated_block_count,
        )
    }
}

fn _db(amplitude: f64) -> f64 {
    if amplitude <= 0.0 {
        -f64::INFINITY
    } else {
        20.0 * amplitude.log10()
    }
}

/// Measure one complete window of interleaved normalized `f32` PCM.
pub fn measure(
    samples: &[f32],
    sample_rate: i64,
    channel_count: i64,
) -> Result<LoudnessResult, String> {
    let mut meter = LoudnessMeter::new(sample_rate, channel_count)?;
    meter.feed(samples)?;
    Ok(meter.finish())
}

#[cfg(test)]
mod tests {
    use super::*;

    const RATE: i64 = 48_000;

    fn sine(frequency: f64, amplitude: f64, frames: usize, channels: usize) -> Vec<f32> {
        let mut samples = Vec::with_capacity(frames * channels);
        for index in 0..frames {
            let time = index as f64 / RATE as f64;
            let value =
                (amplitude * (2.0 * std::f64::consts::PI * frequency * time).sin()) as f32;
            for _ in 0..channels {
                samples.push(value);
            }
        }
        samples
    }

    /// A steady 1 kHz sine at a known level has an integrated loudness the
    /// K-weighting response predicts: BS.1770 reports -3.01 LUFS for a full-scale
    /// mono sine of that shape, so the meter must land within a small tolerance.
    #[test]
    fn steady_sine_matches_the_bs1770_reference_level() {
        let samples = sine(1_000.0, 1.0, RATE as usize * 5, 1);
        let result = measure(&samples, RATE, 1).unwrap();
        let loudness = result.integrated_lufs.unwrap();
        assert!(
            (loudness + 3.01).abs() < 0.15,
            "expected about -3.01 LUFS for a full-scale 1 kHz sine, got {loudness}"
        );
        assert!((result.sample_peak_db - 0.0).abs() < 0.05);
    }

    #[test]
    fn louder_signal_measures_louder_and_gain_is_linear_in_db() {
        let loud = measure(&sine(1_000.0, 0.5, RATE as usize * 4, 1), RATE, 1).unwrap();
        let quiet = measure(&sine(1_000.0, 0.05, RATE as usize * 4, 1), RATE, 1).unwrap();
        let difference =
            loud.integrated_lufs.unwrap() - quiet.integrated_lufs.unwrap();
        assert!(
            (difference - 20.0).abs() < 0.2,
            "a 10x amplitude change must be 20 LU, measured {difference}"
        );
    }

    /// A sine at a quarter of the sample rate sampled at 45 degrees has an
    /// inter-sample peak 3.01 dB above every individual sample.
    #[test]
    fn true_peak_detects_the_inter_sample_peak() {
        let frames = RATE as usize * 2;
        let mut samples = Vec::with_capacity(frames);
        for index in 0..frames {
            let time = index as f64 / RATE as f64;
            let value = 0.5f64
                * (2.0 * std::f64::consts::PI * 12_000.0 * time
                    + std::f64::consts::FRAC_PI_4)
                    .sin();
            samples.push(value as f32);
        }
        let result = measure(&samples, RATE, 1).unwrap();
        // Every sample lands on a 45 degree phase, i.e. at 0.3536 (-9.03 dBFS),
        // while the reconstructed peak is the 0.5 envelope (-6.02 dBFS).
        assert!(
            (result.sample_peak_db - (-9.03)).abs() < 0.2,
            "sample peak should be -9.03 dB, got {}",
            result.sample_peak_db
        );
        assert!(
            (result.true_peak_db - (-6.02)).abs() < 0.4,
            "true peak should be near -6.02 dB, got {}",
            result.true_peak_db
        );
        let difference = result.true_peak_db - result.sample_peak_db;
        assert!(
            (difference - 3.01).abs() < 0.5,
            "true peak must be above the sample peak by about 3 dB, got {difference}"
        );
    }

    #[test]
    fn silence_has_no_integrated_loudness() {
        let result = measure(&vec![0.0f32; RATE as usize * 3], RATE, 1).unwrap();
        assert_eq!(result.integrated_lufs, None);
        assert!(result.sample_peak_db.is_infinite());
        assert_eq!(result.gated_block_count, 0);
    }

    #[test]
    fn a_window_shorter_than_one_block_has_no_integrated_loudness() {
        let result = measure(&sine(1_000.0, 0.5, 9_600, 1), RATE, 1).unwrap();
        assert_eq!(result.integrated_lufs, None);
        assert_eq!(result.block_count, 0);
    }

    #[test]
    fn stereo_dual_mono_is_louder_than_a_single_channel() {
        let mono = sine(1_000.0, 0.5, RATE as usize * 4, 1);
        let stereo = sine(1_000.0, 0.5, RATE as usize * 4, 2);
        let mono = measure(&mono, RATE, 1).unwrap();
        let stereo = measure(&stereo, RATE, 2).unwrap();
        let difference = stereo.integrated_lufs.unwrap() - mono.integrated_lufs.unwrap();
        assert!(
            (difference - 3.01).abs() < 0.15,
            "two identical channels must add about 3 LU, measured {difference}"
        );
    }

    #[test]
    fn the_relative_gate_rejects_a_quiet_tail() {
        // 3 s of programme at -10 dBFS followed by 7 s of near-silence at
        // -60 dBFS: the relative gate must keep the integrated loudness at the
        // programme level instead of averaging the tail in.
        let mut samples = sine(1_000.0, 0.316, RATE as usize * 3, 1);
        samples.extend(sine(1_000.0, 0.001, RATE as usize * 7, 1));
        let measured = measure(&samples, RATE, 1).unwrap().integrated_lufs.unwrap();
        let programme = measure(&sine(1_000.0, 0.316, RATE as usize * 3, 1), RATE, 1)
            .unwrap()
            .integrated_lufs
            .unwrap();
        assert!(
            (measured - programme).abs() < 1.0,
            "the gated loudness must follow the programme level, got {measured} vs {programme}"
        );
    }

    #[test]
    fn forty_one_one_kilohertz_is_measured_on_its_own_grid() {
        let mut meter = LoudnessMeter::new(44_100, 1).unwrap();
        for _ in 0..4 {
            let mut block = Vec::with_capacity(44_100);
            for index in 0..44_100 {
                let time = index as f64 / 44_100.0;
                block.push(
                    (0.5 * (2.0 * std::f64::consts::PI * 1_000.0 * time).sin()) as f32,
                );
            }
            meter.feed(&block).unwrap();
        }
        let result = meter.finish();
        let loudness = result.integrated_lufs.unwrap();
        assert!(
            (loudness + 9.03).abs() < 0.2,
            "a half-scale 1 kHz sine should measure about -9 LUFS, got {loudness}"
        );
    }

    #[test]
    fn incremental_feeding_equals_one_pass() {
        let samples = sine(700.0, 0.4, RATE as usize * 3, 2);
        let whole = measure(&samples, RATE, 2).unwrap();
        let mut meter = LoudnessMeter::new(RATE, 2).unwrap();
        for chunk in samples.chunks(4_800 * 2) {
            meter.feed(chunk).unwrap();
        }
        let split = meter.finish();
        assert_eq!(whole, split);
    }
}
