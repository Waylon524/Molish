from hashlib import sha256
from math import gcd
from capacity_bound import capacity_checks, check_capacity_bound
from conservation import counter_disequality, preserving_rules
from count_bound import check_count_bound
from finite import Engine, cbor, make_state
from key_conflict import check_key_conflict
from member_count import OP as COUNT_MEMBERS, has_member_count, validate_member_count
from temporal_bindings import HISTORY_OPS
from unwritten import WriterIndex, writer_restrictions
from proof_chain import check_chain

TEMPORAL_QUERY = 10
TEMPORAL_RESULT = 11
AF_QUERY = 12
AF_CASE = 13
STORY = 14


def pack(kind, body):
    return cbor(["Molish", 1, 0, kind, body])


def dg(data):
    return sha256(data).digest()


TEMPORAL_QUERY_PREFIX = pack(TEMPORAL_QUERY, [])[:-1]


def decode_cbor(blob):
    pos=0
    def dec(depth=0):
        nonlocal pos
        if depth>64 or pos>=len(blob):raise ValueError("PARSE")
        h=blob[pos];pos+=1;m=h>>5;a=h&31;n=a
        if a>=24:
            w={24:1,25:2,26:4}.get(a)
            if w is None or pos+w>len(blob):raise ValueError("PARSE")
            n=int.from_bytes(blob[pos:pos+w],"big");pos+=w
            if n < {1:24,2:256,4:65536}[w]:raise ValueError("NON_CANONICAL")
        if m==0:return n
        if m==4:return [dec(depth+1) for _ in range(n)]
        if m not in (2,3) or pos+n>len(blob):raise ValueError("PARSE")
        b=blob[pos:pos+n];pos+=n
        return b if m==2 else b.decode("utf-8")
    a=dec()
    if pos!=len(blob):raise ValueError("ENVELOPE")
    return a

def parse(blob, kind):
    record = decode_cbor(blob)
    if not isinstance(record, list) or len(record) != 5 or record[:4] != ["Molish", 1, 0, kind]:
        raise ValueError("ENVELOPE")
    body = record[4]
    if kind == 0 and (not isinstance(body, list) or len(body) != 5 or
                      not isinstance(body[0], list) or len(body[0]) != 9):
        raise ValueError("invalid MolIR model")
    return body


def locked(key,level,ports=(),parts=(),version="1"):
    b=pack(3,["mol.test",key,version,level,list(ports),list(parts)])
    return ["mol.test",key,version,dg(b)],b

