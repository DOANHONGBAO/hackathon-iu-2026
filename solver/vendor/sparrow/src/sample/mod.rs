/// Short searches during periodic separation. Large reinsertion searches
/// and initial placement use their full sampling budgets.
pub static QUICK: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
pub fn quick() -> bool { QUICK.load(std::sync::atomic::Ordering::Relaxed) }

mod best_samples;
mod coord_descent;
pub mod search;
pub mod uniform_sampler;