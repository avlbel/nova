"""Generate typed, non-moving lanes. Only descriptors travel through the C ABI."""


def container_code(name, element, pool, lanes, store=False, *, probe=False, compact_fields=None, limit_type=None, layout=None, offset=False):
    cell = f"Slot_{name}" if pool else element
    prefix = ""
    if pool:
        prefix = f"""
typedef struct {{
    {element} value;
    uint32_t generation, next;
    bool live;
}} {cell};
"""
    extra = "uint32_t owner, free_head;" if pool else ""
    init = "v.owner = fresh(site);" if pool else ""
    if store:
        cell = f"Slot_{name}"
        prefix = f"""
typedef struct {{
    {element} value;
    uint32_t generation;
    bool live;
}} {cell};
"""
        if compact_fields is not None:
            header = {"Local": "uint32_t f_id, generation;",
                      "Birth": "uint32_t f_id;", "Birth48": "uint32_t f_id;",
                      "Index": "uint32_t f_id;", "Dense": ""}[layout]
            prefix = f"""
typedef struct {{
    struct {{ {header} {compact_fields} }} value;
}} {cell};
"""
        extra = "uint32_t owner;" + (" size_t filled;" if layout == "Dense" else "")
        init = f"""v.owner = fresh(site);
    resize_frame(v.frame, capacity, site);
    v.len = capacity;
    memset(v.data, 0, capacity * sizeof({cell}));"""
    capacity = "size_t capacity, " if store else ""
    code = prefix + f"""
typedef struct {{
    NFrame frame;
    size_t len;
    {cell} *data;
    {extra}
}} {name};
"""
    if not lanes:
        return code
    limit = limit_type or cell
    code += f"""
_Static_assert(NOVA_LIMIT({limit}) > 0 && NOVA_LIMIT({limit}) < SIZE_MAX &&
               NOVA_LIMIT({limit}) <= UINT32_MAX,
               "invalid data stack capacity");
static NStack lanes_{name}[{lanes}];
"""
    # Real opens and dry runs must share one backing array in static builds.
    reserve = f"reserve_stack(s, NOVA_BASE(i), NOVA_LIMIT({limit}), sizeof({cell}), site);"
    if offset:
        reserve = """#if defined(__linux__) && !defined(NOVA_STATIC_STACKS)
    if (!s->data) {
        size_t count = NOVA_LIMIT(int32_t), pad = (i % 64) * 16;
        if (count > SIZE_MAX / sizeof(int32_t) - pad) pad = 0;
        reserve_stack(s, NULL, count + pad, sizeof(int32_t), site);
        s->data = (int32_t *)s->data + pad;
        s->capacity = count;
    }
#else
    """ + reserve + """
#endif"""
    code += f"""
static inline NStack *at_{name}(size_t i, const char *site) {{
    NOVA_STORAGE({cell}, {lanes}, NOVA_LIMIT({limit}))
    NStack *s = &lanes_{name}[i];
    {reserve}
    return s;
}}
static inline NStack *root_{name}(size_t *next, const char *site) {{
    size_t i = *next;
    while (i < {lanes} && lanes_{name}[i].depth) ++i;
    check(i < {lanes}, "no free data stack", site);
    *next = i + 1;
    return at_{name}(i, site);
}}
"""
    if probe:
        # A lower bound, never a count of all idle lanes. Releasing a frame
        # can only increase availability. Every real open invalidates it.
        code += f"""
static size_t ready_{name};
static void ensure_{name}(size_t need, const char *const *sites) {{
    size_t next = 0;
    for (size_t j = 0; j < need; ++j)
        root_{name}(&next, sites[j]);
    ready_{name} = need;
}}
"""
    invalidate = f"ready_{name} = 0;" if probe else ""
    code += f"""
static inline {name} open_{name}(NStack *parent, {capacity}const char *site) {{
    {invalidate}
    NStack *s = parent;
    if (!s) {{
        size_t next = 0;
        s = root_{name}(&next, site);
    }}
    {name} v = {{0}};
    v.frame = enter_frame(s);
    v.data = ({cell} *)s->data + v.frame.mark;
    {init}
    return v;
}}
"""
    return code


def pool_methods(name, element):
    # Slot numbers in the free list are one-based. Zero means no free slot.
    return f"""
static inline bool has_{name}({name} *p, NLink h) {{
    return h.owner == p->owner && h.slot < p->len &&
           p->data[h.slot].live && p->data[h.slot].generation == h.generation;
}}
static inline NLink insert_{name}({name} *p, {element} value, const char *site) {{
    size_t i;
    if (p->free_head) {{
        i = p->free_head - 1;
        p->free_head = p->data[i].next;
    }} else {{
        i = p->len;
        resize_frame(p->frame, i + 1, site);
        p->len++;
        p->data[i].generation = 0;
    }}
    p->data[i].live = true;
    p->data[i].value = value;
    return (NLink){{p->owner, (uint32_t)i, ++p->data[i].generation}};
}}
static inline bool remove_{name}({name} *p, NLink h) {{
    if (!has_{name}(p, h)) return false;
    p->data[h.slot].live = false;
    if (h.generation < UINT32_MAX) {{
        p->data[h.slot].next = p->free_head;
        p->free_head = h.slot + 1;
    }}
    return true;
}}
"""


