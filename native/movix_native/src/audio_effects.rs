//! Fixed-order audio insert chain and the Program peak limiter.
//!
//! Owner: the single shared Preview/Export DSP boundary. The persistent,
//! user-visible values live in Core (`AudioEqualizer`, `AudioCompressor`,
//! `AudioLimiter`); this module only *executes* an already-decided chain. There
//! is no plugin host, no arbitrary effect list and no reorderable stack here.
//!
//! Processing order of one Audio Element contribution is fixed:
//!
//! 1. `equalizer` - three RBJ biquads (low shelf, peaking, high shelf),
//! 2. `compressor` - feed-forward, stereo-linked, exponential attack/release,
//! 3. the Program-composed gain (`element + track` dB) and the Clip fade
//!    envelope, which stay in `audio::mix_controlled_pcm`,
//!
//! and the Program itself ends with
//!
//! 4. `limiter` - zero-latency, stereo-linked sample-peak ceiling on the
//!    already summed signal, applied before the single final conversion to the
//!    output sample format.
//!
//! **Chunk continuity.** Every stateful stage keeps its state in
//! [`EffectStateStore`], keyed by contribution identity (and one key for the
//! Program limiter). State is carried across consecutive output windows only:
//! the store records the last processed output frame per key and starts from the
//! documented zero state whenever the next window does not begin exactly there.
//! A seek, scrub, tab switch, loop or any other jump therefore resets the chain
//! deterministically, and processing one window in two adjacent chunks produces
//! the same samples as processing it at once.
//!
//! **Latency.** No stage adds delay: the limiter has no lookahead in the first
//! generation, so Preview and Export stay sample-aligned with the Program
//! timeline and no compensation schedule exists. A future lookahead mode must
//! declare its latency to Program instead of shifting audio silently.

use std::collections::HashMap;

/// One RBJ biquad transfer function with `a0` already normalized to `1`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct BiquadCoefficients {
    pub b0: f64,
    pub b1: f64,
    pub b2: f64,
    pub a1: f64,
    pub a2: f64,
}

impl BiquadCoefficients {
    /// The documented identity: passes the signal through unchanged.
    pub const IDENTITY: BiquadCoefficients = BiquadCoefficients {
        b0: 1.0,
        b1: 0.0,
        b2: 0.0,
        a1: 0.0,
        a2: 0.0,
    };

    pub fn is_identity(self) -> bool {
        self == Self::IDENTITY
    }
}

/// Transposed direct form II state of one biquad on one channel.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct BiquadState {
    z1: f64,
    z2: f64,
}

impl BiquadState {
    #[inline]
    pub fn process(&mut self, coefficients: BiquadCoefficients, input: f64) -> f64 {
        let output = coefficients.b0 * input + self.z1;
        self.z1 = coefficients.b1 * input - coefficients.a1 * output + self.z2;
        self.z2 = coefficients.b2 * input - coefficients.a2 * output;
        output
    }

    pub fn reset(&mut self) {
        self.z1 = 0.0;
        self.z2 = 0.0;
    }
}

/// The closed set of Equalizer band shapes, in their fixed processing order.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EqBandKind {
    LowShelf,
    Peaking,
    HighShelf,
}

/// One persisted Equalizer band: frequency in Hz, gain in dB, quality factor.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct EqBandSpec {
    pub frequency_hz: f64,
    pub gain_db: f64,
    pub q: f64,
}

/// The three bands of the fixed equalizer, in processing order.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct EqualizerSpec {
    pub low_shelf: EqBandSpec,
    pub peaking: EqBandSpec,
    pub high_shelf: EqBandSpec,
}

