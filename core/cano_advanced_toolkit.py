"""Ten bounded deterministic tools. No network, code execution or production writes.

Inputs are explicit caller-supplied observations, not certified facts. The
tools do not train a model, apply repairs, or change system permissions.
"""
from collections import deque
from fractions import Fraction
import re

MAX_ITEMS = 1000
MAX_INT = 10**9
IDENT = re.compile(r"[A-Za-z0-9_.-]{1,80}")


def _integer(value, lower=-MAX_INT, upper=MAX_INT):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Integer outside supported bounds")
    return value


def _label(value):
    if type(value) is not str or not value.strip() or len(value) > 512:
        raise ValueError("Expected bounded nonempty text")
    return value


def _ident(value):
    if type(value) is not str or not IDENT.fullmatch(value):
        raise ValueError("Invalid identifier")
    return value


def _items(values):
    if type(values) not in (list, tuple) or len(values) > MAX_ITEMS:
        raise ValueError("Expected bounded sequence")
    return values


def _rows(values, size):
    for row in _items(values):
        if type(row) not in (list, tuple) or len(row) != size:
            raise ValueError("Invalid record shape")
        yield row


def _mapping(values):
    if type(values) is not dict or len(values) > MAX_ITEMS:
        raise ValueError("Expected bounded mapping")
    return values


def solve_linear(a, b, c):
    """Solve integer-coefficient a*x+b=c exactly."""
    a, b, c = (_integer(v) for v in (a, b, c))
    if a == 0:
        return "all" if b == c else "none"
    return str(Fraction(c-b, a))


def synthesize(records):
    """Group claim/value observations by source; expose contradictions.

    Corroborated means multiple distinct supplied source IDs agree, not
    that their independence or truth has been established.
    """
    claims = {}
    seen = {}
    for claim, source, value in _rows(records, 3):
        claim, source, value = map(_label, (claim, source, value))
        key = (claim, source)
        if key in seen and seen[key] != value:
            raise ValueError("Conflicting values from the same source")
        seen[key] = value
        claims.setdefault(claim, {}).setdefault(value, set()).add(source)
    result = {}
    for claim, values in sorted(claims.items()):
        counts = list(values.values())
        status = ("conflict" if len(counts) > 1 else
                  "corroborated" if len(counts[0]) > 1 else "single_source")
        result[claim] = {"status": status,
                         "values": {v: sorted(s) for v,s in sorted(values.items())}}
    return result


def select_model(profiles, max_cost, min_accuracy):
    """Rank supplied measurements: correct/total, latency ms, cost units.

    Return the highest accuracy eligible ID, then lower cost and latency.
    No provider call or automatic model activation.
    """
    _integer(max_cost, 0)
    _integer(min_accuracy, 0, 100)
    eligible, seen = [], set()
    for name, correct, total, latency, cost in _rows(profiles, 5):
        _label(name)
        if name in seen:
            raise ValueError("Duplicate model ID")
        seen.add(name)
        _integer(total, 1)
        _integer(correct, 0, total)
        _integer(latency, 0)
        _integer(cost, 0)
        accuracy = Fraction(correct, total)
        if cost <= max_cost and accuracy * 100 >= min_accuracy:
            eligible.append((-accuracy, cost, latency, name))
    return min(eligible)[-1] if eligible else None


def simulate_cooling(initial, ambient, percent, steps):
    """Exact discrete relaxation: T[n+1]=T[n]+p*(ambient-T[n]).

    This is a toy lumped thermal model, not a physical CFD simulation.
    """
    t = Fraction(_integer(initial))
    ambient = _integer(ambient)
    p = Fraction(_integer(percent, 0, 100), 100)
    _integer(steps, 0, 100)
    values = [str(t)]
    for _ in range(steps):
        t += p * (ambient-t)
        values.append(str(t))
    return values


def diagnose(checks):
    """List failed, caller-supplied Boolean checks; take no repair action."""
    failed = []
    for name, ok in _mapping(checks).items():
        _label(name)
        if type(ok) is not bool:
            raise ValueError("Check result must be Boolean")
        if not ok:
            failed.append(name)
    return sorted(failed)


def optimize_integer(target, lower, upper):
    """Minimize (x-target)^2 over an integer interval analytically."""
    target, lower, upper = map(_integer, (target, lower, upper))
    if lower > upper:
        raise ValueError("Empty feasible interval")
    x = min(max(target, lower), upper)
    return x, (x-target)**2


def knowledge_path(edges, start, end):
    """Shortest directed graph path, not a proof of causal relationships."""
    _label(start)
    _label(end)
    graph = {}
    for a,b in _rows(edges, 2):
        _label(a)
        _label(b)
        graph.setdefault(a, set()).add(b)
    parent = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        if node == end:
            path = []
            while node is not None:
                path.append(node)
                node = parent[node]
            return path[::-1]
        for nxt in sorted(graph.get(node, ())):
            if nxt not in parent:
                parent[nxt] = node
                queue.append(nxt)
    return []


def plan_resources(tasks, cpu, memory):
    """Pack tasks in input order into sequential CPU/RAM-budget batches."""
    _integer(cpu, 1)
    _integer(memory, 1)
    batches, batch, seen = [], [], set()
    used_cpu = used_mem = 0
    for name, need_cpu, need_mem in _rows(tasks, 3):
        _label(name)
        if name in seen:
            raise ValueError("Duplicate task ID")
        seen.add(name)
        _integer(need_cpu, 1, cpu)
        _integer(need_mem, 1, memory)
        if used_cpu+need_cpu > cpu or used_mem+need_mem > memory:
            batches.append(batch)
            batch = []
            used_cpu = used_mem = 0
        batch.append(name)
        used_cpu += need_cpu
        used_mem += need_mem
    if batch:
        batches.append(batch)
    return batches


def rank_inventions(candidates):
    """Equal-weight sum of supplied feasibility, value and safety scores 0..5."""
    ranks, seen = [], set()
    for name, feasibility, value, safety in _rows(candidates, 4):
        _label(name)
        if name in seen:
            raise ValueError("Duplicate candidate ID")
        seen.add(name)
        score = sum(_integer(s, 0, 5) for s in (feasibility, value, safety))
        ranks.append((name, score))
    return sorted(ranks, key=lambda pair: (-pair[1], pair[0]))


def record_failure(previous, component, reason):
    """Return a new bounded failure-count mapping without modifying input."""
    key = _ident(component) + ":" + _ident(reason)
    result = {}
    for k,v in _mapping(previous).items():
        if type(k) is not str or k.count(":") != 1:
            raise ValueError("Invalid failure key")
        a,b = k.split(":")
        _ident(a)
        _ident(b)
        result[k] = _integer(v, 1)
    if key not in result and len(result) >= MAX_ITEMS:
        raise ValueError("Failure log full")
    result[key] = _integer(result.get(key, 0) + 1, 1)
    return result