def assemble(blob,catalog,source_payloads=None):
    core,roots,expansions,sources,claims=parse(blob,0)
    ent={e[0]:e[1] for e in core[0][0]}
    dom={v[0]:v[1]+1 for v in core[0][1]}
    slots={i:[mode,dom.get(d,0)] for i,e,n,d,mode in core[0][2]}
    counters={i:[u,m] for i,e,u,b,m in core[3]}
    ev={row[0] for row in core[0][3]}
    rels={x[0]:x[1] for x in core[2]}
    sorts={x[0]:set(x[1]) for x in core[1]}
    rules={r[1] for r in core[8]}|{r[0] for module in core[0][4] for r in module[5]}
    active={};owners=set();seen={}
    def resolve(lock,ancestors=()):
        n,k,v,h=lock
        if h in ancestors:raise ValueError("CYCLE")
        raw=catalog.get(h)
        if raw is None:raise ValueError("MISSING_DEFINITION")
        if dg(raw)!=h:raise ValueError("DEFINITION_DIGEST")
        d=parse(raw,3)
        if d[:3]!=[n,k,v] or not 0<=d[3]<=6:raise ValueError("DEFINITION_IDENTITY")
        identity=(n,k,v)
        if identity in seen and seen[identity]!=h:raise ValueError("LOCK_CONFLICT")
        seen[identity]=h
        if len({a[0] for a in d[4]})!=len(d[4]) or len({a[0] for a in d[5]})!=len(d[5]):raise ValueError("DEFINITION_DUPLICATE")
        return d
    def add(root,path,e,lock,bindings,ancestor):
        key=(root,path)
        if key in active or e in owners:raise ValueError("DUPLICATE_INSTANCE")
        if e not in ent:raise ValueError("ENTITY")
        d=resolve(lock,ancestor)
        if len(bindings)!=len(d[4]) or sorted(x[0] for x in bindings)!=sorted(x[0] for x in d[4]):raise ValueError("PORTS")
        by_port=dict(bindings)
        found=({i:[kind] for i,kind in ent.items()},slots,counters)
        for pid,kind,shape in d[4]:
            if found[kind].get(by_port[pid])!=shape:raise ValueError("PORT_TYPE")
        active[key]=(e,d,ancestor+(lock[3],))
        owners.add(e)
    for e,lock,bind in roots:add(e,(),e,lock,bind,())
    for root,raw_path,e,bind in expansions:
        path=tuple(raw_path)
        if not path or (root,path[:-1]) not in active:raise ValueError("PARENT_NOT_SELECTED")
        _,d,ancestor=active[root,path[:-1]]
        lock=dict(d[5]).get(path[-1])
        if lock is None:raise ValueError("PART")
        add(root,path,e,lock,bind,ancestor)
    origins={s[0]:s[1] for s in sources}
    if len(origins)!=len(sources):raise ValueError("SOURCE_ID")
    for source in sources:
        content=source[6]
        if content!=[0] and (len(content)!=2 or content[0]!=1 or len(content[1])!=32):raise ValueError("CONTENT_LOCK")
        if source_payloads is not None and source[0] in source_payloads and content!=[0] and dg(source_payloads[source[0]])!=content[1]:raise ValueError("SOURCE_DIGEST")
    if len({x[0] for x in claims})!=len(claims):raise ValueError("CLAIM_ID")
    for _,sid,eid,(kind,x,*rest),stance in claims:
        if sid not in origins or eid not in ev or stance not in (0,1,2) or kind not in (0,1,2):raise ValueError("CLAIM")
        if kind==0 and x not in ent or kind==1 and x not in rules:raise ValueError("CLAIM_TARGET")
        if kind==2 and (x not in rels or len(rest[0])!=len(rels[x]) or any(y not in sorts[z] for z,y in zip(rels[x],rest[0]))):raise ValueError("CLAIM_TARGET")
    return core,active,origins

def detail(active,root,path):
    try:return active[root,tuple(path)][0]
    except KeyError:raise ValueError("DETAIL_NOT_SELECTED") from None

def model_package(core,roots=(),expanded=(),sources=(),claims=()):
    return pack(0,[core,list(roots),list(expanded),list(sources),list(claims)])
def make_query(m,target,forbid=()):
    return pack_state_query(dg(m), 0, target, list(forbid), [24, 512, 3000, 4096])


def pack_state_query(model_digest, quantifier, target, forbid, limits):
    return pack(1, [model_digest, quantifier, target, forbid, limits])


def verify_query(m, q):
    if q.startswith(TEMPORAL_QUERY_PREFIX):
        from author_temporal import verify_temporal_query
        return verify_temporal_query(m, q)
    model_id, quantifier, target, forbidden, limits = parse(q, 1)
    if model_id != dg(m):
        raise ValueError("QUERY_BINDING")
    core = parse(m, 0)[0]
    if any(guard[0] in HISTORY_OPS for guard in target[1]):
        raise ValueError("temporal condition in state query")
    if has_member_count(target):
        engine = Engine(core)
        for guard in target[1]:
            if guard[0] == COUNT_MEMBERS:
                validate_member_count(engine, target[0], guard)
    return [model_id, quantifier, target, forbidden, limits]


def make_result(m, q, start, events, target_binding=(), aggregate=0):
    return pack(2, [dg(m), dg(q), aggregate, int(aggregate == 0), 0 if aggregate == 0 else 4,
                    [[start, 0, [events, list(target_binding)]]]])


