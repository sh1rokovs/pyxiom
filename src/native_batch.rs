// Appended to the generated kernel. All storage belongs to one batch call.
// -1 means an input did not fit, 0 requests Python fallback, 1 holds a result.
#[repr(C)]
pub struct Row {
    x: i64,
    y: i64,
    state: i64,
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn pyxiom_batch(data: *mut Row, len: usize) {
    // The adapter gives each invocation an exclusive, initialized slice.
    let rows = unsafe { std::slice::from_raw_parts_mut(data, len) };
    for row in rows {
        if row.state == 0 {
            if let Some((x, y)) = compute(row.x.into(), row.y.into()) {
                row.x = x;
                row.y = y;
                row.state = 1;
            }
        }
    }
}