def _interval(lo, hi):
    lo, hi = _integer(lo), _integer(hi)
    if lo > hi:
        raise ValueError("Reversed interval")
    return lo, hi


def audit_evidence_intervals(records):
    """Audit supplied closed integer intervals, not source truth or independence."""
    groups = {}
    for claim, source, unit, lo, hi in _rows(records, 5):
        claim, source, unit = map(_label, (claim, source, unit))
        interval = _interval(lo, hi)
        group = groups.setdefault(claim, (unit, {}))
        if unit != group[0]:
            raise ValueError("Inconsistent units; convert explicitly first")
        prior = group[1].get(source)
        if prior is not None and prior != interval:
            raise ValueError("Conflicting interval from same source")
        group[1][source] = interval
    result = {}
    for claim, (unit, sources) in sorted(groups.items()):
        lo = max(v[0] for v in sources.values())
        hi = min(v[1] for v in sources.values())
        result[claim] = {
            "unit": unit,
            "status": ("disjoint" if lo > hi else
                       "single_source" if len(sources) == 1 else "compatible"),
            "intersection": [lo, hi] if lo <= hi else None,
            "sources": [[source, *interval] for source, interval in sorted(sources.items())],
        }
    return result


def audit_hypotheses(observations, predictions):
    """Compare supplied closed intervals; never establish independent truth.

    Conflicting sources and missing predictions remain unresolved. A
    discriminating test is an unobserved case where two surviving hypotheses
    have disjoint predictions. No experiment is started or cause inferred.
    """
    evidence = audit_evidence_intervals(observations)
    units = {case: item["unit"] for case, item in evidence.items()}
    for case in units:
        _ident(case)
    hypotheses = {}
    for name, case, unit, lo, hi in _rows(predictions, 5):
        name, case, unit = _ident(name), _ident(case), _label(unit)
        bounds = _interval(lo, hi)
        if case in units and units[case] != unit:
            raise ValueError("Inconsistent prediction units")
        units[case] = unit
        cases = hypotheses.setdefault(name, {})
        if case in cases:
            raise ValueError("Duplicate hypothesis prediction")
        cases[case] = bounds
    if not 1 <= len(hypotheses) <= 32 or len(units) > 64:
        raise ValueError("Hypothesis audit exceeds bounds")
    results = {}
    for name, predictions_by_case in sorted(hypotheses.items()):
        overlap, contradicted, unresolved = [], [], []
        for case in sorted(units):
            item = evidence.get(case)
            predicted = predictions_by_case.get(case)
            if item is None or item["intersection"] is None or predicted is None:
                unresolved.append(case)
                continue
            lo, hi = item["intersection"]
            a, b = predicted
            (contradicted if b < lo or hi < a else overlap).append(case)
        status = ("contradicted" if contradicted else
                  "incomplete" if unresolved else "not_refuted")
        results[name] = {"status":status,"overlap":overlap,
                         "contradicted":contradicted,"unresolved":unresolved}
    survivors = [name for name in results if results[name]["status"] != "contradicted"]
    discriminating = []
    for case in sorted(set(units)-set(evidence)):
        pairs = []
        for i, name in enumerate(survivors):
            first = hypotheses[name].get(case)
            if first is None:
                continue
            for other in survivors[i+1:]:
                second = hypotheses[other].get(case)
                if second is not None and (first[1] < second[0] or second[1] < first[0]):
                    pairs.append([name, other])
        if pairs:
            discriminating.append({"case":case,"unit":units[case],"pairs":pairs})
    return {"hypotheses":results,
            "conflicting_cases":[case for case in sorted(evidence)
                                 if evidence[case]["intersection"] is None],
            "discriminating_tests":discriminating,"independently_verified":False}


def interval_difference(first, second):
    """Conservative difference for two closed same-unit intervals; no probability."""
    for value in (first, second):
        if type(value) not in (list, tuple) or len(value) != 2:
            raise ValueError("Expected interval pair")
    a, b = _interval(*first)
    c, d = _interval(*second)
    lo, hi = a-d, b-c
    return {"difference": [lo, hi],
            "relation": "above" if lo > 0 else "below" if hi < 0 else "overlap"}


def causal_hypothesis_path(edges, start, end):
    """Source-tagged shortest path in a supplied DAG; never infer causation."""
    start, end = map(_label, (start, end))
    links, graph, indegree = {}, {}, {}
    for a, b, source in _rows(edges, 3):
        a, b, source = map(_label, (a, b, source))
        links.setdefault((a, b), set()).add(source)
        indegree.setdefault(a, 0)
        indegree.setdefault(b, 0)
        neighbors = graph.setdefault(a, set())
        if b not in neighbors:
            neighbors.add(b)
            indegree[b] += 1
    queue = deque(node for node, degree in indegree.items() if degree == 0)
    visited = 0
    while queue:
        node = queue.popleft()
        visited += 1
        for nxt in graph.get(node, ()):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited != len(indegree):
        raise ValueError("Hypothesis graph contains a cycle")
    path = knowledge_path(list(links), start, end) if start != end else []
    return {
        "status": "hypothesis_path" if path else "no_path",
        "causation_verified": False,
        "path": path,
        "links": [[a, b, sorted(links[a, b])] for a, b in zip(path, path[1:])],
    }


def pareto_front(rows, max_cost, max_risk):
    """Return nondominated feasible alternatives: minimize cost/risk, maximize value.

    Equal objective vectors remain separate alternatives. No score or action
    is chosen for the caller; metrics are supplied, not certified.
    """
    _integer(max_cost, 0)
    _integer(max_risk, 0)
    feasible, seen = [], set()
    for name, cost, value, risk in _rows(rows, 4):
        _label(name)
        if name in seen:
            raise ValueError("Duplicate alternative")
        seen.add(name)
        cost, value, risk = (_integer(v, 0) for v in (cost, value, risk))
        if cost <= max_cost and risk <= max_risk:
            feasible.append((name, cost, value, risk))
    return sorted(name for name, cost, value, risk in feasible
                  if not any(c <= cost and v >= value and r <= risk
                             and (c < cost or v > value or r < risk)
                             for _, c, v, r in feasible))


