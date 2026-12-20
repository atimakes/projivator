pub fn prototype_message() -> &'static str {
    "Projivator native development prototype"
}

#[cfg(test)]
mod tests {
    use super::prototype_message;

    #[test]
    fn identifies_native_development_prototype() {
        assert_eq!(
            prototype_message(),
            "Projivator native development prototype"
        );
    }
}
