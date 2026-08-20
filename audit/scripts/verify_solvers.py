import eth, json, time, re
AUTH="0x2c4c28ddbdac9c5e7055b4c863b72ea0149d8afe"
cur=json.load(open("solvers_events.json"))["current"]
hexre=re.compile(r"^0x[0-9a-fA-F]+$")
def isSolver(a):
    arg="0"*24+a[2:]
    for _ in range(10):
        r=eth.call(AUTH,"isSolver(address)",arg)
        if r and hexre.match(r) and len(r)>2: return int(r,16)==1
        time.sleep(1.2)
    return None
# sample first 10 + last 4 of the event-active set
sample = cur[:10] + cur[-4:]
res={}
for a in sample:
    res[a]=isSolver(a); time.sleep(0.7)
true_cnt=sum(1 for v in res.values() if v is True)
print(f"sampled {len(sample)} event-active; isSolver true={true_cnt}; false/none={len(sample)-true_cnt}")
for a,v in res.items(): print(f"  {a} -> isSolver={v}")
json.dump(res, open("solver_sample.json","w"), indent=1)
print("DONE")
