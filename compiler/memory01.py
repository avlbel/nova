"""Generate typed, non-moving lanes. Only descriptors travel through the C ABI."""


def container_code(name, element, pool, lanes, store=False):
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
        extra = "uint32_t owner;"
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
    code += f"""
_Static_assert(NOVA_LIMIT({cell}) > 0 && NOVA_LIMIT({cell}) < SIZE_MAX &&
               NOVA_LIMIT({cell}) <= UINT32_MAX,
               "invalid data stack capacity");
static NStack lanes_{name}[{lanes}];
static inline {name} open_{name}(NStack *parent, {capacity}const char *site) {{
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


def store_methods(name, element):
    """The key is the slot. Ownership and generations are independent of keys."""
    return f"""
#ifndef NOVA_STORE_INLINE
#if defined(__GNUC__) || defined(__clang__)
#define NOVA_STORE_INLINE static inline __attribute__((always_inline))
#else
#define NOVA_STORE_INLINE static inline
#endif
#endif
NOVA_STORE_INLINE bool has_{name}(const {name} *s, NLink h) {{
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