def design_factorial_experiment(factors, repeats, seed):
    """Plan randomized complete blocks of a bounded two-level factorial design."""
    from itertools import product
    from random import Random
    repeats = _integer(repeats, 1, 10)
    seed = _integer(seed, 0)
    levels = {}
    for name, lo, hi in _rows(factors, 3):
        name = _label(name)
        lo, hi = _interval(lo, hi)
        if name in levels or lo == hi:
            raise ValueError("Repeated factor or identical levels")
        levels[name] = (lo, hi)
    if not 1 <= len(levels) <= 6:
        raise ValueError("Expected one to six factors")
    names = sorted(levels)
    combinations = list(product(*(levels[n] for n in names)))
    rng = Random(seed)
    result = []
    for block in range(1, repeats+1):
        order = combinations.copy()
        rng.shuffle(order)
        for values in order:
            result.append({"block":block, "run":len(result)+1,
                           "levels":dict(zip(names, values))})
    return result


def validate_affine_twin(training, holdout, tolerance):
    """Exact affine least squares and disjoint-condition holdout error audit.

    Input observations are supplied, not independently authenticated. The fit
    does not certify a physical system or constitute a general digital twin.
    """
    tolerance = _integer(tolerance, 0)
    def parse(rows):
        out = {}
        for name, x, y in _rows(rows, 3):
            name = _label(name)
            if name in out:
                raise ValueError("Repeated observation ID")
            out[name] = (_integer(x), _integer(y))
        if len(out) < 2:
            raise ValueError("At least two observations required")
        return out

    train, test = parse(training), parse(holdout)
    if train.keys() & test.keys() or {x for x,y in train.values()} & {x for x,y in test.values()}:
        raise ValueError("Training and holdout must be disjoint")
    n = len(train)
    sx = sum(x for x,y in train.values())
    sy = sum(y for x,y in train.values())
    sxx = sum(x*x for x,y in train.values())
    sxy = sum(x*y for x,y in train.values())
    denominator = n*sxx-sx*sx
    if not denominator:
        raise ValueError("Training conditions have no variation")
    slope = Fraction(n*sxy-sx*sy, denominator)
    intercept = (Fraction(sy)-slope*sx)/n
    results, errors = [], []
    for name,(x,y) in sorted(test.items()):
        prediction = slope*x+intercept
        residual = y-prediction
        results.append([name,str(prediction),str(residual)])
        errors.append(abs(residual))
    maximum = max(errors)
    return {"slope":str(slope),"intercept":str(intercept),
            "mae":str(sum(errors)/len(errors)), "max_abs_error":str(maximum),
            "within_tolerance":maximum <= tolerance, "holdout":results}


def plan_dependency_resources(rows, dependencies, cpu, memory, gpu):
    """Deterministic feasible wave plan, not execution or an optimal scheduler."""
    limits = (_integer(cpu, 1), _integer(memory, 1), _integer(gpu, 0))
    jobs, needs = {}, {}
    for name, duration, c, m, g in _rows(rows, 5):
        name = _label(name)
        if name in jobs:
            raise ValueError("Repeated job ID")
        jobs[name] = (_integer(duration, 1), _integer(c, 1, limits[0]),
                      _integer(m, 1, limits[1]), _integer(g, 0, limits[2]))
        needs[name] = set()
    for before, after in _rows(dependencies, 2):
        before, after = map(_label, (before, after))
        if before not in jobs or after not in jobs or before == after:
            raise ValueError("Invalid dependency")
        needs[after].add(before)
    remaining, completed = set(jobs), set()
    batches, elapsed = [], 0
    while remaining:
        ready = sorted(name for name in remaining if needs[name] <= completed)
        if not ready:
            raise ValueError("Dependency cycle")
        wave, used, duration = [], [0,0,0], 0
        for name in ready:
            t,*resources = jobs[name]
            if all(u+r <= cap for u,r,cap in zip(used, resources, limits)):
                wave.append(name)
                used = [u+r for u,r in zip(used,resources)]
                duration = max(duration,t)
        if not wave:
            raise ValueError("No feasible wave")
        batches.append({"jobs":wave,"duration":duration,"cpu":used[0],
                        "memory":used[1],"gpu":used[2]})
        elapsed += duration
        completed.update(wave)
        remaining.difference_update(wave)
    return {"estimated_duration":elapsed,"batches":batches}


def compare_model_measurements(cases, rows, max_cost, min_accuracy):
    """Rank supplied matched repeat observations, not authenticated model runs."""
    max_cost = _integer(max_cost, 0)
    min_accuracy = _integer(min_accuracy, 0, 100)
    names = [_label(c) for c in _items(cases)]
    if not 1 <= len(names) <= 50 or len(set(names)) != len(names):
        raise ValueError("Expected one to fifty distinct case IDs")
    expected = {(case, repeat) for case in names for repeat in (1, 2)}
    models = {}
    for model, case, repeat, correct, latency, cost in _rows(rows, 6):
        model, case = _label(model), _label(case)
        repeat = _integer(repeat, 1, 2)
        if (case, repeat) not in expected or type(correct) is not bool:
            raise ValueError("Unexpected case or result")
        observations = models.setdefault(model, {})
        if (case, repeat) in observations:
            raise ValueError("Repeated observation")
        observations[case, repeat] = (correct, _integer(latency, 0), _integer(cost, 0))
    if not models:
        raise ValueError("Expected model observations")
    result, eligible = {}, []
    for model, observations in sorted(models.items()):
        if observations.keys() != expected:
            raise ValueError("Incomplete matched observations")
        both = sum(observations[c,1][0] and observations[c,2][0] for c in names)
        cost = sum(item[2] for item in observations.values())
        latency = Fraction(sum(item[1] for item in observations.values()), len(expected))
        ok = cost <= max_cost and 100*both >= min_accuracy*len(names)
        result[model] = {"both_passed":both,"total_cases":len(names),
                         "total_cost":cost,"mean_latency_ms":str(latency),"eligible":ok}
        if ok:
            eligible.append((-both,cost,latency,model))
    return {"ranked":[item[-1] for item in sorted(eligible)],"models":result,
            "actual_calls":0,"measurements_verified":False}


def analyze_small_image(encoded):
    """Decode a small single-frame PNG/JPEG and measure luma locally.

    Only RGB or grayscale, no transparency, no semantic interpretation.
    Limits intentionally match the bounded JSON owner workspace.
    """
    import base64
    import binascii
    if type(encoded) is not str or not 1 <= len(encoded) <= 15000:
        raise ValueError("Invalid encoded image length")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid encoded image") from exc
    return analyze_image_bytes(raw)


