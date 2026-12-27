"""Keep the zero-trip test. Optionally share just the body, without restrict."""
from proof import Maps


class Early(Maps):
    shared = False

    def prepare(self, graphs):
        self.bodies = {}
        super().prepare(graphs)

    def emit_prefix(self, name, info):
        source, dest = info["source"], info["destination"]
        helper, check = info["helper"], info["check"]
        loop = f"""for (size_t i = 0; i < limit; ++i) {{
    dst[i] = fn_{helper}(src[i]);
}}"""
        if self.shared:
            symbol = "nova_map_" + name
            self.bodies[name] = f"""#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline))
#endif
static void {symbol}(size_t *src, size_t *dst, size_t limit) {{
{loop}
}}
"""
            loop = f"{symbol}(src, dst, limit);"
        return f"""size_t n = v_{source}->len;
if (n == 0) return 0;
size_t m = v_{dest}->len;
size_t *src = v_{source}->data, *dst = v_{dest}->data;
size_t limit = n < m ? n : m;
{loop}
if (limit < n) {{
    (void)fn_{helper}(src[limit]);
    (void)index_of(limit, m, "{check}");
}}
return n;"""

    def finish_function(self, k, params, ret, body, f):
        super().finish_function(k, params, ret, body, f)
        if k in self.bodies:
            self.done[k] = self.bodies[k] + self.done[k]


class Shared(Early):
    shared = True
