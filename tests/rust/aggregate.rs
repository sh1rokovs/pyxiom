use super::*;
#[test]
fn induction_uses_output_order_and_multiplicity() {
    assert!(equivalent(&[[1, 1], [0, 0]]));
    assert!(!equivalent(&[[0, 1], [1, 0]]));
    assert!(!equivalent(&[[0, 0], [0, 0]]));
}