def store_methods(name, element, fields=None, layout=None, packed=()):
    """The key is the slot. Ownership and generations are independent of keys."""
    inline = """
#ifndef NOVA_STORE_INLINE
#if defined(__GNUC__) || defined(__clang__)
#define NOVA_STORE_INLINE static inline __attribute__((always_inline))
#else
#define NOVA_STORE_INLINE static inline
#endif
#endif
"""
    if layout in ("Dense", "Index"):
        return inline + index_methods(name, element, fields, layout == "Dense")
    if fields is not None:
        return inline + compact_methods(name, element, fields, layout, packed)
    return inline + f"""NOVA_STORE_INLINE bool has_{name}(const {name} *s, NLink h) {{
    return h.owner == s->owner && h.slot < s->len &&
           s->data[h.slot].live && s->data[h.slot].generation == h.generation;
}}
NOVA_STORE_INLINE NLink find_{name}(const {name} *s, size_t k, const char *site) {{
    check(k < s->len, "store key out of range", site);
    const Slot_{name} *slot = &s->data[k];
    if (!slot->live) return (NLink){{0}};
    return (NLink){{s->owner, (uint32_t)k, slot->generation}};
}}
NOVA_STORE_INLINE NLink create_{name}({name} *s, {element} value, const char *site) {{
    size_t k = value.f_key;
    check(k < s->len, "store key out of range", site);
    Slot_{name} *slot = &s->data[k];
    check(!slot->live, "occupied store key", site);
    check(slot->generation < UINT32_MAX, "store generation exhausted", site);
    slot->value = value;
    slot->live = true;
    return (NLink){{s->owner, (uint32_t)k, ++slot->generation}};
}}
NOVA_STORE_INLINE bool delete_{name}({name} *s, NLink h) {{
    if (!has_{name}(s, h)) return false;
    s->data[h.slot].live = false;
    return true;
}}
"""


def write_link(dest, field, src):
    # src is a materialized temporary, or the none literal.
    return (f"{dest}.tag_{field}=({src}).generation;"
            f"{dest}.key_{field}=(uint16_t)({src}).slot;")


def compact_methods(name, element, fields, layout="Local", packed=()):
    birth = layout in ("Birth", "Birth48")
    version = "f_id" if birth else "generation"
    create = "slot->value.f_id" if birth else "++slot->value.generation"
    check_generation = "" if birth else (
        'check(slot->value.generation < UINT32_MAX, "store generation exhausted", site);')
    copy = load = ""
    for k in fields:
        if k in packed:
            copy += write_link("slot->value", k, f"value.f_{k}")
            load += f", .f_{k}=(NLocalLink){{slot->value.key_{k},slot->value.tag_{k}}}"
        else:
            copy += f"slot->value.f_{k} = value.f_{k};\n    "
            load += f", .f_{k}=slot->value.f_{k}"
    return f"""
NOVA_STORE_INLINE bool has_{name}(const {name} *s, NLocalLink h) {{
    return h.slot < s->len && s->data[h.slot].value.f_id != 0 &&
           s->data[h.slot].value.{version} == h.generation;
}}
NOVA_STORE_INLINE NLocalLink find_{name}(const {name} *s, size_t k, const char *site) {{
    check(k < s->len, "store key out of range", site);
    const Slot_{name} *slot = &s->data[k];
    if (!slot->value.f_id) return (NLocalLink){{0}};
    return (NLocalLink){{(uint32_t)k, slot->value.{version}}};
}}
NOVA_STORE_INLINE NLocalLink create_{name}({name} *s, {element} value, const char *site) {{
    size_t k = value.f_key;
    check(k < s->len, "store key out of range", site);
    Slot_{name} *slot = &s->data[k];
    check(!slot->value.f_id, "occupied store key", site);
    {check_generation}
    slot->value.f_id = (uint32_t)value.f_id;
    {copy}return (NLocalLink){{(uint32_t)k, {create}}};
}}
NOVA_STORE_INLINE bool delete_{name}({name} *s, NLocalLink h) {{
    if (!has_{name}(s, h)) return false;
    s->data[h.slot].value.f_id = 0;
    return true;
}}
NOVA_STORE_INLINE {element} snapshot_{name}(const {name} *s, NLocalLink h) {{
    const Slot_{name} *slot = &s->data[h.slot];
    return ({element}){{.f_key=h.slot, .f_id=slot->value.f_id{load}}};
}}
"""


def index_methods(name, element, fields, dense):
    # Only find/create can mint an index. No deletion, escape or slot reuse.
    # UINT32_MAX cannot be a key, even when capacity == UINT32_MAX.
    copy = "".join(f"slot->value.f_{k} = value.f_{k};\n    " for k in fields)
    load = "".join(f", .f_{k}=slot->value.f_{k}" for k in fields)
    if dense:
        valid = "h.slot < s->filled"
        available = "k == s->filled"
        publish = "++s->filled;"
        ident = "(size_t)h.slot + 1"
    else:
        valid = "h.slot < s->len && s->data[h.slot].value.f_id != 0"
        available = "!slot->value.f_id"
        publish = "slot->value.f_id = (uint32_t)value.f_id;"
        ident = "slot->value.f_id"
    return f"""
NOVA_STORE_INLINE bool has_{name}(const {name} *s, NIndex h) {{
    return {valid};
}}
NOVA_STORE_INLINE NIndex find_{name}(const {name} *s, size_t k, const char *site) {{
    check(k < s->len, "store key out of range", site);
    NIndex h = {{(uint32_t)k}};
    return has_{name}(s, h) ? h : (NIndex){{UINT32_MAX}};
}}
NOVA_STORE_INLINE NIndex create_{name}({name} *s, {element} value, const char *site) {{
    size_t k = value.f_key;
    check(k < s->len, "store key out of range", site);
    Slot_{name} *slot = &s->data[k];
    check({available}, "occupied store key", site);
    {copy}{publish}
    return (NIndex){{(uint32_t)k}};
}}
NOVA_STORE_INLINE {element} snapshot_{name}(const {name} *s, NIndex h) {{
    const Slot_{name} *slot = &s->data[h.slot];
    return ({element}){{.f_key=h.slot, .f_id={ident}{load}}};
}}
"""
