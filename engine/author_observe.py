"""Read selected author-level facts from an already replayed, verified witness."""


def prepare_observation(model, names, *, has_occupancy):
    """Resolve selectors once and return a reader for each successful initial case."""
    relations = set(model.dynamic_keys)
    if has_occupancy:
        relations.add("bound")
    kinds = {"relation": relations, "state": model.slots, "field": model.fields, "counter": model.counters}
    owners = {identity: name for name, (identity, _) in model.entities.items()}
    selected = {}
    for requested in names:
        prefix, separator, name = requested.rpartition(":")
        matches = [kind for kind, table in kinds.items() if name in table]
        if not matches or separator and prefix not in matches:
            raise ValueError(f"unknown observable {requested}; choose bound, a dynamic relation, state or counter")
        if len(matches) > 1 and not separator:
            choices = " or ".join(f"{kind}:{name}" for kind in matches)
            raise ValueError(f"ambiguous observable {name}; use {choices}")
        kind = prefix if separator else matches[0]
        label = f"{kind}:{name}" if len(matches) > 1 else name
        metadata = {"kind": kind}
        members = ()
        if kind == "state":
            metadata["owner"] = model.slots[name][1]
        elif kind == "field":
            group = model.fields[name].group
            metadata["group"] = group
            members = model.groups[group][2]
        elif kind == "counter":
            counter = model.counters[name]
            metadata.update(owner=owners[counter.owner], unit=counter.unit)
        selected[label] = (kind, name, metadata, members)
    if not selected:
        raise ValueError("select at least one observable")
    labels = sorted(selected)

    def read(frame):
        values = {}
        for label in labels:
            kind, name, _, members = selected[label]
            if kind == "relation":
                tuples = frame["contacts"].items() if name == "bound" else frame["relations"][name]
                values[label] = {tuple(args): True for args in tuples}
            elif kind == "field":
                values[label] = {(owner,): frame["states"][f"{name}({owner})"] for owner in members}
            else:
                table = "states" if kind == "state" else "counts"
                values[label] = {(): frame[table][name]}
        return values

    def observe(row):
        frames, events = row["frames"], row["events"]
        if row["verdict"] != "YES" or len(frames) != len(events) + 1:
            raise ValueError("observations require a complete replayed witness")
        previous = read(frames[0])
        initial = {}
        for label, values in previous.items():
            kind, _, metadata, _ = selected[label]
            if kind == "relation":
                initial[label] = dict(metadata, tuples=[list(args) for args in sorted(values)])
            elif kind == "field":
                initial[label] = dict(metadata, values={owner: value for (owner,), value in values.items()})
            else:
                initial[label] = dict(metadata, value=values[()])

        steps = []
        for step, event in enumerate(events, 1):
            current = read(frames[step])
            changes = []
            for label in labels:
                before, after = previous[label], current[label]
                # Only relation tuples may be absent. Their truth defaults to false.
                for args in sorted(before.keys() | after.keys()):
                    old, new = before.get(args, False), after.get(args, False)
                    if old != new:
                        change = {"name": label, "before": old, "after": new}
                        if args:
                            change["arguments"] = list(args)
                        changes.append(change)
            if changes:
                rule = event["rule"]
                entry = {"step": step, "rule": rule, "changes": changes}
                if event["binding"]:
                    entry["binding"] = dict(zip(model.rule_parameters[rule], event["binding"]))
                steps.append(entry)
            previous = current
        return {"selectors": list(labels), "initial": initial, "steps": steps}

    return observe
