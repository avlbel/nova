"""Generate typed, non-moving lanes. Only descriptors travel through the C ABI."""


def container_code(name, element, pool, lanes):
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
    code += f"""
_Static_assert(NOVA_LIMIT({cell}) > 0 && NOVA_LIMIT({cell}) < SIZE_MAX &&
               NOVA_LIMIT({cell}) <= UINT32_MAX,
               "invalid data stack capacity");
static NStack lanes_{name}[{lanes}];
static inline {name} open_{name}(NStack *parent, const char *site) {{
    NOVA_STORAGE({cell}, {lanes}, NOVA_LIMIT({cell}))
    NStack *s = parent;
    if (!s) {{
        size_t i = 0;
        while (i < {lanes} && lanes_{name}[i].depth) ++i;
        check(i < {lanes}, "no free data stack", site);
        s = &lanes_{name}[i];
        reserve_stack(s, NOVA_BASE(i), NOVA_LIMIT({cell}), sizeof({cell}), site);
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
