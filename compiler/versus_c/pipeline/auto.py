"""Specialize the two uses of a fully written field only under the length guard."""

from ranges01 import Unknown
from versus_c.call_range.width import bound
from versus_c.pipeline.join import recognize
from versus_c.pipeline.partition import SplitCompiler
from versus_c.pipeline.reuse import Reuse, projection_arg


class Auto(Reuse):
    def checked_function(self, k, params, ret, body):
        original = SplitCompiler.checked_function(self, k, params, ret, body)
        try:
            _, first, second, store, total = recognize(original, body, require_calls=False)
        except Unknown:
            return original
        record, fields = store.args[1].args
        field, value = fields[0]
        if not total or self.records[record][field] != "usize":
            return self.join(original, k, params, body)
        interval = original.intervals.get(id(value))
        if interval is None or interval[0] == interval[1]:
            return original
        facts = {}
        for row in (first, second):
            arg = projection_arg(row)
            target = row.args[1].args[0].args[0]
            if (
                arg.args[1] != field
                or target not in self.fns
                or not bound(self.fns[target], interval)
            ):
                return original
            facts[id(arg)] = interval

        # Use the known range only for these exact projections. The original
        # statements above have already passed type and effect checking.
        specialized = self.function(self, k, params, ret)
        specialized.intervals.update(facts)
        specialized.block(body, set())
        result = self.join(specialized, k, params, body, fallback=original)
        if k not in self.plans:
            return original
        self.plans[k]["inferred"] = interval
        return result
