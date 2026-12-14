"""Count hidden cases that can distinguish three concrete semantic mistakes."""
from experiment import inputs
from oracle import model
from inspect import getsource

mutations = {
    "cancel_replacement": ("key if ticket in active else None", "key"),
    "execute_blocked": ("if needs[k] not in active", "if True"),
    "rebind_dependency": ("active.remove(live.pop(a))", """prior = live.pop(a)
                active.remove(prior)
                for child in order:
                    if needs[child] == prior:
                        needs[child] = i + 1"""),
}
cases = [(args, model(*args)) for args in inputs()]
for name, (old, new) in mutations.items():
    text = getsource(model)
    if text.count(old) != 1:
        raise ValueError(name)
    namespace = {}
    exec(text.replace(old, new), namespace)
    print(name, sum(namespace["model"](*args) != expected for args, expected in cases))
