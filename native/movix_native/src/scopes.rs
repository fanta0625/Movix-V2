//! Program scope measurement for the three first-generation scopes.
//!
//! This module owns the physical measurement of a fresh Program canvas RGB24
//! frame: luma waveform, RGB parade and vectorscope. It is deliberately a pure
//! function of pixels and dimensions: it has no Project, media, transport or UI
//! knowledge, so a stale or mismatched frame can never be reported as a current
//! measurement by this layer. Qt only paints the returned grids.
//!
//! Coordinates and scales:
//!
//! * luma uses the BT.709 non-linear luma weights 0.2126 / 0.7152 / 0.0722 on
//!   the 8-bit full-range Program RGB values;
//! * waveform columns are the horizontal Program raster position; rows are the
//!   luma code value with 255 at the top and 0 at the bottom;
//! * RGB parade repeats the same mapping for each R, G and B channel in three
//!   adjacent 256-column panels;
//! * vectorscope maps BT.709 Cb/Cr to a 256x256 grid with the neutral point at
//!   (127.5, 127.5), +Cr to the right and +Cb up.
//!
//! Grid intensity is an auto-gained square root of the bin count so a sparse
//! trace stays visible; the exact luma histogram is returned separately for
//! verifiable numeric assertions.

pub const SCOPE_SIZE: usize = 256;
pub const SCOPE_GRID_PIXELS: usize = SCOPE_SIZE * SCOPE_SIZE;
pub const PARADE_WIDTH: usize = SCOPE_SIZE * 3;

#[derive(Debug, Clone)]
pub struct ScopeMeasurement {
    pub width: u32,
    pub height: u32,
    pub luma_histogram: Vec<u32>,
    pub waveform: Vec<u8>,
    pub parade: Vec<u8>,
    pub vectorscope: Vec<u8>,
}

fn luma_code(red: u8, green: u8, blue: u8) -> u8 {
    let value = 0.2126 * red as f64 + 0.7152 * green as f64 + 0.0722 * blue as f64;
    value.round().clamp(0.0, 255.0) as u8
}

fn auto_gain(counts: &[u32]) -> Vec<u8> {
    let maximum = counts.iter().copied().max().unwrap_or(0).max(1) as f64;
    counts
        .iter()
        .map(|count| {
            if *count == 0 {
                0
            } else {
                let normalized = (*count as f64 / maximum).sqrt();
                (normalized * 255.0 + 0.5).floor().clamp(0.0, 255.0) as u8
            }
        })
        .collect()
}

