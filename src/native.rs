//! Experimental checked-integer backend for verified payment functions.
use crate::{frontend, ir::*, solver};
use serde_json::{Value, json};
use std::{fs, path::Path, time::Duration};

pub(crate) const MODULE: &str = if cfg!(windows) {
    "pyxiom_native.pyd"
} else {
    "pyxiom_native.so"
};

fn condition(c: &Condition) -> String {
    match c {
        Condition::Compare(a, r, b) => {
            let op = match r {
                Rel::Eq => "==",
                Rel::Ne => "!=",
                Rel::Lt => "<",
                Rel::Le => "<=",
                Rel::Gt => ">",
                Rel::Ge => ">=",
            };
            format!("(v{a} {op} v{b})")
        }
        Condition::Not(inner) => format!("(!{})", condition(inner)),
        Condition::All(parts) | Condition::Any(parts) => {
            let all = matches!(c, Condition::All(_));
            if parts.is_empty() {
                return all.to_string();
            }
            format!(
                "({})",
                parts
                    .iter()
                    .map(condition)
                    .collect::<Vec<_>>()
                    .join(if all { " && " } else { " || " })
            )
        }
    }
}

fn emit(p: &Program) -> Result<String, String> {
    let mut source = String::from(
        "#![allow(unused_parens,unused_variables,unreachable_code)]\nfn compute(v0:i128,v1:i128)->Option<(i64,i64)>{\n",
    );
    for (i, op) in p.ops.iter().enumerate() {
        let expr = match op {
            Op::Const(n) => i128::try_from(n)
                .map_err(|_| "Constant outside native i128 range")?
                .to_string(),
            Op::Add(a, b) => format!("v{a}.checked_add(v{b})?"),
            Op::Sub(a, b) => format!("v{a}.checked_sub(v{b})?"),
            Op::Mul(a, b) => format!("v{a}.checked_mul(v{b})?"),
            Op::Div(a, b) => format!("v{a}.checked_div_euclid(v{b})?"),
            Op::Select(test, a, b) => format!("if {} {{ v{a} }} else {{ v{b} }}", condition(test)),
        };
        source.push_str(&format!("let v{}:i128={expr};\n", i + 2));
    }
    source.push_str(&format!("if !{} {{return None;}}\n", condition(&p.pre)));
    for prop in p
        .properties
        .iter()
        .filter(|prop| prop.name == p.properties[0].name)
    {
        let guard = prop
            .path
            .guards
            .iter()
            .map(|(c, t)| format!("({} == {t})", condition(c)))
            .collect::<Vec<_>>()
            .join(" && ");
        let guard = if guard.is_empty() { "true" } else { &guard };
        source.push_str(&format!(
            "if {guard} {{return Some((i64::try_from(v{}).ok()?,i64::try_from(v{}).ok()?));}}\n",
            prop.outputs[0], prop.outputs[1]
        ));
    }
    source.push_str(
        r#"None
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pyxiom_call(a:i64,r:i64,out:*mut i64)->bool {
    let Some((x,y))=compute(a.into(),r.into()) else { return false; };
    // The CPython adapter supplies a local array of two i64s.
    unsafe { out.write(x); out.add(1).write(y); }
    true
}
"#,
    );
    source.push_str(include_str!("native_batch.rs"));
    Ok(source)
}

pub fn build(file: &Path, name: &str, out: &Path) -> Result<Value, String> {
    let source = fs::read_to_string(file)
        .map_err(|e| e.to_string())?
        .replace("\r\n", "\n");
    let p = frontend::parse(&source, name).map_err(|e| format!("{e:?}"))?;
    let proof = solver::prove(&p, Duration::from_secs(5));
    if proof["status"] != "PROVED" {
        return Err(format!("Source not proved: {proof}"));
    }
    build_verified(&p, name, out)
}

pub(crate) fn build_verified(p: &Program, name: &str, out: &Path) -> Result<Value, String> {
    let code = emit(p)?;
    fs::create_dir(out).map_err(|e| format!("Expected a new output directory: {e}"))?;
    fs::write(out.join("kernel.rs"), code).map_err(|e| e.to_string())?;
    fs::write(out.join("bridge.c"), include_str!("native_bridge.c")).map_err(|e| e.to_string())?;
    let mut compiler = crate::python();
    #[cfg(windows)]
    {
        let cl = find_msvc_tools::find_tool(std::env::consts::ARCH, "cl.exe")
            .ok_or("MSVC C compiler not found. Install Visual Studio C++ Build Tools.")?;
        for (key, value) in cl.env() {
            compiler.env(key, value);
        }
        compiler.env("PYXIOM_CL", cl.path());
    }
    let status = compiler
        .args(["-S", "-c", include_str!("python/native_build.py"), MODULE])
        .current_dir(out)
        .output()
        .map_err(|e| e.to_string())?;
    if !status.status.success() {
        return Err(format!(
            "{}{}",
            String::from_utf8_lossy(&status.stdout),
            String::from_utf8_lossy(&status.stderr)
        ));
    }
    Ok(
        json!({"status":"BUILT","module":out.join(MODULE),"function":name,"source_proof":"PROVED","exports":["split_payment","split_payment_batch"],"fallback":"Assign pyxiom_native.fallback to the original function"}),
    )
}
