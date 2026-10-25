/// Adds two numbers.
pub fn add(a: i64, b: i64) -> i64 {
    a + b
}

#[cfg(test)]
mod tests {
    use super::add;

    #[test]
    fn fixture_green_adds() {
        assert_eq!(add(2, 3), 5);
    }
}