impl EqualizerSpec {
    /// The RBJ cookbook coefficients of one band at `sample_rate`.
    ///
    /// Frequencies are already validated by Core to stay below the Nyquist
    /// limit of every supported output rate, so the closed-form design is
    /// always well defined. A non-positive or non-finite parameter collapses to
    /// the identity instead of producing a NaN filter.
    pub fn coefficients(
        band: EqBandSpec,
        kind: EqBandKind,
        sample_rate: f64,
    ) -> BiquadCoefficients {
        if !sample_rate.is_finite()
            || sample_rate <= 0.0
            || !band.frequency_hz.is_finite()
            || !band.q.is_finite()
            || !band.gain_db.is_finite()
            || band.frequency_hz <= 0.0
            || band.frequency_hz >= sample_rate / 2.0
            || band.q <= 0.0
        {
            return BiquadCoefficients::IDENTITY;
        }
        if band.gain_db == 0.0 {
            return BiquadCoefficients::IDENTITY;
        }
        let a = 10.0f64.powf(band.gain_db / 40.0);
        let omega = 2.0 * std::f64::consts::PI * band.frequency_hz / sample_rate;
        let cos = omega.cos();
        let sin = omega.sin();
        let alpha = sin / (2.0 * band.q);
        let (b0, b1, b2, a0, a1, a2) = match kind {
            EqBandKind::Peaking => (
                1.0 + alpha * a,
                -2.0 * cos,
                1.0 - alpha * a,
                1.0 + alpha / a,
                -2.0 * cos,
                1.0 - alpha / a,
            ),
            EqBandKind::LowShelf => {
                let two_sqrt_a_alpha = 2.0 * a.sqrt() * alpha;
                (
                    a * ((a + 1.0) - (a - 1.0) * cos + two_sqrt_a_alpha),
                    2.0 * a * ((a - 1.0) - (a + 1.0) * cos),
                    a * ((a + 1.0) - (a - 1.0) * cos - two_sqrt_a_alpha),
                    (a + 1.0) + (a - 1.0) * cos + two_sqrt_a_alpha,
                    -2.0 * ((a - 1.0) + (a + 1.0) * cos),
                    (a + 1.0) + (a - 1.0) * cos - two_sqrt_a_alpha,
                )
            }
            EqBandKind::HighShelf => {
                let two_sqrt_a_alpha = 2.0 * a.sqrt() * alpha;
                (
                    a * ((a + 1.0) + (a - 1.0) * cos + two_sqrt_a_alpha),
                    -2.0 * a * ((a - 1.0) + (a + 1.0) * cos),
                    a * ((a + 1.0) + (a - 1.0) * cos - two_sqrt_a_alpha),
                    (a + 1.0) - (a - 1.0) * cos + two_sqrt_a_alpha,
                    2.0 * ((a - 1.0) - (a + 1.0) * cos),
                    (a + 1.0) - (a - 1.0) * cos - two_sqrt_a_alpha,
                )
            }
        };
        if !a0.is_finite() || a0 == 0.0 {
            return BiquadCoefficients::IDENTITY;
        }
        BiquadCoefficients {
            b0: b0 / a0,
            b1: b1 / a0,
            b2: b2 / a0,
            a1: a1 / a0,
            a2: a2 / a0,
        }
    }

    /// All three bands in processing order, with their coefficients resolved.
    pub fn coefficients_at(
        &self,
        sample_rate: f64,
    ) -> [BiquadCoefficients; 3] {
        [
            Self::coefficients(self.low_shelf, EqBandKind::LowShelf, sample_rate),
            Self::coefficients(self.peaking, EqBandKind::Peaking, sample_rate),
            Self::coefficients(self.high_shelf, EqBandKind::HighShelf, sample_rate),
        ]
    }

    pub fn is_identity(&self) -> bool {
        self.low_shelf.gain_db == 0.0
            && self.peaking.gain_db == 0.0
            && self.high_shelf.gain_db == 0.0
    }
}

/// Static and time-constant parameters of one Element compressor.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CompressorSpec {
    pub threshold_db: f64,
    pub ratio: f64,
    pub attack_ms: f64,
    pub release_ms: f64,
    pub knee_db: f64,
    pub makeup_db: f64,
}

impl CompressorSpec {
    pub fn is_identity(&self) -> bool {
        self.ratio == 1.0 && self.makeup_db == 0.0
    }

    /// The static gain reduction in dB for one detected peak level.
    ///
    /// Outside the knee this is the classic hard-knee curve; inside the knee
    /// (width `knee_db`) the reduction joins continuously with a quadratic
    /// interpolation, so the transfer curve has no step.
    pub fn gain_reduction_db(&self, peak: f64) -> f64 {
        let level_db = 20.0 * peak.max(1.0e-9).log10();
        let over = level_db - self.threshold_db;
        let slope = 1.0 - 1.0 / self.ratio;
        let half_knee = self.knee_db / 2.0;
        if self.knee_db > 0.0 && over > -half_knee && over < half_knee {
            let position = over + half_knee;
            slope * position * position / (2.0 * self.knee_db)
        } else if over >= half_knee {
            over * slope
        } else {
            0.0
        }
    }