def _decode_image_luma(raw):
    """Validate and decode one bounded image into detached grayscale bytes."""
    from io import BytesIO
    import warnings
    from PIL import Image
    if type(raw) is not bytes or not 1 <= len(raw) <= 1048576:
        raise ValueError("Invalid image byte length")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=["PNG","JPEG"]) as img:
                if (img.format not in {"PNG","JPEG"} or img.mode not in {"L","RGB"}
                        or not 1 <= img.width <= 512 or not 1 <= img.height <= 512
                        or getattr(img,"n_frames",1) != 1 or "transparency" in img.info):
                    raise ValueError("Unsupported image shape or mode")
                img.verify()
            with Image.open(BytesIO(raw), formats=["PNG","JPEG"]) as img:
                img.load()
                fmt, width, height = img.format, img.width, img.height
                luma = img.convert("L")
                pixels = luma.tobytes()
                luma.close()
    except (ValueError, OSError, SyntaxError,
            Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("Invalid or unsupported image") from exc
    return fmt, width, height, pixels


def analyze_image_bytes(raw):
    """Decode bounded image bytes and calculate the original brightness metrics."""
    fmt, width, height, pixels = _decode_image_luma(raw)
    histogram = [0]*256
    for value in pixels:
        histogram[value] += 1
    populated = [i for i,count in enumerate(histogram) if count]
    return {"format":fmt,"width":width,"height":height,
            "min_luma":min(populated),"max_luma":max(populated),
            "mean_luma":str(Fraction(sum(i*n for i,n in enumerate(histogram)),width*height)),
            "histogram":histogram,"semantic_recognition":False,"provider_calls":0}


def analyze_image_geometry(raw, threshold, polarity, min_area):
    """Measure thresholded four-connected pixel regions, not semantic objects.

    Bounding boxes are [left, top, right_exclusive, bottom_exclusive].
    Perimeter counts exposed unit pixel edges, including hole boundaries.
    Labels describe exactly filled rectangular bounding boxes only.
    """
    threshold = _integer(threshold, 0, 255)
    min_area = _integer(min_area, 1, 512*512)
    if type(polarity) is not str or polarity not in ("bright", "dark"):
        raise ValueError("Unknown foreground polarity")
    fmt, width, height, pixels = _decode_image_luma(raw)
    mask = bytearray(v >= threshold if polarity == "bright" else v < threshold
                     for v in pixels)
    foreground = sum(mask)
    regions = []
    discarded = 0
    # Keep the original foreground mask for edge counting; visitation is separate.
    remaining = mask[:]
    for root in range(len(mask)):
        if not remaining[root]:
            continue
        remaining[root] = 0
        queue = deque([root])
        x0 = x1 = root % width
        y0 = y1 = root // width
        area = perimeter = 0
        while queue:
            i = queue.popleft()
            x, y = i % width, i // width
            area += 1
            x0, x1 = min(x0,x), max(x1,x)
            y0, y1 = min(y0,y), max(y1,y)
            for xx, yy in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if not (0 <= xx < width and 0 <= yy < height):
                    perimeter += 1
                    continue
                neighbor = yy*width+xx
                if not mask[neighbor]:
                    perimeter += 1
                elif remaining[neighbor]:
                    remaining[neighbor] = 0
                    queue.append(neighbor)
        if area < min_area:
            discarded += area
            continue
        w, h = x1-x0+1, y1-y0+1
        shape = ("square" if w == h else "rectangle") if area == w*h else "irregular"
        regions.append({"area_px":area,"bbox":[x0,y0,x1+1,y1+1],
                        "perimeter_px":perimeter,"shape":shape})
    return {"format":fmt,"width":width,"height":height,"threshold":threshold,
            "polarity":polarity,"foreground_pixels":foreground,
            "discarded_pixels":discarded,"region_count":len(regions),
            "regions":regions,"semantic_recognition":False,"provider_calls":0}


def recognize_image_template(raw, templates, threshold, polarity, max_distance_pct, min_margin_pct):
    """Compare a bounded foreground silhouette against caller-labelled references.

    Crop away background and sample on a fixed 32x32 grid. Distance is the
    greater of mask disagreement and relative bounding-box aspect mismatch.
    This is not semantic, rotation-invariant, or general object recognition.
    """
    threshold = _integer(threshold, 0, 255)
    max_distance_pct = _integer(max_distance_pct, 0, 100)
    min_margin_pct = _integer(min_margin_pct, 1, 100)
    if type(polarity) is not str or polarity not in ("bright", "dark"):
        raise ValueError("Unknown foreground polarity")
    if type(templates) not in (list, tuple) or not 1 <= len(templates) <= 16:
        raise ValueError("Expected 1 to 16 labelled reference images")

    def signature(data):
        if type(data) is str:
            import base64
            import binascii
            if not 1 <= len(data) <= 15000:
                raise ValueError("Invalid encoded image length")
            try:
                data = base64.b64decode(data, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("Invalid encoded image") from exc
        _, width, height, pixels = _decode_image_luma(data)
        mask = bytearray(v >= threshold if polarity == "bright" else v < threshold
                         for v in pixels)
        left, top, right, bottom = width, height, -1, -1
        for i, active in enumerate(mask):
            if active:
                x, y = i % width, i // width
                left, top = min(left, x), min(top, y)
                right, bottom = max(right, x), max(bottom, y)
        if right < left:
            raise ValueError("No foreground to recognize")
        w, h = right-left+1, bottom-top+1
        grid = bytes(mask[(top+(2*y+1)*h//64)*width+left+(2*x+1)*w//64]
                     for y in range(32) for x in range(32))
        if not any(grid):
            raise ValueError("Foreground lost during bounded sampling")
        return grid, Fraction(w, h)

    target, aspect = signature(raw)
    scores = []
    seen = set()
    for label, data in _rows(templates, 2):
        label = _label(label)
        if label in seen:
            raise ValueError("Duplicate reference label")
        seen.add(label)
        grid, ratio = signature(data)
        pixel_error = Fraction(100*sum(a != b for a,b in zip(target,grid)),1024)
        aspect_error = 100*abs(aspect-ratio)/max(aspect,ratio)
        scores.append((max(pixel_error, aspect_error), label))
    scores.sort()
    best, label = scores[0]
    if best > max_distance_pct:
        status = "unknown"
    elif len(scores) > 1 and scores[1][0]-best < min_margin_pct:
        status = "ambiguous"
    else:
        status = "matched"
    return {"status":status, "label":label if status == "matched" else None,
            "distances":[[name,str(distance)] for distance,name in scores],
            "semantic_recognition":False,"provider_calls":0}


# Local event journal. Scope is bound by trusted callers; it is not a login
# mechanism or protection against someone with filesystem access.
class FailureJournal:
    """Store explicit failure events in a dedicated local SQLite database.

    Use a private directory and trusted scope, never a model-supplied path.
    Identical event IDs are idempotent per scope; conflicting reuse fails.
    """
    _APP_ID = 0x43414E46
    _MAX_EVENTS = 10000
    _SCHEMA_SQL = """CREATE TABLE failure_events(
                scope TEXT NOT NULL, event_id TEXT NOT NULL,
                component TEXT NOT NULL, reason TEXT NOT NULL,
                PRIMARY KEY(scope,event_id))"""

    def __init__(self, path, *, scope):
        import hashlib
        from pathlib import Path
        if type(scope) is not str or not scope.strip() or len(scope) > 128:
            raise ValueError("Trusted local scope required")
        self._path = Path(path).resolve()
        self._scope = hashlib.sha256(
            ("cano.failure.v1:"+scope).encode("utf-8")).hexdigest()
        with self._transaction(write=True, initialize=True):
            pass

    @staticmethod
    def _objects(db):
        return set(db.execute(
            "SELECT type,name FROM sqlite_master WHERE substr(name,1,7)<>'sqlite_'"))

    def _validate(self, db, initialize):
        app_id = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        objects = self._objects(db)
        if initialize and (app_id,version,objects)==(0,0,set()):
            db.execute(self._SCHEMA_SQL)
            db.execute("PRAGMA application_id=1128353350")
            db.execute("PRAGMA user_version=1")
        elif (app_id,version,objects)!=(self._APP_ID,1,{("table","failure_events")}):
            raise ValueError("Not a CANO failure journal")
        stored = db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='failure_events'"
        ).fetchone()
        if stored != (self._SCHEMA_SQL,):
            raise ValueError("Unexpected failure journal schema")

    def _transaction(self, *, write, initialize=False):
        from contextlib import contextmanager, closing
        import sqlite3
        @contextmanager
        def opened():
            with closing(sqlite3.connect(self._path,timeout=8)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                with db:
                    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                    self._validate(db,initialize)
                    yield db
        return opened()

    def _counts(self, db):
        counts = {}
        rows = db.execute(
            "SELECT component,reason,count(*) FROM failure_events "
            "WHERE scope=? GROUP BY component,reason ORDER BY component,reason",
            (self._scope,))
        total = 0
        for component,reason,n in rows:
            key = _ident(component)+":"+_ident(reason)
            total += _integer(n,1,self._MAX_EVENTS)
            counts[key] = n
            if len(counts)>MAX_ITEMS or total>self._MAX_EVENTS:
                raise ValueError("Failure journal exceeds limits")
        return counts

    def counts(self):
        with self._transaction(write=False) as db:
            return self._counts(db)

    def record(self, event_id, component, reason):
        event_id, component, reason = map(_ident,(event_id,component,reason))
        with self._transaction(write=True) as db:
            row = db.execute(
                "SELECT component,reason FROM failure_events WHERE scope=? AND event_id=?",
                (self._scope,event_id)).fetchone()
            counts = self._counts(db)
            if row is not None:
                if row!=(component,reason):
                    raise ValueError("Conflicting failure event replay")
                return counts
            if sum(counts.values())>=self._MAX_EVENTS:
                raise ValueError("Failure journal full")
            updated=record_failure(counts,component,reason)
            db.execute("INSERT INTO failure_events VALUES(?,?,?,?)",
                       (self._scope,event_id,component,reason))
            return updated


def _journal_cli():
    """Explicit local operator interface; no hosted credentials or networking."""
    import argparse
    import json
    import sqlite3
    parser=argparse.ArgumentParser(description="CANO local failure journal")
    parser.add_argument("--journal",required=True,help="Trusted private SQLite path")
    parser.add_argument("--scope",required=True,help="Local operator scope (not authentication)")
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("show")
    record=sub.add_parser("record")
    record.add_argument("event")
    record.add_argument("component")
    record.add_argument("reason")
    args=parser.parse_args()
    try:
        journal=FailureJournal(args.journal,scope=args.scope)
        counts=(journal.counts() if args.action=="show" else
                journal.record(args.event,args.component,args.reason))
    except (OSError,ValueError,sqlite3.Error):
        parser.exit(2,"Failure journal request rejected.\n")
    print(json.dumps(counts,sort_keys=True))



def solve_linear_system(matrix, rhs):
    """Exact rational elimination for a square integer system of order 1..16.

    Return a unique solution, infinite solutions, or inconsistency.
    Does not execute expressions supplied by the caller.
    """
    _items(matrix)
    _items(rhs)
    n = len(matrix)
    _integer(n, 1, 16)
    if len(rhs) != n:
        raise ValueError("Right-hand side dimension mismatch")
    a = [[Fraction(_integer(v)) for v in row] + [Fraction(_integer(b))]
         for row,b in zip(_rows(matrix,n),rhs)]
    pivots = []
    rank = 0
    for col in range(n):
        pivot = next((i for i in range(rank,n) if a[i][col]),None)
        if pivot is None:
            continue
        a[rank],a[pivot] = a[pivot],a[rank]
        scale = a[rank][col]
        a[rank] = [v/scale for v in a[rank]]
        for i in range(n):
            if i != rank and a[i][col]:
                scale = a[i][col]
                a[i] = [x-scale*y for x,y in zip(a[i],a[rank])]
        pivots.append(col)
        rank += 1
    if any(not any(row[:-1]) and row[-1] for row in a):
        return {"status":"inconsistent","solution":None}
    if rank < n:
        return {"status":"infinite","solution":None}
    result = [None]*n
    for i,col in enumerate(pivots):
        result[col] = str(a[i][-1])
    return {"status":"unique","solution":result}


def simulate_heat_1d(cells, steps, diffusivity_milli, duration_milli):
    """Explicit finite difference on 0<=x<=1 with zero Dirichlet boundaries.

    Initial dimensionless temperature sin(pi*x), alpha=diffusivity_milli/1000,
    final time=duration_milli/1000. Compare against analytic eigenmode decay.
    Only stable FTCS runs within the explicit work budget are allowed.
    This is a single manufactured physical benchmark, not general CFD.
    """
    import math
    _integer(cells,2,256)
    _integer(steps,1,10000)
    _integer(diffusivity_milli,1,1000000)
    _integer(duration_milli,1,1000000)
    if cells*steps>1000000:
        raise ValueError("Simulation work budget exceeded")
    # Compare stability in integer arithmetic before converting to float.
    numerator=diffusivity_milli*duration_milli*cells*cells
    denominator=1000000*steps
    if 2*numerator>denominator:
        raise ValueError("Unstable explicit heat step: ratio exceeds 1/2")
    r=numerator/denominator
    u=[0.0]+[math.sin(math.pi*i/cells) for i in range(1,cells)]+[0.0]
    for _ in range(steps):
        u=[0.0]+[u[i]+r*(u[i-1]-2*u[i]+u[i+1])
                   for i in range(1,cells)]+[0.0]
    decay=math.exp(-math.pi**2*diffusivity_milli*duration_milli/1000000)
    reference=[0.0]+[decay*math.sin(math.pi*i/cells) for i in range(1,cells)]+[0.0]
    errors=[abs(x-y) for x,y in zip(u,reference)]
    return {"temperature":u,"max_abs_error":max(errors),
            "l2_error":math.sqrt(sum(e*e for e in errors)/cells),
            "stability_ratio":r,"cells":cells,"steps":steps}


def simulate_heat_field_2d(initial, dx_mm, dy_mm, diffusivity_milli,
                           duration_milli, steps):
    """Cell-centred 2D heat diffusion, constant diffusivity, insulated edges.

    Grid rows follow y and columns x; dx/dy in mm, diffusivity in
    0.001 mm²/s and duration in 0.001 s. Temperatures use one consistent
    input scale. Equal-volume cells conserve mean temperature; no heat
    sources, material interfaces or advection. Explicit finite-volume
    stencil, bounded work and exact stability check before floating point.
    """
    import math
    if type(initial) not in (list, tuple) or not 2 <= len(initial) <= 64:
        raise ValueError("Expected 2 to 64 rows")
    if type(initial[0]) not in (list, tuple) or not 2 <= len(initial[0]) <= 64:
        raise ValueError("Expected 2 to 64 columns")
    ny, nx = len(initial), len(initial[0])
    u = []
    for row in initial:
        if type(row) not in (list, tuple) or len(row) != nx:
            raise ValueError("Expected rectangular grid")
        u.append([float(_integer(v)) for v in row])
    _integer(dx_mm, 1, 1000000)
    _integer(dy_mm, 1, 1000000)
    _integer(diffusivity_milli, 1, 1000000)
    _integer(duration_milli, 1, 1000000)
    _integer(steps, 1, 10000)
    if nx * ny * steps > 1000000:
        raise ValueError("Simulation work budget exceeded")
    numerator = diffusivity_milli * duration_milli
    rx = Fraction(numerator, 1000000 * steps * dx_mm**2)
    ry = Fraction(numerator, 1000000 * steps * dy_mm**2)
    if rx + ry > Fraction(1, 2):
        raise ValueError("Unstable explicit diffusion step")
    sx, sy = float(rx), float(ry)
    initial_mean = math.fsum(v for row in u for v in row)/(nx*ny)
    for _ in range(steps):
        nxt = []
        for j, row in enumerate(u):
            above = u[j-1] if j else row
            below = u[j+1] if j+1 < ny else row
            out = []
            for i, v in enumerate(row):
                left = row[i-1] if i else v
                right = row[i+1] if i+1 < nx else v
                out.append(v + sx*((left-v)+(right-v))
                             + sy*((above[i]-v)+(below[i]-v)))
            nxt.append(out)
        u = nxt
    final_mean = math.fsum(v for row in u for v in row)/(nx*ny)
    return {"temperature": u, "initial_mean": initial_mean,
            "final_mean": final_mean,
            "conservation_error": abs(final_mean-initial_mean),
            "stability_sum": float(rx+ry), "boundary": "insulated",
            "columns": nx, "rows": ny, "steps": steps}


def simulate_composite_heat_2d(initial, conductivity_milli, heat_capacity,
                               dx_mm, dy_mm, duration_milli, steps,
                               source_w_m3=None, boundary_h_milli=0, ambient=0):
    """Conservative 2D heat transfer across ideal material interfaces.

    Cell conductivity in 0.001 W/(m K), volumetric heat capacity in
    J/(m³ K), spacing in mm, time in ms. Optional signed volumetric source in W/m³, and a uniform
    convective outer boundary with h in 0.001 W/(m² K) and ambient temperature.
    Constant material properties; no advection or contact resistance.
    Energy is sensible energy relative to the input temperature zero per
    metre of out-of-plane depth, not absolute thermodynamic energy.
    """
    import math
    if type(initial) not in (list, tuple) or not 2 <= len(initial) <= 64:
        raise ValueError("Expected 2 to 64 rows")
    if type(initial[0]) not in (list, tuple) or not 2 <= len(initial[0]) <= 64:
        raise ValueError("Expected 2 to 64 columns")
    ny, nx = len(initial), len(initial[0])

    def flatten(grid, low, high):
        if type(grid) not in (list, tuple) or len(grid) != ny:
            raise ValueError("Grid shape mismatch")
        values = []
        for row in grid:
            if type(row) not in (list, tuple) or len(row) != nx:
                raise ValueError("Grid shape mismatch")
            values.extend(_integer(value, low, high) for value in row)
        return values

    u = flatten(initial, -1000000000, 1000000000)
    k = flatten(conductivity_milli, 1, 1000000000)
    cv = flatten(heat_capacity, 1, 1000000000)
    q = [0]*len(u) if source_w_m3 is None else flatten(source_w_m3, -MAX_INT, MAX_INT)
    h = _integer(boundary_h_milli, 0, MAX_INT)
    ambient = _integer(ambient, -MAX_INT, MAX_INT)
    _integer(dx_mm, 1, 1000000)
    _integer(dy_mm, 1, 1000000)
    _integer(duration_milli, 1, 1000000)
    _integer(steps, 1, 10000)
    if nx*ny*steps > 1000000:
        raise ValueError("Simulation work budget exceeded")

    # A face has one shared harmonic conductance. The two cell weights
    # differ only by their heat capacities, so face energy exchange cancels.
    weights = [[] for _ in u]
    for j in range(ny):
        for i in range(nx):
            a = j*nx+i
            neighbors = []
            if i+1 < nx:
                neighbors.append((a+1, dx_mm))
            if j+1 < ny:
                neighbors.append((a+nx, dy_mm))
            for b, spacing in neighbors:
                # milli-W, milliseconds and squared millimetres cancel.
                flux = Fraction(2*k[a]*k[b]*duration_milli,
                                (k[a]+k[b])*steps*spacing**2)
                weights[a].append((b, flux/cv[a]))
                weights[b].append((a, flux/cv[b]))
    boundary_weights = []
    for j in range(ny):
        for i in range(nx):
            a = j*nx+i
            # Face area / volume is 1 / normal spacing. h, ms and mm
            # conversion leaves one factor of 1000 in the denominator.
            exposed = (Fraction(int(i == 0)+int(i == nx-1), dx_mm)
                       + Fraction(int(j == 0)+int(j == ny-1), dy_mm))
            boundary_weights.append(exposed * Fraction(h*duration_milli,
                                                       1000*steps*cv[a]))
    max_weight = max(sum((w for _, w in row), Fraction(0))+bw
                     for row,bw in zip(weights,boundary_weights))
    if max_weight > 1:
        raise ValueError("Unstable explicit material diffusion step")
    weights = [[(b, float(w)) for b, w in row] for row in weights]
    area = dx_mm*dy_mm/1000000
    initial_energy = math.fsum(c*t for c,t in zip(cv,u))*area
    u = [float(t) for t in u]
    boundary_weights = [float(w) for w in boundary_weights]
    source_steps = [float(Fraction(v*duration_milli,1000*steps*c))
                    for v,c in zip(q,cv)]
    source_energy = math.fsum(q)*area*duration_milli/1000
    boundary_energy = 0.0
    for _ in range(steps):
        boundary_delta = [w*(ambient-t) for t,w in zip(u,boundary_weights)]
        boundary_energy += math.fsum(c*d for c,d in zip(cv,boundary_delta))*area
        u = [t+sum(w*(u[b]-t) for b,w in row)+dq+db
             for t,row,dq,db in zip(u,weights,source_steps,boundary_delta)]
    final_energy = math.fsum(c*t for c,t in zip(cv,u))*area
    return {"temperature":[u[j*nx:(j+1)*nx] for j in range(ny)],
            "initial_energy_j_per_m":initial_energy,
            "final_energy_j_per_m":final_energy,
            "source_energy_j_per_m":source_energy,
            "boundary_energy_j_per_m":boundary_energy,
            "energy_error_j_per_m":abs(final_energy-initial_energy-source_energy-boundary_energy),
            "max_stability_weight":float(max_weight),
            "boundary":"convective" if h else "insulated","rows":ny,"columns":nx,"steps":steps}


def optimize_portfolio(rows, budget):
    """Exact bounded 0/1 knapsack over caller-supplied integer costs and values.

    Maximize value, then minimize cost, then choose lexicographically smallest
    sorted identifier list. No purchases, project execution or external calls.
    Work bounded to 100 items and 20,000 cost units.
    """
    _integer(budget,0,20000)
    _integer(len(_items(rows)),0,100)
    items=[]
    seen=set()
    for name,cost,value in _rows(rows,3):
        _ident(name)
        _integer(cost,1)
        _integer(value,0)
        if name in seen:
            raise ValueError("Duplicate portfolio item")
        seen.add(name)
        items.append((name,cost,value))
    # Exact-cost states. Processing identifiers in descending order permits
    # prepending a smaller ID without invalidating suffix tie-breaking.
    states=[None]*(budget+1)
    states[0]=(0,())
    for name,cost,value in sorted(items,reverse=True):
        for spent in range(budget,cost-1,-1):
            prior=states[spent-cost]
            if prior is None:
                continue
            candidate=(prior[0]+value,(name,)+prior[1])
            old=states[spent]
            if old is None or candidate[0]>old[0] or (
                    candidate[0]==old[0] and candidate[1]<old[1]):
                states[spent]=candidate
    value_neg,cost,names=min((-state[0],spent,state[1])
                             for spent,state in enumerate(states) if state is not None)
    return {"selected":list(names),"cost":cost,"value":-value_neg}


class PostgresFailureJournal:
    """Append-only server-side journal candidate for an authenticated owner.

    Requires separately reviewed and preprovisioned schema, signed owner
    policies, grants and keys. Never creates tables, changes privileges or
    falls back to an unsigned context. The caller supplies a verified OIDC
    owner from trusted authentication, not from a request body.
    """
    _MAX_EVENTS = 10000

    def __init__(self, database_url, *, owner_key):
        import os
        if (type(database_url) is not str
                or not database_url.startswith(("postgresql://","postgres://"))):
            raise ValueError("PostgreSQL connection required")
        if (type(owner_key) is not str
                or not re.fullmatch(r"oidc_[0-9a-f]{64}",owner_key)):
            raise PermissionError("Authenticated owner required")
        if os.environ.get("CANO_OWNER_PROOF_MODE")!="required":
            raise PermissionError("Signed owner context required")
        self._url=database_url
        self._owner=owner_key

    def _db(self):
        import os
        import psycopg
        if os.environ.get("CANO_OWNER_PROOF_MODE")!="required":
            raise PermissionError("Signed owner context required")
        return psycopg.connect(self._url,connect_timeout=8)

    def _scope(self,cur):
        from core.postgres_owner_proof import set_owner_context
        # Guard against accidental use of an owner, superuser, bypass-RLS
        # or broadly privileged runtime role. Policy bodies still require
        # separate deployment-time attestation.
        cur.execute("""
            SELECT c.relrowsecurity,c.relforcerowsecurity,
                   NOT r.rolsuper,NOT r.rolbypassrls,c.relowner<>r.oid,
                   has_table_privilege(current_user,c.oid,'SELECT'),
                   has_table_privilege(current_user,c.oid,'INSERT'),
                   NOT has_table_privilege(current_user,c.oid,'UPDATE'),
                   NOT has_table_privilege(current_user,c.oid,'DELETE'),
                   NOT has_table_privilege(current_user,c.oid,'TRUNCATE'),
                   NOT has_table_privilege(current_user,c.oid,'TRIGGER'),
                   NOT has_any_column_privilege(current_user,c.oid,'UPDATE')
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_roles r ON r.rolname=current_user
            WHERE c.oid=to_regclass('public.cano_failure_events') AND c.relkind='r'
        """)
        flags=cur.fetchone()
        if not flags or not all(flags):
            raise PermissionError("Failure journal privileges or RLS not ready")
        set_owner_context(cur,self._owner)
        cur.execute("SELECT cano_context_proof.verified_owner() = %s", (self._owner,))
        if cur.fetchone() != (True,):
            raise PermissionError("Failure journal owner proof rejected")

    def verify_schema(self):
        with self._db() as conn,conn.cursor() as cur:
            self._scope(cur)
            cur.execute("SELECT owner_key,event_id,component,reason "
                        "FROM public.cano_failure_events LIMIT 0")

    def _counts(self,cur):
        cur.execute("SELECT component,reason,count(*) "
                    "FROM public.cano_failure_events WHERE owner_key=%s "
                    "GROUP BY component,reason ORDER BY component,reason",
                    (self._owner,))
        result={}
        total=0
        for component,reason,n in cur:
            key=_ident(component)+":"+_ident(reason)
            total+=_integer(n,1,self._MAX_EVENTS)
            result[key]=n
            if len(result)>MAX_ITEMS or total>self._MAX_EVENTS:
                raise ValueError("Failure journal exceeds limits")
        return result

    def counts(self):
        with self._db() as conn,conn.cursor() as cur:
            self._scope(cur)
            return self._counts(cur)

    def record(self,event_id,component,reason):
        event_id,component,reason=map(_ident,(event_id,component,reason))
        with self._db() as conn,conn.cursor() as cur:
            self._scope(cur)
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
                        ("cano-failure-v1:"+self._owner,))
            cur.execute("SELECT component,reason FROM public.cano_failure_events "
                        "WHERE owner_key=%s AND event_id=%s",(self._owner,event_id))
            existing=cur.fetchone()
            counts=self._counts(cur)
            if existing is not None:
                if existing!=(component,reason):
                    raise ValueError("Conflicting failure event replay")
                return counts
            if sum(counts.values())>=self._MAX_EVENTS:
                raise ValueError("Failure journal full")
            updated=record_failure(counts,component,reason)
            cur.execute("INSERT INTO public.cano_failure_events "
                        "(owner_key,event_id,component,reason) VALUES(%s,%s,%s,%s) "
                        "RETURNING event_id",(self._owner,event_id,component,reason))
            if cur.fetchone()!=(event_id,) or self._counts(cur)!=updated:
                raise RuntimeError("Failure journal readback mismatch")
            return updated

if __name__=="__main__":
    _journal_cli()



def sequence_neighbor(steps, target, direction):
    """Resolve an explicitly provided ordered sequence, without guessing."""
    if not 1 <= len(_items(steps)) <= 128:
        raise ValueError("Expected 1 to 128 ordered steps")
    values = [_label(v) for v in steps]
    if len(set(values)) != len(values):
        raise ValueError("Duplicate step")
    target = _label(target)
    if type(direction) is not str or direction not in ("before","after"):
        raise ValueError("Invalid direction")
    if target not in values:
        return {"status":"unknown","answer":None}
    index = values.index(target) + (-1 if direction == "before" else 1)
    if not 0 <= index < len(values):
        return {"status":"boundary","answer":None}
    return {"status":"resolved","answer":values[index]}


def resolve_structured_decision(facts, rules):
    """Evaluate explicitly supplied single-predicate rules, never execute actions.

    Rules are [outcome, fact_id, comparison, expected]. Missing facts prevent
    a unique decision, and competing matches are reported as ambiguous.
    """
    import operator
    operations = {"==":operator.eq,"!=":operator.ne,">":operator.gt,
                  ">=":operator.ge,"<":operator.lt,"<=":operator.le}
    if len(_mapping(facts)) > 128 or not 1 <= len(_items(rules)) <= 128:
        raise ValueError("Decision size limit")
    def scalar(value):
        if type(value) is int:
            return _integer(value)
        return _label(value)
    checked = {_ident(key):scalar(value) for key,value in facts.items()}
    matched, unresolved, seen = [], [], set()
    for outcome,key,op,expected in _rows(rules,4):
        outcome,key,expected = _label(outcome),_ident(key),scalar(expected)
        if outcome in seen or type(op) is not str or op not in operations:
            raise ValueError("Duplicate outcome or invalid comparator")
        if op not in ("==","!=") and type(expected) is not int:
            raise ValueError("Ordered comparisons require integers")
        seen.add(outcome)
        if key not in checked:
            unresolved.append(outcome)
            continue
        actual = checked[key]
        if type(actual) is not type(expected):
            raise ValueError("Fact and comparison operand types differ")
        if operations[op](actual,expected):
            matched.append(outcome)
    matched.sort()
    unresolved.sort()
    status = ("ambiguous" if len(matched)>1 else "incomplete" if unresolved
              else "resolved" if matched else "no_match")
    return {"status":status,"answer":matched[0] if status=="resolved" else None,
            "matched":matched,"unresolved":unresolved}


def assess_task_readiness(tasks, dependencies, now):
    """Classify a supplied task snapshot; only accepted predecessors unlock work.

    Deadlines use the caller's integer timestamp (0 means no deadline).
    Priority 0–100 is advisory. No permission, dispatch, or state mutation.
    """
    now = _integer(now, 0, 10**10)
    if not 1 <= len(_items(tasks)) <= 64 or len(_items(dependencies)) > 256:
        raise ValueError("Task snapshot exceeds bounds")
    jobs, needs = {}, {}
    states = ("pending", "running", "review_pending", "accepted", "failed", "cancelled")
    for name, state, priority, deadline in _rows(tasks, 4):
        name = _ident(name)
        if name in jobs or type(state) is not str or state not in states:
            raise ValueError("Invalid task identity or state")
        jobs[name] = (state, _integer(priority, 0, 100), _integer(deadline, 0, 10**10))
        needs[name] = set()
    for before, after in _rows(dependencies, 2):
        before, after = _ident(before), _ident(after)
        if before not in jobs or after not in jobs or before == after or before in needs[after]:
            raise ValueError("Invalid or duplicate dependency")
        needs[after].add(before)
    remaining, visited, order = set(jobs), set(), []
    while remaining:
        wave = sorted(n for n in remaining if needs[n] <= visited)
        if not wave:
            raise ValueError("Dependency cycle")
        order.extend(wave)
        visited.update(wave)
        remaining.difference_update(wave)
    result = {"ready": [], "waiting": {}, "blocked": {}, "expired": [],
              "running": [], "review_pending": [], "accepted": [], "failed": [],
              "cancelled": [], "provider_calls": 0, "execution_authorized": False}
    causes = {}
    for name in order:
        state, priority, deadline = jobs[name]
        unmet = {n for n in needs[name] if jobs[n][0] != "accepted"}
        if state in ("running", "review_pending", "accepted") and unmet:
            raise ValueError("Task state contradicts unaccepted prerequisites")
        if state in ("failed", "cancelled"):
            result[state].append(name)
            causes[name] = {name}
        elif state != "pending":
            result[state].append(name)
            causes[name] = set()
        elif deadline and deadline <= now:
            result["expired"].append(name)
            causes[name] = {name}
        else:
            roots = set().union(*(causes[n] for n in needs[name]))
            causes[name] = roots
            if roots:
                result["blocked"][name] = sorted(roots)
            elif unmet:
                result["waiting"][name] = sorted(unmet)
            else:
                result["ready"].append(name)
    result["ready"].sort(key=lambda n: (-jobs[n][1], jobs[n][2] or 10**10+1, n))
    for key in ("expired", "running", "review_pending", "accepted", "failed", "cancelled"):
        result[key].sort()
    for key in ("waiting", "blocked"):
        result[key] = dict(sorted(result[key].items()))
    return result