def result_case(m, q, r, wanted):
    question = verify_query(m, q)
    model_id, query_id, verdict, _, _, cases = parse(r, 2)
    if model_id != dg(m) or query_id != dg(q):
        raise ValueError("RESULT_BINDING")
    if any(not isinstance(case, list) or len(case) != 3 or case[1] not in (0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12) for case in cases):
        raise ValueError("RESULT_CASE_KIND")
    matches = [case for case in cases if dg(cbor(case[0])) == wanted]
    if len(matches) != 1:
        raise ValueError("NO_WITNESS")
    return question, verdict, matches[0]


def get_case(m,q,r,wanted):
    states, events, verdict, _ = replay_witness(m, q, r, wanted)
    return states, events, verdict

def replay_witness(m,q,r,wanted):
    if q.startswith(TEMPORAL_QUERY_PREFIX):
        from author_temporal import verify_temporal_case
        engine, kind, proof = verify_temporal_case(m, q, r, wanted)
        if kind != 0:
            raise ValueError("NO_WITNESS")
        states, events, verdict, binding = proof
        return [engine.biological(state) for state in states], events, verdict, binding
    qq, verdict, (start, kind, proof) = result_case(m, q, r, wanted)
    if kind != 0:
        raise ValueError("NO_WITNESS")
    events, goalbind = proof
    engine = Engine(parse(m, 0)[0])
    states = check_witness_steps(engine, make_state(start), events, goalbind, qq[2], qq[3])
    return states, events, verdict, goalbind

def check_witness_steps(engine, start, events, binding, target, forbid):
    if start not in engine.start:
        raise ValueError("INITIAL")
    states = [start]
    for rule, args, delta in events:
        if rule not in engine.rules:
            raise ValueError("TRACE")
        step = engine.step(states[-1], rule, args, forbid)
        if step is None or step[1] != delta:
            raise ValueError("TRACE")
        states.append(step[0])
    if not engine.binding_in_domain(target[0], binding) or not engine.guards(states[-1], target[1], binding):
        raise ValueError("GOAL")
    return states

def verify_closure(model, query, result, case_id):
    if query.startswith(TEMPORAL_QUERY_PREFIX):
        from author_temporal import verify_temporal_case
        _, kind, proof = verify_temporal_case(model, query, result, case_id)
        if kind != 1:
            raise ValueError("NO_CLOSURE")
        return proof
    query_body, _, (initial, kind, proof) = result_case(model, query, result, case_id)
    if kind != 1:
        raise ValueError("NO_CLOSURE")
    engine = Engine(parse(model, 0)[0])
    return check_closure_states(engine, make_state(initial), proof, query_body[2], query_body[3])

def check_closure_states(engine, start, proof, target, forbid, *, decode_state=make_state):
    states = [decode_state(state) for state in proof]
    members = set(states)
    if start not in engine.start or start not in members or states != sorted(members):
        raise ValueError("CLOSURE_STATES")
    binders, conditions = target
    for state in states:
        if not engine.valid(state):
            raise ValueError("CLOSURE_STATES")
        if any(engine.guards(state, conditions, binding) for binding in engine.domain_bindings(binders)):
            raise ValueError("CLOSURE_TARGET")
        if any(successor not in members for successor, _ in engine.edges(state, forbid)):
            raise ValueError("CLOSURE_EDGE")
    return states

def verify_unwritten(model, query, result, case_id):
    query_body, _, (initial, kind, index) = result_case(model, query, result, case_id)
    guards = query_body[2][1]
    if kind != 2 or type(index) is not int or not 0 <= index < len(guards):
        raise ValueError("UNWRITTEN_CONDITION")
    engine = Engine(parse(model, 0)[0])
    start = make_state(initial)
    if start not in engine.start:
        raise ValueError("INITIAL")
    guard = guards[index]
    if not WriterIndex(engine, query_body[3]).unwritten(guard) or engine.guards(start, [guard], ()):
        raise ValueError("UNWRITTEN_CONDITION")
    return index