    /// The linear make-up gain applied after the dynamics.
    pub fn makeup_gain(&self) -> f64 {
        10.0f64.powf(self.makeup_db / 20.0)
    }
}

/// Parameters of the zero-latency Program peak limiter.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LimiterSpec {
    pub ceiling_db: f64,
    pub release_ms: f64,
}

impl LimiterSpec {
    pub fn ceiling_linear(&self) -> f64 {
        10.0f64.powf(self.ceiling_db / 20.0)
    }

    pub fn release_coefficient(&self, sample_rate: f64) -> f64 {
        smoothing_coefficient(self.release_ms, sample_rate)
    }
}

/// One-pole smoothing coefficient of an exponential time constant in ms.
pub fn smoothing_coefficient(time_ms: f64, sample_rate: f64) -> f64 {
    if !time_ms.is_finite() || time_ms <= 0.0 || sample_rate <= 0.0 {
        return 1.0;
    }
    let seconds = time_ms / 1000.0;
    (1.0 - (-1.0 / (seconds * sample_rate)).exp()).clamp(0.0, 1.0)
}

/// Persistent DSP state of one Audio Element contribution.
#[derive(Debug, Clone)]
struct ContributionState {
    last_end_frame: i64,
    sample_rate: f64,
    channels: usize,
    biquads: [[BiquadState; 3]; 2],
    reduction_db: f64,
}

impl ContributionState {
    fn new(
        last_end_frame: i64,
        sample_rate: f64,
        channels: usize,
    ) -> ContributionState {
        ContributionState {
            last_end_frame,
            sample_rate,
            channels,
            biquads: [[BiquadState::default(); 3]; 2],
            reduction_db: 0.0,
        }
    }

    fn reset(&mut self, last_end_frame: i64, sample_rate: f64, channels: usize) {
        *self = ContributionState::new(last_end_frame, sample_rate, channels);
    }
}

/// Persistent DSP state of the Program limiter.
#[derive(Debug, Clone, Copy)]
struct LimiterState {
    last_end_frame: i64,
    gain: f64,
}

/// All cross-chunk DSP state owned by one mix session.
///
/// The store is intentionally keyed by contribution identity rather than by
/// call order: a preview session and one Export job can therefore both
/// guarantee that consecutive windows of the *same* Element continue the same
/// filter and detector state, while a different Element is unaffected.
#[derive(Debug, Default)]
pub struct EffectStateStore {
    contributions: HashMap<String, ContributionState>,
    limiter: Option<LimiterState>,
}

impl EffectStateStore {
    pub fn clear(&mut self) {
        self.contributions.clear();
        self.limiter = None;
    }

    fn contribution_state(
        &mut self,
        key: &str,
        window_start_frame: i64,
        sample_rate: f64,
        channels: usize,
    ) -> &mut ContributionState {
        let state = self
            .contributions
            .entry(key.to_string())
            .or_insert_with(|| {
                ContributionState::new(window_start_frame, sample_rate, channels)
            });
        if state.last_end_frame != window_start_frame
            || state.sample_rate != sample_rate
            || state.channels != channels
        {
            state.reset(window_start_frame, sample_rate, channels);
        }
        state
    }

    fn limiter_state(
        &mut self,
        window_start_frame: i64,
    ) -> &mut LimiterState {
        let state = self.limiter.get_or_insert(LimiterState {
            last_end_frame: window_start_frame,
            gain: 1.0,
        });
        if state.last_end_frame != window_start_frame {
            *state = LimiterState {
                last_end_frame: window_start_frame,
                gain: 1.0,
            };
        }
        state
    }
}

