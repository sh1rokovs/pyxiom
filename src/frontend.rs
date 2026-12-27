use crate::ir::*;
use num_bigint::BigInt;
use ruff_python_ast::{
    BoolOp, CmpOp, Expr, Number, Operator, Stmt, StmtFunctionDef, UnaryOp, token::TokenKind,
};
use ruff_python_parser::{parse_expression, parse_module};
use ruff_text_size::Ranged;
use serde_json::json;
use std::collections::HashMap;

#[derive(Debug)]
pub enum Failure {
    Unsupported(String),
    Invalid(String),
}
use Failure::*;
type Result<T> = std::result::Result<T, Failure>;
type Names = HashMap<String, Vec<Id>>;

fn named(expr: &Expr, s: &str) -> bool {
    matches!(expr,Expr::Name(n) if n.id.as_str()==s)
}

fn literal(expr: &Expr) -> Option<BigInt> {
    if let Expr::NumberLiteral(n) = expr
        && let Number::Int(i) = &n.value
    {
        return i.to_string().parse().ok();
    }
    None
}

struct Clause<'a> {
    key: &'a str,
    text: &'a str,
    line: usize,
}

struct Function<'a> {
    def: &'a StmtFunctionDef,
    arity: usize,
    pre: Vec<Clause<'a>>,
    post: Vec<Clause<'a>>,
}

fn signature(f: &StmtFunctionDef) -> Result<usize> {
    let p = &f.parameters;
    if f.is_async
        || !f.decorator_list.is_empty()
        || f.type_params.is_some()
        || p.len() != p.args.len()
        || p.args.iter().any(|a| {
            a.default.is_some()
                || a.name().as_str() == "result"
                || !a.annotation().is_some_and(|e| named(e, "int"))
        })
    {
        return Err(Unsupported(format!(
            "Unsupported signature or decorator on {}",
            f.name
        )));
    }
    match f.returns.as_deref() {
        Some(e) if named(e, "int") => Ok(1),
        Some(Expr::Subscript(s))
            if named(&s.value, "tuple")
                && matches!(s.slice.as_ref(),Expr::Tuple(t)
            if t.elts.len()==2 && t.elts.iter().all(|e|named(e,"int"))) =>
        {
            Ok(2)
        }
        _ => Err(Unsupported(format!(
            "Expected int or tuple[int, int] return on {}",
            f.name
        ))),
    }
}

pub struct Module<'a> {
    source: &'a str,
    functions: HashMap<&'a str, Function<'a>>,
}

impl<'a> Module<'a> {
    fn line(&self, node: &impl Ranged) -> usize {
        self.source[..node.start().to_usize()].matches('\n').count() + 1
    }

    fn directive(&mut self, token: &impl Ranged, d: &'a str) -> Result<()> {
        let line = self.line(token);
        let bad = || Invalid(format!("Invalid or misplaced directive at line {line}"));
        let f = self
            .functions
            .values_mut()
            .find(|f| {
                let first = f.def.body[0].start();
                f.def.returns.as_ref().unwrap().end() < token.start() && token.start() < first
            })
            .ok_or_else(bad)?;
        let prefix = |i: usize| self.source[..i].rsplit('\n').next().unwrap();
        let indent = prefix(token.start().to_usize());
        if !indent.trim().is_empty() || indent != prefix(f.def.body[0].start().to_usize()) {
            return Err(bad());
        }
        if let Some(text) = d.trim().strip_prefix("requires ") {
            f.pre.push(Clause {
                key: "requires",
                text: text.trim(),
                line,
            });
        } else if let Some(s) = d.trim().strip_prefix("ensures ") {
            let (key, text) = s.split_once(':').ok_or_else(bad)?;
            if key.is_empty()
                || !key.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
                || f.post.iter().any(|c| c.key == key)
            {
                return Err(bad());
            }
            f.post.push(Clause {
                key,
                text: text.trim(),
                line,
            });
        } else {
            return Err(bad());
        }
        Ok(())
    }
}

// Each pending prefix chooses the other arm of one comparison. A run follows
// Python evaluation order, including branches inside nested calls.
struct Run<'a, 'b> {
    module: &'b Module<'a>,
    program: &'b mut Program,
    pending: &'b mut Vec<Vec<bool>>,
    choices: Vec<bool>,
    shared: usize,
    path: Path,
    stack: Vec<String>,
    used: &'b mut std::collections::BTreeSet<String>,
    contract: bool,
}