/// Measure one tightly packed RGB24 Program canvas.
pub fn measure_program_scopes(
    raster: &[u8],
    width: u32,
    height: u32,
) -> Result<ScopeMeasurement, String> {
    if width == 0 || height == 0 {
        return Err("scope input dimensions must be positive".to_string());
    }
    let pixels = (width as usize)
        .checked_mul(height as usize)
        .ok_or_else(|| "scope input size is not representable".to_string())?;
    if raster.len() != pixels * 3 {
        return Err("scope input is not tightly packed RGB24".to_string());
    }
    let mut luma_counts = vec![0u32; SCOPE_SIZE];
    let mut waveform = vec![0u32; SCOPE_GRID_PIXELS];
    let mut parade = vec![0u32; PARADE_WIDTH * SCOPE_SIZE];
    let mut vectorscope = vec![0u32; SCOPE_GRID_PIXELS];
    for y in 0..height as usize {
        for x in 0..width as usize {
            let offset = (y * width as usize + x) * 3;
            let red = raster[offset];
            let green = raster[offset + 1];
            let blue = raster[offset + 2];
            let luma = luma_code(red, green, blue) as usize;
            luma_counts[luma] += 1;
            let column = x * SCOPE_SIZE / width as usize;
            let column = column.min(SCOPE_SIZE - 1);
            let row = SCOPE_SIZE - 1 - luma;
            waveform[row * SCOPE_SIZE + column] += 1;
            for (panel, value) in [red, green, blue].iter().enumerate() {
                let row = SCOPE_SIZE - 1 - *value as usize;
                let column = panel * SCOPE_SIZE + x * SCOPE_SIZE / width as usize;
                parade[row * PARADE_WIDTH + column.min(panel * SCOPE_SIZE + SCOPE_SIZE - 1)] += 1;
            }
            let rf = red as f64 / 255.0;
            let gf = green as f64 / 255.0;
            let bf = blue as f64 / 255.0;
            let cb = -0.114572 * rf - 0.385428 * gf + 0.5 * bf;
            let cr = 0.5 * rf - 0.454153 * gf - 0.045847 * bf;
            let vs_x = (127.5 + cr * 255.0).round().clamp(0.0, 255.0) as usize;
            let vs_y = (127.5 - cb * 255.0).round().clamp(0.0, 255.0) as usize;
            vectorscope[vs_y * SCOPE_SIZE + vs_x] += 1;
        }
    }
    Ok(ScopeMeasurement {
        width,
        height,
        luma_histogram: luma_counts,
        waveform: auto_gain(&waveform),
        parade: auto_gain(&parade),
        vectorscope: auto_gain(&vectorscope),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn gray(level: u8) -> Vec<u8> {
        vec![level, level, level].repeat(4)
    }

    #[test]
    fn mid_gray_lands_on_its_luma_row() {
        let measurement = measure_program_scopes(&gray(128), 2, 2).unwrap();
        assert_eq!(measurement.luma_histogram[128], 4);
        assert_eq!(measurement.waveform[(255 - 128) * SCOPE_SIZE], 255);
    }

    #[test]
    fn black_and_white_use_the_ends() {
        let black = measure_program_scopes(&gray(0), 2, 2).unwrap();
        assert_eq!(black.luma_histogram[0], 4);
        assert_ne!(black.waveform[255 * SCOPE_SIZE], 0);
        let white = measure_program_scopes(&gray(255), 2, 2).unwrap();
        assert_eq!(white.luma_histogram[255], 4);
        assert_ne!(white.waveform[0], 0);
    }

    #[test]
    fn primaries_land_on_their_parade_panels() {
        let raster = vec![255, 0, 0];
        let measurement = measure_program_scopes(&raster, 1, 1).unwrap();
        assert_ne!(measurement.parade[(255 - 255) * PARADE_WIDTH], 0);
        assert_ne!(measurement.parade[(255 - 0) * PARADE_WIDTH + SCOPE_SIZE], 0);
        assert_ne!(measurement.parade[(255 - 0) * PARADE_WIDTH + 2 * SCOPE_SIZE], 0);
    }

    #[test]
    fn neutral_pixels_sit_at_the_vectorscope_centre() {
        let raster = vec![128, 128, 128];
        let measurement = measure_program_scopes(&raster, 1, 1).unwrap();
        let hits = (127..=128)
            .flat_map(|row| (127..=128).map(move |column| row * SCOPE_SIZE + column))
            .filter(|index| measurement.vectorscope[*index] != 0)
            .count();
        assert!(hits > 0);
    }

    fn brightest(grid: &[u8]) -> (usize, usize) {
        let (index, _) = grid
            .iter()
            .enumerate()
            .max_by_key(|(_, value)| **value)
            .unwrap();
        (index / SCOPE_SIZE, index % SCOPE_SIZE)
    }

    #[test]
    fn blue_leans_toward_negative_cb_and_red_toward_positive_cr() {
        let blue = measure_program_scopes(&[0, 0, 255], 1, 1).unwrap();
        let red = measure_program_scopes(&[255, 0, 0], 1, 1).unwrap();
        let (blue_row, blue_column) = brightest(&blue.vectorscope);
        let (red_row, red_column) = brightest(&red.vectorscope);
        assert!(blue_row < 128);
        assert!(blue_column < 128);
        assert!(red_row > 128);
        assert!(red_column > 200);
    }

    #[test]
    fn rejects_bad_buffers() {
        assert!(measure_program_scopes(&[0, 0], 1, 1).is_err());
        assert!(measure_program_scopes(&[], 0, 1).is_err());
    }
}