/// Apply the fixed Element chain (equalizer then compressor) in place.
///
/// `payload` is interleaved normalized `f32` PCM on the output grid; `samples`
/// is the number of interleaved samples. The contribution's gain and fade
/// envelope are *not* applied here: Program composes those and the shared mix
/// kernel applies them right after this stage.
pub fn apply_element_chain(
    state: &mut EffectStateStore,
    key: &str,
    window_start_frame: i64,
    sample_rate: f64,
    channels: usize,
    equalizer: Option<&EqualizerSpec>,
    compressor: Option<&CompressorSpec>,
    samples: &[f32],
) -> Result<Vec<f64>, String> {
    if channels == 0 || channels > 2 {
        return Err("audio effect processing supports one or two channels".to_string());
    }
    let mut output: Vec<f64> = samples.iter().map(|value| *value as f64).collect();
    let equalizer = equalizer.filter(|value| !value.is_identity());
    let compressor = compressor.filter(|value| !value.is_identity());
    if equalizer.is_none() && compressor.is_none() {
        return Ok(output);
    }
    let contribution = state.contribution_state(
        key,
        window_start_frame,
        sample_rate,
        channels,
    );
    if let Some(equalizer) = equalizer {
        let coefficients = equalizer.coefficients_at(sample_rate);
        for frame in output.chunks_exact_mut(channels) {
            for (channel, sample) in frame.iter_mut().enumerate() {
                let mut value = *sample;
                for band in 0..3 {
                    value = contribution.biquads[channel][band]
                        .process(coefficients[band], value);
                }
                *sample = value;
            }
        }
    }
    if let Some(compressor) = compressor {
        let attack = smoothing_coefficient(compressor.attack_ms, sample_rate);
        let release = smoothing_coefficient(compressor.release_ms, sample_rate);
        let makeup = compressor.makeup_gain();
        for frame in output.chunks_exact_mut(channels) {
            let peak = frame
                .iter()
                .fold(0.0f64, |current, value| current.max(value.abs()));
            let target = compressor.gain_reduction_db(peak);
            let coefficient = if target > contribution.reduction_db {
                attack
            } else {
                release
            };
            contribution.reduction_db +=
                (target - contribution.reduction_db) * coefficient;
            let gain = makeup * 10.0f64.powf(-contribution.reduction_db / 20.0);
            for sample in frame.iter_mut() {
                *sample *= gain;
            }
        }
    }
    for value in &output {
        if !value.is_finite() {
            return Err("audio effect produced a non-finite sample".to_string());
        }
    }
    contribution.last_end_frame = window_start_frame + (output.len() / channels) as i64;
    Ok(output)
}

/// Mark one contribution window as processed even when it has no effects.
///
/// State continuity must survive a window where the chain is bypassed, so a
/// later re-enable inside the same continuous playback does not look like a
/// jump and resets by surprise.
pub fn note_window(
    state: &mut EffectStateStore,
    key: &str,
    window_start_frame: i64,
    frame_count: i64,
    sample_rate: f64,
    channels: usize,
) {
    let contribution =
        state.contribution_state(key, window_start_frame, sample_rate, channels);
    contribution.last_end_frame = window_start_frame + frame_count;
}