impl Run<'_, '_> {
    fn push(&mut self, op: Op) -> Id {
        self.program.ops.push(op);
        self.program.ops.len() + 1
    }

    fn value(&mut self, e: &Expr, names: &Names) -> Result<Vec<Id>> {
        match e {
            Expr::Name(n) => names
                .get(n.id.as_str())
                .cloned()
                .ok_or_else(|| Unsupported(format!("Unknown variable {}", n.id))),
            Expr::Tuple(t) if t.elts.len() == 2 => Ok(vec![
                self.integer(&t.elts[0], names)?,
                self.integer(&t.elts[1], names)?,
            ]),
            Expr::Call(c) if !self.contract => {
                let line = self.module.line(e);
                let Expr::Name(n) = c.func.as_ref() else {
                    return Err(Unsupported(format!("Dynamic call at line {line}")));
                };
                let name = n.id.as_str();
                if self.path.steps.len() >= 512 {
                    return Err(Unsupported("Call expansion limit".into()));
                }
                if names.contains_key(name)
                    || !c.arguments.keywords.is_empty()
                    || self.stack.iter().any(|s| s == name)
                    || self.stack.len() >= 32
                {
                    return Err(Unsupported(format!(
                        "Ambiguous, recursive or unsupported call {name} at line {line}"
                    )));
                }
                let f =
                    self.module.functions.get(name).ok_or_else(|| {
                        Unsupported(format!("Unknown call {name} at line {line}"))
                    })?;
                if f.def.parameters.args.len() != c.arguments.args.len() {
                    return Err(Unsupported(format!("Wrong argument count at line {line}")));
                }
                let mut args = vec![];
                for arg in &c.arguments.args {
                    args.push(self.integer(arg, names)?);
                }
                self.path.steps.push(json!({"call":name,"line":line}));
                self.invoke(f, args, line)
            }
            _ => Ok(vec![self.integer(e, names)?]),
        }
    }

    fn integer(&mut self, e: &Expr, names: &Names) -> Result<Id> {
        let op = match e {
            Expr::BoolOp(b) => {
                // In value position and/or return an operand, not a bool.
                let mut value = self.integer(&b.values[0], names)?;
                for (prev, next) in b.values.iter().zip(&b.values[1..]) {
                    let guard = Condition::Compare(value, Rel::Ne, self.push(Op::Const(0.into())));
                    if !self.contract
                        && ruff_python_ast::helpers::any_over_expr(next, |e| {
                            matches!(e, Expr::Call(_))
                        })
                    {
                        if self.decide(prev, guard)? != (b.op == BoolOp::And) {
                            return Ok(value);
                        }
                        value = self.integer(next, names)?;
                    } else {
                        let rhs = self.integer(next, names)?;
                        value = self.push(match b.op {
                            BoolOp::And => Op::Select(guard, rhs, value),
                            BoolOp::Or => Op::Select(guard, value, rhs),
                        });
                    }
                }
                return Ok(value);
            }
            Expr::Call(_) if self.contract => return Err(Unsupported("Calls in contracts".into())),
            Expr::Name(_) | Expr::Call(_) => {
                let value = self.value(e, names)?;
                if let [id] = value.as_slice() {
                    return Ok(*id);
                }
                return Err(Unsupported("Expected scalar".into()));
            }
            Expr::NumberLiteral(_) => {
                Op::Const(literal(e).ok_or_else(|| Unsupported("Expected integer".into()))?)
            }
            Expr::UnaryOp(u) if u.op == UnaryOp::UAdd => return self.integer(&u.operand, names),
            Expr::UnaryOp(u) if u.op == UnaryOp::USub => Op::Sub(
                self.push(Op::Const(0.into())),
                self.integer(&u.operand, names)?,
            ),
            Expr::BinOp(b) => {
                let x = self.integer(&b.left, names)?;
                let y = self.integer(&b.right, names)?;
                match b.op {
                    Operator::Add => Op::Add(x, y),
                    Operator::Sub => Op::Sub(x, y),
                    Operator::Mult => Op::Mul(x, y),
                    Operator::FloorDiv if literal(&b.right).is_some_and(|n| n > 0.into()) => {
                        Op::Div(x, y)
                    }
                    _ => {
                        return Err(Unsupported(
                            "Expected +, -, * or // with a positive literal".into(),
                        ));
                    }
                }
            }
            Expr::Subscript(s) => {
                let ids = self.value(&s.value, names)?;
                if ids.len() == 2
                    && let Some(i) = literal(&s.slice)
                {
                    if i == 0.into() {
                        return Ok(ids[0]);
                    }
                    if i == 1.into() {
                        return Ok(ids[1]);
                    }
                }
                return Err(Unsupported("Invalid tuple index".into()));
            }
            _ => return Err(Unsupported("Expected an integer expression".into())),
        };
        Ok(self.push(op))
    }