def verify_chain(model, query, result, case_id):
    query_body, _, (initial, kind, proof) = result_case(model, query, result, case_id)
    if kind != 3:
        raise ValueError("NO_CHAIN")
    limits = query_body[4]
    if not isinstance(proof, list) or len(proof) > limits[2] or len(cbor([initial, kind, proof])) > limits[3]:
        raise ValueError("CHAIN_BUDGET")
    engine = Engine(parse(model, 0)[0])
    start = make_state(initial)
    if start not in engine.start:
        raise ValueError("INITIAL")
    return check_chain(WriterIndex(engine, query_body[3]), start, query_body[2][1], proof)

def verify_key_conflict(model, query, result, case_id):
    query_body, _, (initial, kind, proof) = result_case(model, query, result, case_id)
    if kind != 4:
        raise ValueError("NO_KEY_CONFLICT")
    max_initials, max_states, max_checks, max_bytes = query_body[4]
    if min(max_initials, max_states, max_checks) < 1 or len(cbor([initial, kind, proof])) > max_bytes:
        raise ValueError("KEY_CONFLICT_BUDGET")
    engine = Engine(parse(model, 0)[0])
    if make_state(initial) not in engine.start:
        raise ValueError("INITIAL")
    if query_body[3]:
        writer_restrictions(engine, query_body[3])
    return check_key_conflict(engine, query_body[2], proof)

def verify_conservation(model, query, result, case_id):
    query_body, _, (initial, kind, index) = result_case(model, query, result, case_id)
    guards = query_body[2][1]
    if kind != 5 or type(index) is not int or not 0 <= index < len(guards):
        raise ValueError("CONSERVATION_CONDITION")
    engine = Engine(parse(model, 0)[0])
    max_initials, max_states, max_checks, max_bytes = query_body[4]
    if (min(max_initials, max_states) < 1 or 1 + len(engine.rules) > max_checks
            or len(cbor([initial, kind, index])) > max_bytes):
        raise ValueError("CONSERVATION_BUDGET")
    start = make_state(initial)
    if start not in engine.start:
        raise ValueError("INITIAL")
    if query_body[3]:
        writer_restrictions(engine, query_body[3])
    guard = guards[index]
    if not counter_disequality(engine, guard):
        raise ValueError("CONSERVATION_CONDITION")
    left, right = guard[2:]
    if engine.expr(left, start) != engine.expr(right, start):
        raise ValueError("CONSERVATION_INITIAL_EQUALITY")
    rules = preserving_rules(engine, left, right)
    if rules is None:
        raise ValueError("CONSERVATION_RULE")
    return index, rules

def verify_extended_case(model, query, result, case_id):
    """Replay one arithmetic or population proof against the original state query."""
    question, _, (initial, kind, proof) = result_case(model, query, result, case_id)
    engine = Engine(parse(model, 0)[0])
    _, _, target, forbid, limits = question
    if kind == 12:
        from population_symmetry import check_population
        return check_population(engine, make_state(initial), target, forbid, proof, limits)
    if kind in (10, 11):
        from arithmetic_v2 import check_numeric
        return check_numeric(engine, initial, target, forbid, kind, proof, limits)
    raise ValueError("EXPECTED_NUMERIC_OR_POPULATION_PROOF")


def verify_derivation(model, query, result, case_id):
    """Recheck the entire premise DAG against the original model, case and goal."""
    from linear_proof import check_derivation
    question, _, (initial, kind, proof) = result_case(model, query, result, case_id)
    if kind != 9 or question[4][0] < 1:
        raise ValueError("NO_DERIVATION")
    engine = Engine(parse(model, 0)[0])
    writer_restrictions(engine, question[3])
    return check_derivation(engine, make_state(initial), question[2][1], proof, question[4])


def verify_count_bound(model, query, result, case_id):
    question, _, (initial, kind, proof) = result_case(model, query, result, case_id)
    if kind != 7:
        raise ValueError("NO_COUNT_BOUND")
    initials, states, checks, case_bytes = question[4]
    if min(initials, states, checks) < 1 or len(cbor([initial, kind, proof])) > case_bytes:
        raise ValueError("COUNT_BOUND_BUDGET")
    engine = Engine(parse(model, 0)[0])
    start = make_state(initial)
    if start not in engine.start:
        raise ValueError("INITIAL")
    index = WriterIndex(engine, question[3], signed=True)
    return check_count_bound(index, start, question[2][1], proof, checks)

