"""Lower already checked Nova functions to textual LLVM IR (opaque pointers)."""

IR_TYPE = {"Bool": "i1", "Key": "i32", "Text": "ptr", "Unit": "void"}
RUNTIME = """declare void @nova_rt_init_io()
declare i32 @nova_rt_read_key()
declare ptr @nova_rt_key_name(i32)
declare void @nova_rt_print_line(ptr)
declare void @nova_rt_audit_line(ptr)"""

ENTRY = """define i32 @main() {
entry:
  call void @nova_rt_init_io()
  call void @nova.fn.main()
  ret i32 0
}"""


class Strings:
    def __init__(self):
        self.symbols = {}

    def reference(self, value):
        if value not in self.symbols:
            self.symbols[value] = f"@str.{len(self.symbols)}"
        return self.symbols[value]

    def declarations(self):
        for value, symbol in self.symbols.items():
            data = value.encode("utf-8") + b"\0"
            encoded = "".join(f"\\{byte:02X}" for byte in data)
            yield f'{symbol} = private unnamed_addr constant [{len(data)} x i8] c"{encoded}"'


def operands(fn, node, local, strings):
    result = {}
    for port, (kind, value) in fn.sources[node].items():
        if kind == "from":
            if value in fn.targets:
                # The graph checker proves that the read dominates the consumer.
                result[port] = "%read." + value[1:]
            else:
                result[port] = local[value]
        elif kind == "text":
            result[port] = strings.reference(value)
        elif kind == "param":
            result[port] = "%arg." + value
        else:
            result[port] = value   # Numeric key constant.
    return result


def emit_function(fn, strings):
    params = ", ".join(f"{IR_TYPE[t]} %arg.{k}" for k, t in fn.params.items())
    lines = [f"define internal {IR_TYPE[fn.result]} @nova.fn.{fn.name[1:]}({params}) {{",
             "entry:", f"  br label %node.{fn.entry[1:]}"]
    serial = 0
    for nid, edges in fn.targets.items():
        lines.append(f"node.{nid[1:]}:")
        local = {}
        for pure in fn.order:
            if pure in fn.targets or pure not in fn.needs[nid]:
                continue
            args = operands(fn, pure, local, strings)
            node = fn.nodes[pure]
            op = node["op"]
            if op == "value":
                local[pure] = args["value"]
                continue
            if op == "eq":
                insn = f'icmp eq i32 {args["left"]}, {args["right"]}'
            elif op == "key.name":
                insn = f'call ptr @nova_rt_key_name(i32 {args["key"]})'
            elif op == "call":
                formals, result, _ = fn.forms[pure]
                actual = ", ".join(f"{IR_TYPE[t]} {args[k]}" for k, t in formals.items())
                insn = f'call {IR_TYPE[result]} @nova.fn.{node["callee"][1:]}({actual})'
            else:
                raise ValueError(f"unsupported LLVM operation {op}")
            local[pure] = f"%v.{serial}"
            serial += 1
            lines.append(f"  {local[pure]} = {insn}")

        args = operands(fn, nid, local, strings)
        op = fn.nodes[nid]["op"]
        if op == "if":
            lines.append(f'  br i1 {args["condition"]}, label %node.{edges["then"][1:]}, '
                         f'label %node.{edges["else"][1:]}')
        elif op == "return":
            lines.append(f'  ret {IR_TYPE[fn.result]} {args["value"]}' if args else "  ret void")
        else:
            if op == "keyboard.read":
                lines.append(f"  %read.{nid[1:]} = call i32 @nova_rt_read_key()")
            elif op in ("console.print_line", "audit.print_line"):
                output = "nova_rt_print_line" if op == "console.print_line" else "nova_rt_audit_line"
                lines.append(f'  call void @{output}(ptr {args["text"]})')
            elif op != "jump":
                raise ValueError(f"unsupported LLVM operation {op}")
            lines.append(f'  br label %node.{edges["next"][1:]}')
    return "\n".join(lines + ["}"])


def emit_llvm(functions):
    strings = Strings()
    bodies = [emit_function(fn, strings) for fn in functions]
    return "\n\n".join([*strings.declarations(), RUNTIME, *bodies, ENTRY]) + "\n"