    fn predicate(&mut self, e: &Expr, names: &Names) -> Result<Condition> {
        match e {
            Expr::BoolOp(b) => {
                let cs = b
                    .values
                    .iter()
                    .map(|v| self.predicate(v, names))
                    .collect::<Result<Vec<_>>>()?;
                return Ok(match b.op {
                    BoolOp::And => Condition::All(cs),
                    BoolOp::Or => Condition::Any(cs),
                });
            }
            Expr::UnaryOp(u) if u.op == UnaryOp::Not => {
                return Ok(Condition::Not(Box::new(self.predicate(&u.operand, names)?)));
            }
            Expr::BooleanLiteral(b) => {
                return Ok(if b.value {
                    Condition::All(vec![])
                } else {
                    Condition::Any(vec![])
                });
            }
            Expr::Compare(_) => (),
            _ => {
                let id = self.integer(e, names)?;
                return Ok(Condition::Compare(
                    id,
                    Rel::Ne,
                    self.push(Op::Const(0.into())),
                ));
            }
        }
        let Expr::Compare(c) = e else {
            return Err(Unsupported("Expected comparison".into()));
        };
        let mut left = self.integer(&c.operands[0], names)?;
        let mut tests = vec![];
        for (op, rhs) in c.ops.iter().zip(&c.operands[1..]) {
            let rel = match op {
                CmpOp::Eq => Rel::Eq,
                CmpOp::NotEq => Rel::Ne,
                CmpOp::Lt => Rel::Lt,
                CmpOp::LtE => Rel::Le,
                CmpOp::Gt => Rel::Gt,
                CmpOp::GtE => Rel::Ge,
                _ => return Err(Unsupported("Unsupported comparison".into())),
            };
            // A call in a later operand would require a short-circuit path.
            let steps = self.path.steps.len();
            let right = self.integer(rhs, names)?;
            if !tests.is_empty() && self.path.steps.len() != steps {
                return Err(Unsupported("Short-circuit call in comparison".into()));
            }
            tests.push(Condition::Compare(left, rel, right));
            left = right;
        }
        Ok(if tests.len() == 1 {
            tests.pop().unwrap()
        } else {
            Condition::All(tests)
        })
    }

    fn clause(&mut self, c: &Clause, names: &Names) -> Result<Condition> {
        let expr =
            parse_expression(c.text).map_err(|e| Invalid(format!("Line {}: {e}", c.line)))?;
        if !matches!(
            expr.expr(),
            Expr::Compare(_) | Expr::BoolOp(_) | Expr::BooleanLiteral(_)
        ) && !matches!(expr.expr(),Expr::UnaryOp(u) if u.op==UnaryOp::Not)
        {
            return Err(Invalid(format!("Expected comparison at line {}", c.line)));
        }
        self.contract = true;
        let result = self.predicate(expr.expr(), names);
        self.contract = false;
        result
    }

    fn branch(&mut self, test: &Expr, names: &Names) -> Result<bool> {
        // A later call is only reached if every preceding operand permits it.
        if ruff_python_ast::helpers::any_over_expr(test, |e| matches!(e, Expr::Call(_))) {
            match test {
                Expr::BoolOp(b) => {
                    let is_and = b.op == BoolOp::And;
                    for value in &b.values {
                        if self.branch(value, names)? != is_and {
                            return Ok(!is_and);
                        }
                    }
                    return Ok(is_and);
                }
                Expr::UnaryOp(u) if u.op == UnaryOp::Not => {
                    return Ok(!self.branch(&u.operand, names)?);
                }
                _ => (),
            }
        }
        let condition = self.predicate(test, names)?;
        self.decide(test, condition)
    }