def verify_capacity_bound(model, query, result, case_id):
    question, _, (initial, kind, proof) = result_case(model, query, result, case_id)
    if kind != 8:
        raise ValueError("NO_CAPACITY_BOUND")
    engine = Engine(parse(model, 0)[0])
    initials, states, checks, case_bytes = question[4]
    if (min(initials, states) < 1 or checks < capacity_checks(engine, proof)
            or len(cbor([initial, kind, proof])) > case_bytes):
        raise ValueError("CAPACITY_BOUND_BUDGET")
    start = make_state(initial)
    if start not in engine.start:
        raise ValueError("INITIAL")
    if question[3]:
        writer_restrictions(engine, question[3])
    return check_capacity_bound(engine, start, question[2][1], proof)

def applicable_claim_ids(core, claims, initial):
    slot_indices = {slot[0]: i for i, slot in enumerate(core[0][2])}
    applies = {eid: all(initial[0][slot_indices[slot]] == value for _, slot, value in scope)
               for eid, _, _, _, scope in core[0][3]}
    return [cid for cid, _, eid, _, _ in claims if applies[eid]]

def claim_ids(blob, initial):
    raw, _, _, _, claims = parse(blob, 0)
    return applicable_claim_ids(raw, claims, initial)
def submit(m,ai,catalog):
    base,source,new=parse(ai,7)
    if base!=dg(m):raise ValueError("BASE_BINDING")
    _,_,sources=assemble(new,catalog)
    if sources.get(source)!=2:raise ValueError("AI_ORIGIN")
    return dg(new)

def verify_view(m,q,result,view):
    md,qd,rd,case,assets,schedule=parse(view,4)
    if [md,qd,rd]!=list(map(dg,[m,q,result])):raise ValueError("VIEW_BINDING")
    states,events,status=get_case(m,q,result,case)
    entity_ids={x[0] for x in parse(m,0)[0][0][0]}
    if len({a[0] for a in assets})!=len(assets) or any(a[1] not in entity_ids or len(a[2])!=32 for a in assets):
        raise ValueError("VIEW_ASSET")
    if schedule!=[0] and (len(schedule)!=2 or schedule[0]!=1):raise ValueError("SCHEDULE")
    steps=schedule[1] if schedule[0]==1 else []
    if any(not 0<=i<len(states) for i,_ in steps) or any(i>=j or t>u for (i,t),(j,u) in zip(steps,steps[1:])):
        raise ValueError("SCHEDULE")
    return states,status

def snapshot(m,q,r,case,step):
    states,_,_=get_case(m,q,r,case)
    if not 0<=step<len(states):raise ValueError("STEP")
    c=parse(m,0)[0]
    return pack(5,[dg(m),dg(q),dg(r),case,step,c[6],states[step],claim_ids(m,states[0])])