/// Apply the Program limiter to the summed signal in place.
///
/// The gain is linked across channels, so the stereo image is preserved. Gain
/// reduction is instantaneous, recovery follows `release_ms`, and the applied
/// gain is always at or below the ceiling ratio, which makes the ceiling a
/// guarantee rather than a side effect of the final integer clamp. The stage has
/// no lookahead and therefore no delay.
pub fn apply_program_limiter(
    state: &mut EffectStateStore,
    spec: &LimiterSpec,
    window_start_frame: i64,
    sample_rate: f64,
    channels: usize,
    samples: &mut [f64],
) -> Result<(), String> {
    if channels == 0 || channels > 2 {
        return Err("program limiter supports one or two channels".to_string());
    }
    let ceiling = spec.ceiling_linear();
    if !ceiling.is_finite() || ceiling <= 0.0 {
        return Err("program limiter ceiling is not a finite gain".to_string());
    }
    let release = spec.release_coefficient(sample_rate);
    let limiter = state.limiter_state(window_start_frame);
    for frame in samples.chunks_exact_mut(channels) {
        let peak = frame
            .iter()
            .fold(0.0f64, |current, value| current.max(value.abs()));
        let target = if peak > ceiling { ceiling / peak } else { 1.0 };
        if target < limiter.gain {
            limiter.gain = target;
        } else {
            limiter.gain += (1.0 - limiter.gain) * release;
            limiter.gain = limiter.gain.min(target);
        }
        for sample in frame.iter_mut() {
            *sample *= limiter.gain;
        }
    }
    let frames = (samples.len() / channels) as i64;
    limiter.last_end_frame = window_start_frame + frames;
    for value in samples.iter() {
        if !value.is_finite() {
            return Err("program limiter produced a non-finite sample".to_string());
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const RATE: f64 = 48_000.0;

    fn sine(frequency: f64, amplitude: f64, frames: usize) -> Vec<f32> {
        (0..frames)
            .map(|index| {
                let time = index as f64 / RATE;
                (amplitude
                    * (2.0 * std::f64::consts::PI * frequency * time).sin())
                    as f32
            })
            .collect()
    }

    fn rms(samples: &[f32]) -> f64 {
        let total: f64 = samples.iter().map(|value| (*value as f64).powi(2)).sum();
        (total / samples.len() as f64).sqrt()
    }

    fn gain_db(samples: &[f32], reference: f64) -> f64 {
        20.0 * (rms(samples) / reference).log10()
    }

    /// Physical oracle: a peaking band with `+gain` boosts a steady sine at its
    /// own centre frequency by that gain, and leaves a distant sine untouched.
    #[test]
    fn peaking_band_matches_its_own_gain_at_centre() {
        let spec = EqualizerSpec {
            low_shelf: EqBandSpec {
                frequency_hz: 120.0,
                gain_db: 0.0,
                q: 1.0,
            },
            peaking: EqBandSpec {
                frequency_hz: 1_000.0,
                gain_db: 6.0,
                q: 1.0,
            },
            high_shelf: EqBandSpec {
                frequency_hz: 8_000.0,
                gain_db: 0.0,
                q: 1.0,
            },
        };
        let mut store = EffectStateStore::default();
        let steady = sine(1_000.0, 0.5, 48_000 * 2);
        let processed = apply_element_chain(
            &mut store,
            "a|b",
            0,
            RATE,
            1,
            Some(&spec),
            None,
            &steady,
        )
        .unwrap();
        let reference = rms(&steady);
        let tail: Vec<f32> = processed[48_000..].iter().map(|v| *v as f32).collect();
        let measured = gain_db(&tail, reference);
        assert!(
            (measured - 6.0).abs() < 0.1,
            "expected +6 dB at the band centre, measured {measured}"
        );

        let mut store = EffectStateStore::default();
        let low = sine(100.0, 0.5, 48_000 * 2);
        let processed = apply_element_chain(
            &mut store,
            "a|b",
            0,
            RATE,
            1,
            Some(&spec),
            None,
            &low,
        )
        .unwrap();
        let reference = rms(&low);
        let tail: Vec<f32> = processed[48_000..].iter().map(|v| *v as f32).collect();
        let measured = gain_db(&tail, reference);
        assert!(
            measured.abs() < 0.1,
            "a 1 kHz peaking band must not change a 100 Hz sine, got {measured}"
        );
    }

    #[test]
    fn shelf_bands_reach_their_gain_at_the_band_edges() {
        let spec = EqualizerSpec {
            low_shelf: EqBandSpec {
                frequency_hz: 200.0,
                gain_db: -9.0,
                q: 0.707,
            },
            peaking: EqBandSpec {
                frequency_hz: 1_000.0,
                gain_db: 0.0,
                q: 1.0,
            },
            high_shelf: EqBandSpec {
                frequency_hz: 6_000.0,
                gain_db: 4.0,
                q: 0.707,
            },
        };
        let low = sine(30.0, 0.5, 48_000 * 2);
        let mut store = EffectStateStore::default();
        let processed = apply_element_chain(
            &mut store,
            "low",
            0,
            RATE,
            1,
            Some(&spec),
            None,
            &low,
        )
        .unwrap();
        let reference = rms(&low);
        let tail: Vec<f32> = processed[48_000..].iter().map(|v| *v as f32).collect();
        let measured = gain_db(&tail, reference);
        assert!(
            (measured + 9.0).abs() < 0.5,
            "low shelf must reach -9 dB at 30 Hz, measured {measured}"
        );

        let high = sine(15_000.0, 0.5, 48_000 * 2);
        let mut store = EffectStateStore::default();
        let processed = apply_element_chain(
            &mut store,
            "high",
            0,
            RATE,
            1,
            Some(&spec),
            None,
            &high,
        )
        .unwrap();
        let reference = rms(&high);
        let tail: Vec<f32> = processed[48_000..].iter().map(|v| *v as f32).collect();
        let measured = gain_db(&tail, reference);
        assert!(
            (measured - 4.0).abs() < 0.5,
            "high shelf must reach +4 dB at 15 kHz, measured {measured}"
        );
    }

    #[test]
    fn compressor_reaches_the_static_curve_in_steady_state() {
        let spec = CompressorSpec {
            threshold_db: -20.0,
            ratio: 4.0,
            attack_ms: 5.0,
            release_ms: 100.0,
            knee_db: 0.0,
            makeup_db: 0.0,
        };
        // A constant-amplitude signal has a constant detector target, so the
        // steady state is exactly the static curve. Input peaks at -10 dB with a
        // -20 dB threshold and a 4:1 ratio, i.e. 7.5 dB of gain reduction.
        let amplitude = 10.0f64.powf(-10.0 / 20.0) as f32;
        let steady = vec![amplitude; 48_000 * 2];
        let mut store = EffectStateStore::default();
        let processed = apply_element_chain(
            &mut store,
            "comp",
            0,
            RATE,
            1,
            None,
            Some(&spec),
            &steady,
        )
        .unwrap();
        let expected_reduction = spec.gain_reduction_db(amplitude as f64);
        assert!((expected_reduction - 7.5).abs() < 1.0e-6);
        let measured_ratio = processed[95_000] / amplitude as f64;
        let measured = 20.0 * measured_ratio.log10();
        assert!(
            (measured + expected_reduction).abs() < 0.05,
            "steady state must follow the static curve, measured {measured}"
        );
    }

    #[test]
    fn compressor_attack_and_release_follow_their_time_constants() {
        let spec = CompressorSpec {
            threshold_db: -40.0,
            ratio: 8.0,
            attack_ms: 20.0,
            release_ms: 200.0,
            knee_db: 0.0,
            makeup_db: 0.0,
        };
        // 400 ms quiet, 200 ms loud, 400 ms quiet: a DC step is the simplest
        // signal whose peak detector has an exactly known target.
        let quiet = 0.001f32;
        let loud = 0.5f32;
        let mut samples: Vec<f32> = vec![quiet; 19_200];
        samples.extend(vec![loud; 9_600]);
        samples.extend(vec![quiet; 19_200]);
        let mut store = EffectStateStore::default();
        let processed = apply_element_chain(
            &mut store,
            "env",
            0,
            RATE,
            1,
            None,
            Some(&spec),
            &samples,
        )
        .unwrap();
        let steady = spec.gain_reduction_db(loud as f64);
        let reduction_at = |index: usize, input: f32| {
            -(20.0 * (processed[index] / input as f64).log10())
        };
        // 150 ms into a 20 ms attack the detector is already at steady state.
        let during = reduction_at(19_200 + 7_200, loud);
        assert!(
            during > steady * 0.9,
            "attack must reach steady state, got {during} of {steady}"
        );
        // One release time constant after the tone stops the residual reduction
        // is 1/e of the steady reduction.
        let released = reduction_at(19_200 + 9_600 + 9_600, quiet);
        let expected = steady * (-1.0f64).exp();
        assert!(
            (released - expected).abs() < steady * 0.08,
            "expected about {expected} dB after one release constant, got {released}"
        );
        // Much later the compressor has fully recovered.
        let recovered = reduction_at(processed.len() - 1, quiet);
        assert!(
            recovered < steady * 0.2,
            "two release constants must leave a small residual, got {recovered}"
        );
    }

    #[test]
    fn limiter_holds_the_ceiling_on_transients_without_delay() {
        let ceiling_db = -6.0;
        let spec = LimiterSpec {
            ceiling_db,
            release_ms: 50.0,
        };
        let ceiling = spec.ceiling_linear();
        let mut samples = vec![0.0f64; 96_000];
        samples[48_000] = 1.0;
        samples[48_001] = -0.9;
        for index in 60_000..61_000 {
            samples[index] = 0.99;
        }
        let mut store = EffectStateStore::default();
        apply_program_limiter(&mut store, &spec, 0, RATE, 1, &mut samples).unwrap();
        assert!(samples.iter().all(|value| value.abs() <= ceiling + 1.0e-9));
        // No lookahead: the impulse keeps its position and is exactly bounded.
        assert!((samples[48_000].abs() - ceiling).abs() < 1.0e-9);
    }

    #[test]
    fn limiter_recovers_after_the_release_time() {
        let spec = LimiterSpec {
            ceiling_db: -6.0,
            release_ms: 20.0,
        };
        // A constant quiet signal makes the recovered gain observable.
        let quiet = 0.01f64;
        let mut samples = vec![quiet; 48_000];
        samples[0] = 1.0;
        let mut store = EffectStateStore::default();
        apply_program_limiter(&mut store, &spec, 0, RATE, 1, &mut samples).unwrap();
        assert!(samples[0] < 0.51);
        let recovered = samples[4_799] / quiet;
        assert!(
            recovered > 0.99,
            "gain must recover inside the window, got {recovered}"
        );
    }

    #[test]
    fn adjacent_windows_continue_the_same_state() {
        let spec = LimiterSpec {
            ceiling_db: -6.0,
            release_ms: 30.0,
        };
        let mut whole = vec![0.0f64; 4_800];
        whole[10] = 1.0;
        let mut store = EffectStateStore::default();
        apply_program_limiter(&mut store, &spec, 0, RATE, 1, &mut whole).unwrap();

        let mut first = vec![0.0f64; 2_400];
        first[10] = 1.0;
        let mut second = vec![0.0f64; 2_400];
        let mut store = EffectStateStore::default();
        apply_program_limiter(&mut store, &spec, 0, RATE, 1, &mut first).unwrap();
        apply_program_limiter(&mut store, &spec, 2_400, RATE, 1, &mut second).unwrap();
        for index in 0..2_400 {
            assert!((whole[index] - first[index]).abs() < 1.0e-12);
            assert!((whole[2_400 + index] - second[index]).abs() < 1.0e-12);
        }
    }

    #[test]
    fn a_jump_resets_the_state_instead_of_reusing_it() {
        let spec = LimiterSpec {
            ceiling_db: -6.0,
            release_ms: 500.0,
        };
        let mut loud = vec![1.0f64; 1_000];
        let mut store = EffectStateStore::default();
        apply_program_limiter(&mut store, &spec, 0, RATE, 1, &mut loud).unwrap();
        let mut later = vec![1.0f64; 1_000];
        apply_program_limiter(&mut store, &spec, 96_000, RATE, 1, &mut later).unwrap();
        // The non-adjacent window starts from the zero state, so the very first
        // frame is limited by exactly the ceiling ratio and not by a held gain.
        let expected = spec.ceiling_linear();
        assert!((later[0] - expected).abs() < 1.0e-9);
    }

    #[test]
    fn equalizer_split_windows_match_one_pass() {
        let spec = EqualizerSpec {
            low_shelf: EqBandSpec {
                frequency_hz: 120.0,
                gain_db: 5.0,
                q: 0.707,
            },
            peaking: EqBandSpec {
                frequency_hz: 900.0,
                gain_db: -4.0,
                q: 1.2,
            },
            high_shelf: EqBandSpec {
                frequency_hz: 7_000.0,
                gain_db: 3.0,
                q: 0.707,
            },
        };
        let signal = sine(440.0, 0.4, 4_800);
        let mut store = EffectStateStore::default();
        let whole = apply_element_chain(
            &mut store, "eq", 0, RATE, 1, Some(&spec), None, &signal,
        )
        .unwrap();
        let mut store = EffectStateStore::default();
        let first = apply_element_chain(
            &mut store, "eq", 0, RATE, 1, Some(&spec), None, &signal[..2_000],
        )
        .unwrap();
        let second = apply_element_chain(
            &mut store, "eq", 2_000, RATE, 1, Some(&spec), None, &signal[2_000..],
        )
        .unwrap();
        for index in 0..2_000 {
            assert!((whole[index] - first[index]).abs() < 1.0e-12);
        }
        for index in 0..2_800 {
            assert!((whole[2_000 + index] - second[index]).abs() < 1.0e-12);
        }
    }
}