    fn decide(&mut self, test: &Expr, condition: Condition) -> Result<bool> {
        let index = self.path.guards.len();
        if index == self.choices.len() {
            if index >= 128 {
                return Err(Unsupported("Branch depth limit".into()));
            }
            let mut other = self.choices.clone();
            other.push(false);
            self.pending.push(other);
            self.choices.push(true);
        }
        let taken = self.choices[index];
        self.path.guards.push((condition, taken));
        self.path.steps.push(json!({"line":self.module.line(test),"condition":&self.module.source[test.range()],"taken":taken}));
        Ok(taken)
    }

    // Only straight-line, call-free arms are total in our arithmetic subset.
    // Calls, returns and nested control flow retain their own path obligations.
    fn join(&mut self, i: &ruff_python_ast::StmtIf, names: &mut Names) -> Result<bool> {
        if ruff_python_ast::helpers::any_over_expr(&i.test, |e| matches!(e, Expr::Call(_))) {
            return Ok(false);
        }
        let otherwise: &[Stmt] = match i.elif_else_clauses.as_slice() {
            [] => &[],
            [clause] if clause.test.is_none() => &clause.body,
            _ => return Ok(false),
        };
        if !i.body.iter().chain(otherwise).all(|stmt| {
            matches!(stmt,Stmt::Assign(a)
            if !ruff_python_ast::helpers::any_over_expr(&a.value, |e|matches!(e,Expr::Call(_))))
        }) {
            return Ok(false);
        }
        let test = self.predicate(&i.test, names)?;
        let mut yes = names.clone();
        let mut no = names.clone();
        self.block(&i.body, &mut yes)?;
        self.block(otherwise, &mut no)?;
        // Definite assignment: a name must be bound with the same shape on both arms.
        names.clear();
        for (name, then_ids) in yes {
            let Some(else_ids) = no.get(&name) else {
                continue;
            };
            if then_ids.len() != else_ids.len() {
                continue;
            }
            let merged = then_ids
                .into_iter()
                .zip(else_ids)
                .map(|(a, &b)| {
                    if a == b {
                        a
                    } else {
                        self.push(Op::Select(test.clone(), a, b))
                    }
                })
                .collect();
            names.insert(name, merged);
        }
        self.path.joins.push((self.path.steps.len(), test));
        self.path.steps.push(json!({"line":self.module.line(&*i.test),"condition":&self.module.source[i.test.range()]}));
        Ok(true)
    }

    fn block(&mut self, body: &[Stmt], names: &mut Names) -> Result<Option<(Vec<Id>, usize)>> {
        for stmt in body {
            let line = self.module.line(stmt);
            match stmt {
                Stmt::Assign(a) if a.targets.len() == 1 => {
                    let value = self.value(&a.value, names)?;
                    match &a.targets[0] {
                        Expr::Name(n) => {
                            names.insert(n.id.to_string(), value);
                        }
                        Expr::Tuple(t) if t.elts.len() == 2 && value.len() == 2 => {
                            for (item, id) in t.elts.iter().zip(value) {
                                let Expr::Name(n) = item else {
                                    return Err(Unsupported("Expected name".into()));
                                };
                                names.insert(n.id.to_string(), vec![id]);
                            }
                        }
                        _ => {
                            return Err(Unsupported(format!(
                                "Unsupported assignment at line {line}"
                            )));
                        }
                    }
                }
                Stmt::If(i) => {
                    if self.join(i, names)? {
                        continue;
                    }
                    let mut selected = None;
                    if self.branch(&i.test, names)? {
                        selected = Some(&i.body);
                    } else {
                        for clause in &i.elif_else_clauses {
                            if let Some(test) = &clause.test
                                && !self.branch(test, names)?
                            {
                                continue;
                            }
                            selected = Some(&clause.body);
                            break;
                        }
                    }
                    if let Some(block) = selected
                        && let Some(ret) = self.block(block, names)?
                    {
                        return Ok(Some(ret));
                    }
                }
                Stmt::Return(r) if r.value.is_some() => {
                    let result = self.value(r.value.as_ref().unwrap(), names)?;
                    self.path
                        .steps
                        .push(json!({"return":self.stack.last(),"line":line}));
                    return Ok(Some((result, line)));
                }
                _ => return Err(Unsupported(format!("Unsupported statement at line {line}"))),
            }
        }
        Ok(None)
    }

