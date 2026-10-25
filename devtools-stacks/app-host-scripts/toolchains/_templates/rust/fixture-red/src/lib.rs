/// Adds two numbers.
pub fn add(a: i64, b: i64) -> i64 {
    a + b
}

#[cfg(test)]
mod tests {
    use super::add;

    #[test]
    fn fixture_red_adds_wrongly() {
        assert_eq!(add(2, 2), 5);
    }

    #[test]
    fn fixture_red_adds_rightly() {
        assert_eq!(add(2, 3), 5);
    }
}
