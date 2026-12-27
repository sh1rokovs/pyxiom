use num_bigint::BigInt;
use num_integer::Integer;

pub type Id = usize;

// Each assignment binds a name to a new immutable value. Inputs occupy slots 0 and 1.
pub enum Op {
    Const(BigInt),
    Add(Id, Id),
    Sub(Id, Id),
    Mul(Id, Id),
    Div(Id, Id),
    Select(Condition, Id, Id),
}

#[derive(Clone, Copy)]
pub enum Rel {
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
}
#[derive(Clone)]
pub enum Condition {
    Compare(Id, Rel, Id),
    All(Vec<Condition>),
    Any(Vec<Condition>),
    Not(Box<Condition>),
}

#[derive(Clone, Default)]
pub struct Path {
    // Merged tests do not constrain reachability. Resolve their trace on replay.
    pub joins: Vec<(usize, Condition)>,
    pub guards: Vec<(Condition, bool)>,
    pub steps: Vec<serde_json::Value>,
}

pub struct Property {
    pub path: Path,
    pub site: usize,
    pub outputs: Vec<Id>,
    pub arguments: Vec<(String, Id)>,
    pub kind: &'static str,
    pub function: String,
    pub text: String,
    pub name: String,
    pub line: usize,
    pub condition: Condition,
}

pub struct Program {
    pub ops: Vec<Op>,
    pub requires: Vec<String>,
    pub pre: Condition,
    pub properties: Vec<Property>,
    pub checks: Vec<Property>,
    pub line: usize,
}

impl Program {
    pub fn replay(&self, input: [BigInt; 2]) -> Vec<BigInt> {
        let mut v = Vec::from(input);
        for op in &self.ops {
            v.push(match *op {
                Op::Const(ref n) => n.clone(),
                Op::Add(a, b) => &v[a] + &v[b],
                Op::Sub(a, b) => &v[a] - &v[b],
                Op::Mul(a, b) => &v[a] * &v[b],
                Op::Div(a, b) => v[a].div_floor(&v[b]),
                Op::Select(ref test, a, b) => v[if holds(test, &v) { a } else { b }].clone(),
            });
        }
        v
    }
}

pub fn holds(cond: &Condition, v: &[BigInt]) -> bool {
    match cond {
        Condition::All(cs) => cs.iter().all(|c| holds(c, v)),
        Condition::Any(cs) => cs.iter().any(|c| holds(c, v)),
        Condition::Not(c) => !holds(c, v),
        &Condition::Compare(a, rel, b) => match rel {
            Rel::Eq => v[a] == v[b],
            Rel::Ne => v[a] != v[b],
            Rel::Lt => v[a] < v[b],
            Rel::Le => v[a] <= v[b],
            Rel::Gt => v[a] > v[b],
            Rel::Ge => v[a] >= v[b],
        },
    }
}