    fn invoke(&mut self, f: &Function, args: Vec<Id>, site: usize) -> Result<Vec<Id>> {
        let root = self.stack.is_empty();
        let name = f.def.name.to_string();
        self.used.insert(name.clone());
        self.stack.push(name.clone());
        let arguments: Vec<_> = f
            .def
            .parameters
            .args
            .iter()
            .zip(args)
            .map(|(a, id)| (a.name().to_string(), id))
            .collect();
        let mut inputs: Names = arguments
            .iter()
            .map(|(k, v)| (k.clone(), vec![*v]))
            .collect();
        // Prefix obligations were emitted by the run that created this fork.
        if self.path.guards.len() >= self.shared {
            for c in &f.pre {
                let condition = self.clause(c, &inputs)?;
                if root {
                    self.program.requires.push(c.text.into());
                    let Condition::All(pre) = &mut self.program.pre else {
                        unreachable!()
                    };
                    pre.push(condition);
                } else {
                    self.program.checks.push(Property {
                        path: self.path.clone(),
                        site,
                        outputs: vec![],
                        arguments: arguments.clone(),
                        kind: "requires",
                        function: name.clone(),
                        text: c.text.into(),
                        name: format!("{name}.requires.{}@{site}", c.line),
                        line: c.line,
                        condition,
                    });
                }
            }
        }
        let (outputs, line) = match self.block(&f.def.body, &mut inputs.clone())? {
            Some(ret) => ret,
            None => {
                let line = self.module.line(f.def.body.last().unwrap());
                self.program.checks.push(Property {
                    path: self.path.clone(),
                    site: line,
                    outputs: vec![],
                    arguments: arguments.clone(),
                    kind: "missing_return",
                    function: name.clone(),
                    text: "Missing return".into(),
                    name: format!("{name}.missing_return"),
                    line,
                    condition: Condition::Any(vec![]),
                });
                // Only reachable if the preceding missing-return check fails.
                (vec![0; f.arity], line)
            }
        };
        if outputs.len() != f.arity {
            return Err(Unsupported(format!("Return type mismatch at line {line}")));
        }
        inputs.insert("result".into(), outputs.clone());
        if self.path.guards.len() >= self.shared {
            // Behavior-only lowering still needs one output record per path.
            let marker = [Clause {
                key: "__return",
                text: "True",
                line,
            }];
            let post = if root && f.post.is_empty() {
                &marker[..]
            } else {
                &f.post
            };
            for c in post {
                let condition = self.clause(c, &inputs)?;
                let property = Property {
                    path: self.path.clone(),
                    site: line,
                    outputs: outputs.clone(),
                    arguments: arguments.clone(),
                    kind: "ensures",
                    function: name.clone(),
                    text: c.text.into(),
                    name: if root {
                        c.key.into()
                    } else {
                        format!("{name}.{}@{site}", c.key)
                    },
                    line: c.line,
                    condition,
                };
                if root {
                    self.program.properties.push(property);
                } else {
                    self.program.checks.push(property);
                }
            }
        }
        self.stack.pop();
        Ok(outputs)
    }
}

// Python binding is function-wide, even after a return or on an untaken arm.
fn check_bindings(body: &[Stmt], module: &Module) -> Result<()> {
    for stmt in body {
        match stmt {
            Stmt::Assign(a) => {
                for target in &a.targets {
                    let items = match target {
                        Expr::Tuple(t) => t.elts.as_slice(),
                        _ => std::slice::from_ref(target),
                    };
                    for item in items {
                        let Expr::Name(n) = item else {
                            return Err(Unsupported(format!(
                                "Unsupported assignment at line {}",
                                module.line(stmt)
                            )));
                        };
                        if module.functions.contains_key(n.id.as_str()) {
                            return Err(Unsupported(format!(
                                "Shadowed function {} at line {}",
                                n.id,
                                module.line(stmt)
                            )));
                        }
                    }
                }
            }
            Stmt::If(i) => {
                check_bindings(&i.body, module)?;
                for clause in &i.elif_else_clauses {
                    check_bindings(&clause.body, module)?;
                }
            }
            Stmt::Return(_) => (),
            _ => {
                return Err(Unsupported(format!(
                    "Unsupported statement at line {}",
                    module.line(stmt)
                )));
            }
        }
    }
    Ok(())
}

