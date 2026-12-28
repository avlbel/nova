"""Small score controls. No participant histories or external processes."""
from fractions import Fraction
from cases import TASKS, assignments, canonical
from controls import key
import cost
from judge import generate
import score
import terminal


def simulated(task,setup,first,final):
    rows = []
    requests = [["card"],["read","2","3"],["read","3","4"],["find","missing"],["card"],
                ["first",first],["final",final]]
    for i,cmd in enumerate(requests):
        reply = terminal.response(task,setup,rows,cmd,lambda s:generate(task,s)[1])
        rows.append(dict(args=cmd,task=task,text=reply,start_ns=3*i,end_ns=3*i+1))
    return rows


def check():
    declined = [dict(args=["read"],text=terminal.DENIED)]
    assert terminal.allowed(declined,["card"])
    assert not terminal.allowed(declined,["read"])
    assert not terminal.allowed(declined,["first","x"])
    seats = assignments()
    companion, = [k for k in seats if seats[k]["pair"]==seats["s00"]["pair"] and k!="s00"]
    score.roster(set(seats),set())
    for missing in (set(),{"r00"},{"r00","r"+companion[1:]}):
        try:
            score.roster(set(seats)|missing,{"s00"})
        except AssertionError:
            assert len(missing)<2
        else:
            assert len(missing)==2
    for seat,setup in seats.items():
        history = []
        p = setup["pair"]
        for task in setup["order"]:
            answer = key(task,p)
            for first,last in ((answer,"same"),("wrong",answer),(answer,"wrong")):
                log = simulated(task,setup,first,last)
                fixes = score.edited(task,p,log)
                assert list(fixes)==["first","final"]
                assert fixes["first"]==(canonical(task,p) if first==answer else None)
                assert fixes["final"]==(None if last=="wrong" else canonical(task,p))
                metrics = cost.charge(log,12,len)
                assert metrics["position_tokens"]>0 if setup["positions"] else metrics["position_tokens"]==0
                assert metrics["denied"]==1 and metrics["submissions"]==2
                assert metrics["lines"]==4 and metrics["repeat_lines"]==1
                assert metrics["first_commands"]==6 and metrics["service_ns"]==7 and metrics["elapsed_ns"]==18
                assert metrics["charged"]==metrics["first_charged"]+metrics["final_tokens"]
                assert bool(metrics["resent"])==(last!="same")
            history.extend(log)
        assert [len(rows) for _,rows in score.partition(setup,history)]==[7,7]
        assert [len(rows) for _,rows in score.partition(setup,history[:6])]==[6,0]
    rows = [dict(positions=f,task=t,program=0,first=int(t=="S"),final=1,preparation=10,
                 total=90-5*f,charged=100-5*f) for t in TASKS for f in (0,1)]
    runtime = {("digits","S",0):(1.10,32768),("digits","T",0):(1.10,32769)}
    a,b = [cost.arm(rows,f,"digits",1.10,runtime) for f in (0,1)]
    assert a["wins"]==b["wins"]==1 and a["shared"]==190 and a["price"]==200
    assert cost.compare(a,b)==(Fraction(1,20),"yes")
    assert cost.compare(a,dict(b,first=0))[1]=="no"
    assert cost.compare(a,cost.arm(rows,1,"digits",1.09,runtime))==(None,"n/a")
    print("verified forms, transcript accounting and inclusive thresholds")


if __name__=="__main__":
    check()