def project(fine,fq,fr,coarse,cq,cert,*,target_binding=None):
    fb,cb,(slots,counters,facts),mapping=parse(cert,6)
    if fb[:3]!=list(map(dg,[fine,fq,fr])) or cb!=list(map(dg,[coarse,cq])):raise ValueError("PROJECTION_BINDING")
    fs,events,_=get_case(fine,fq,fr,fb[3])
    fe=Engine(parse(fine,0)[0])
    ce=Engine(parse(coarse,0)[0])
    qt=verify_query(coarse,cq)
    cs={x[0]:i for i,x in enumerate(ce.m[0][2])}
    ss={x[0]:i for i,x in enumerate(fe.m[0][2])}
    if [i for i,_ in slots]!=list(cs) or [i for i,_ in counters]!=list(ce.counter_id):raise ValueError("INCOMPLETE_MAP")
    cd={x[0]:(x[1],tuple(x[2])) for x in ce.m[0][1]}|{0:(0,(0,1))}
    fd={x[0]:(x[1],tuple(x[2])) for x in fe.m[0][1]}|{0:(0,(0,1))}
    for sid,fid in slots:
        if fid not in ss or cd[ce.m[0][2][cs[sid]][3]]!=fd[fe.m[0][2][ss[fid]][3]]:raise ValueError("MAP_TYPE")
    for sid,fid in counters:
        if fid not in fe.count or ce.count[sid][0]!=fe.count[fid][0]:raise ValueError("MAP_TYPE")
    fmp=[((a[0],tuple(a[1])),(b[0],tuple(b[1]))) for a,b in facts]
    if len({a for a,b in fmp})!=len(fmp) or len({b for a,b in fmp})!=len(fmp):raise ValueError("MAP_DUPLICATE")
    if any(a[0] not in fe.rels or b[0] not in ce.rels or fe.rels[a[0]][1]!=1 or ce.rels[b[0]][1]!=1 or not fe.typed(*a) or not ce.typed(*b) for a,b in fmp):raise ValueError("MAP_FACT_TYPE")
    def p(s):
        y=(tuple(s[0][ss[x]] for _,x in slots),
           tuple(sorted(b for a,b in fmp if a in s[1])),
           tuple(s[2][fe.counter_id[x]] for _,x in counters))
        if not ce.valid(y):raise ValueError("MAP_STATE")
        return y
    c=p(fs[0])
    if c not in ce.start:raise ValueError("COARSE_INITIAL")
    out=[]
    actions={(r,tuple(b)):act for r,b,act in mapping}
    if len(actions)!=len(mapping):raise ValueError("DUPLICATE_MAP_EVENT")
    for i,(r,b,_) in enumerate(events):
        t=p(fs[i+1])
        if (r,tuple(b)) not in actions:raise ValueError("UNMAPPED_EVENT")
        act=actions[r,tuple(b)]
        if act==[0]:
            if c!=t:raise ValueError("HIDDEN_CHANGE")
            continue
        _,r0,b0=act
        nxt=ce.step(c,r0,b0,qt[3])
        if nxt is None or nxt[0]!=t:raise ValueError("COARSE_STEP")
        c=t;out.append([r0,b0,nxt[1]])
    if target_binding is None:
        b=next((b for b in ce.domain_bindings(qt[2][0]) if ce.guards(c,qt[2][1],b)),None)
    else:
        b = target_binding
        if not ce.binding_in_domain(qt[2][0], b) or not ce.guards(c, qt[2][1], b):
            raise ValueError("COARSE_GOAL")
    if b is None:raise ValueError("COARSE_GOAL")
    return c,out,b

def eligibility(m,request):
    md,adapter,time,species,events=parse(request,8)
    if md!=dg(m):raise ValueError("ADAPTER_BINDING")
    if adapter not in (0,1) or not species or not events:raise ValueError("ADAPTER_RECORD")
    base=parse(m,0)[0]
    kinds={z[0]:z[1] for z in base[0][0]}
    eng=Engine(base)
    measures={};errors=set()
    for sid,entity,comp,unit,a in species:
        if sid in measures or entity not in kinds or kinds.get(comp)!=1:raise ValueError("SPECIES")
        measures[sid]=unit
        if a==[0]:errors.add(1)
        elif len(a)!=3 or a[0]!=1 or a[2]==0 or gcd(a[1],a[2])!=1:raise ValueError("AMOUNT")
    for rule,b,stoich,law,guard in events:
        if rule not in eng.rules or tuple(b) not in eng.domain_bindings(eng.rules[rule][0]):raise ValueError("EVENT")
        units=set()
        for sid,di,count in stoich:
            if sid not in measures or di not in (0,1) or count<=0:raise ValueError("STOICH")
            units.add(measures[sid])
        if law==[0]:errors.add(0)
        elif len(law)!=4 or law[0]!=1 or len(law[3])!=32:raise ValueError("LAW")
        elif units!={law[1]} or law[2]!=time:errors.add(2)
        if guard==1:errors.add(3)
        elif guard!=0:raise ValueError("GUARD")
    return pack(9,[dg(m),dg(request),int(not errors),sorted(errors)])