pub fn parse(source: &str, name: &str) -> Result<Program> {
    with_module(source, |module| module.lower(name).map(|(p, _)| p))?
}

// Keep the Ruff AST borrowed for the whole batch. Global validation must run
// before cache lookup, even for changes outside the selected call graph.
pub fn with_module<T>(source: &str, visit: impl FnOnce(&Module<'_>) -> T) -> Result<T> {
    let parsed = parse_module(source).map_err(|e| Unsupported(e.to_string()))?;
    let mut module = Module {
        source,
        functions: HashMap::new(),
    };
    for stmt in &parsed.syntax().body {
        let Stmt::FunctionDef(def) = stmt else {
            return Err(Unsupported(
                "Only module-level function definitions are supported".into(),
            ));
        };
        let key = def.name.as_str();
        let f = Function {
            def,
            arity: signature(def)?,
            pre: vec![],
            post: vec![],
        };
        if matches!(key, "tuple" | "int") || module.functions.insert(key, f).is_some() {
            return Err(Unsupported(format!("Ambiguous definition {key}")));
        }
    }
    for f in module.functions.values() {
        // Even unreachable expressions affect generator flags and local scope.
        // Check the whole body before path exploration or cache lookup.
        if ruff_python_ast::helpers::any_over_body(&f.def.body, |expr| {
            matches!(expr, Expr::Yield(_) | Expr::YieldFrom(_) | Expr::Named(_))
        }) {
            return Err(Unsupported(format!(
                "Yield or assignment expression in function {} at line {}",
                f.def.name,
                module.line(f.def)
            )));
        }
        check_bindings(&f.def.body, &module)?;
    }
    for token in parsed
        .tokens()
        .iter()
        .filter(|t| t.kind() == TokenKind::Comment)
    {
        if let Some(d) = source[token.range()].strip_prefix("#@") {
            module.directive(token, d)?;
        }
    }
    Ok(visit(&module))
}

impl Module<'_> {
    fn is_entry(f: &Function) -> bool {
        f.arity == 2
            && f.def
                .parameters
                .args
                .iter()
                .map(|a| a.name().as_str())
                .eq(["amount", "rate"])
    }

    pub(crate) fn answer_site(&self, name: &str) -> Option<(usize, usize, serde_json::Value)> {
        let f = self.functions.get(name)?;
        if !Self::is_entry(f) {
            return None;
        }
        Some((
            f.def.body[0].start().to_usize(),
            f.def.end().to_usize(),
            self.contracts(name)?,
        ))
    }

    pub(crate) fn has_postconditions(&self, name: &str) -> bool {
        self.functions.get(name).is_some_and(|f| !f.post.is_empty())
    }

    pub fn targets(&self) -> Vec<String> {
        let mut names: Vec<_> = self
            .functions
            .iter()
            .filter(|(_, f)| Self::is_entry(f))
            .map(|(name, _)| name.to_string())
            .collect();
        names.sort();
        names
    }

    pub fn contracts(&self, name: &str) -> Option<serde_json::Value> {
        let f = self.functions.get(name)?;
        let clauses = |items: &[Clause]| {
            items
                .iter()
                .map(|c| json!({"id":c.key,"line":c.line,"condition":c.text}))
                .collect::<Vec<_>>()
        };
        Some(json!({"line":self.line(f.def),"requires":clauses(&f.pre),"ensures":clauses(&f.post)}))
    }

    pub fn definition(&self, name: &str) -> Option<(&str, usize)> {
        let f = self.functions.get(name)?;
        Some((&self.source[f.def.range()], self.line(f.def)))
    }

    pub fn lower(&self, name: &str) -> Result<(Program, std::collections::BTreeSet<String>)> {
        self.lower_entry(name, true)
    }

    pub(crate) fn lower_entry(
        &self,
        name: &str,
        require_post: bool,
    ) -> Result<(Program, std::collections::BTreeSet<String>)> {
        let root = self
            .functions
            .get(name)
            .ok_or_else(|| Unsupported(format!("Missing function {name}")))?;
        if !Self::is_entry(root) {
            return Err(Unsupported(format!(
                "Expected def {name}(amount: int, rate: int) -> tuple[int, int]"
            )));
        }
        if require_post && root.post.is_empty() {
            return Err(Invalid("Missing ensures".into()));
        }
        let mut program = Program {
            ops: vec![],
            requires: vec![],
            pre: Condition::All(vec![]),
            properties: vec![],
            checks: vec![],
            line: self.line(root.def),
        };
        let mut used = std::collections::BTreeSet::new();
        let mut pending = vec![vec![]];
        let mut count = 0;
        while let Some(choices) = pending.pop() {
            count += 1;
            if count > 256 || program.ops.len() > 100000 {
                return Err(Unsupported("Path expansion limit".into()));
            }
            let mut run = Run {
                module: self,
                used: &mut used,
                program: &mut program,
                pending: &mut pending,
                shared: choices.len(),
                choices,
                path: Path::default(),
                stack: vec![],
                contract: false,
            };
            run.invoke(root, vec![0, 1], self.line(root.def))?;
        }
        Ok((program, used))
    }
}

