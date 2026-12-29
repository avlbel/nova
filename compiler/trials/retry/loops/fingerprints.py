"""Fingerprint all generated loads, recording which final states expose a changed expiry."""
from native_loop import generate, seeds, steps
from cards import digest
from truth import wallet
from array import array


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for group in ("probe","short","wide"):
        for b in range(6):
            src, dst = generate(group,b)
            result = array("Q")
            for s,n in seeds(group):
                result.extend(wallet(s % 1001,steps(s,n),b,"short"))
            diff = sum(a!=c for a,c in zip(result,array("Q",dst),strict=True))
            print(group,b,len(src),digest(src),len(dst),digest(dst),diff,flush=True)