/// One token in an executable statement changes per mutant. Never edit comments,
/// signatures, annotations or non-reachable module definitions.
pub(crate) fn mutations(
    source: &str,
    used: &std::collections::BTreeSet<String>,
) -> Vec<(std::ops::Range<usize>, String)> {
    let parsed = parse_module(source).expect("already parsed");
    let mut edits = vec![];
    for stmt in &parsed.syntax().body {
        let Stmt::FunctionDef(f) = stmt else { continue };
        if !used.contains(f.name.as_str()) {
            continue;
        }
        for t in parsed
            .tokens()
            .iter()
            .filter(|t| t.start() >= f.body[0].start() && t.end() <= f.end())
        {
            let old = &source[t.range()];
            let changed = match old {
                "and" => "or",
                "or" => "and",
                "not" => "",
                "<" => "<=",
                "<=" => "<",
                ">" => ">=",
                ">=" => ">",
                "==" => "!=",
                "!=" => "==",
                "+" => "-",
                "-" => "+",
                "*" => "+",
                _ if t.kind() == TokenKind::Int => {
                    if old == "1" {
                        "2"
                    } else {
                        "1"
                    }
                }
                _ => continue,
            };
            edits.push((t.start().to_usize()..t.end().to_usize(), changed.to_owned()));
        }
    }
    edits
}

// Contract variables are independent of the implementation, including result.
// Reserve slots beyond the two normally supplied by the payment frontend.
pub(crate) struct Spec {
    pub args: Vec<String>,
    pub arity: usize,
    pub ops: Vec<Op>,
    pub pre: Condition,
    pub post: std::collections::BTreeMap<String, Condition>,
}

impl Module<'_> {
    pub(crate) fn specs(&self) -> Result<std::collections::BTreeMap<String, Spec>> {
        self.functions
            .iter()
            .map(|(&name, f)| {
                let args: Vec<_> = f
                    .def
                    .parameters
                    .args
                    .iter()
                    .map(|p| p.name().to_string())
                    .collect();
                let mut names: Names = args
                    .iter()
                    .enumerate()
                    .map(|(i, n)| (n.clone(), vec![i]))
                    .collect();
                let reserved = (args.len() + f.arity).saturating_sub(2);
                let mut program = Program {
                    ops: (0..reserved).map(|_| Op::Const(0.into())).collect(),
                    requires: vec![],
                    pre: Condition::All(vec![]),
                    properties: vec![],
                    checks: vec![],
                    line: 0,
                };
                let mut run = Run {
                    module: self,
                    program: &mut program,
                    pending: &mut vec![],
                    choices: vec![],
                    shared: 0,
                    path: Path::default(),
                    stack: vec![],
                    used: &mut Default::default(),
                    contract: true,
                };
                let pre = Condition::All(
                    f.pre
                        .iter()
                        .map(|c| run.clause(c, &names))
                        .collect::<Result<_>>()?,
                );
                names.insert(
                    "result".into(),
                    (args.len()..args.len() + f.arity).collect(),
                );
                let post = f
                    .post
                    .iter()
                    .map(|c| Ok((c.key.to_owned(), run.clause(c, &names)?)))
                    .collect::<Result<_>>()?;
                Ok((
                    name.to_owned(),
                    Spec {
                        args,
                        arity: f.arity,
                        ops: program.ops.split_off(reserved),
                        pre,
                        post,
                    },
                ))
            })
            .collect()
    }
}
