"""Dependency-free graph algorithms on the canonical typed Graph.

All functions are read-only. Predicates select the projection; parallel relations
collapse to one neighbour (minimum cost for paths/forests). A direction of
"both" means a simple undirected projection. Results include isolated nodes.
These are small reference implementations, not Neo4j GDS compatibility APIs.
"""
from __future__ import annotations

import heapq
import math
import random
from collections import Counter, deque
from itertools import count

from ontolib.typed_graph import Graph, dependency_order

__all__ = [
    "a_star", "all_pairs_shortest_paths", "bellman_ford", "betweenness_centrality",
    "clique_count", "closeness_centrality", "common_ancestors", "clustering_coefficient", "depth_first", "dijkstra",
    "eigenvector_centrality", "greedy_coloring", "harmonic_centrality", "hits", "k_core", "katz_walk_score", "label_propagation",
    "link_scores", "maximum_flow", "minimum_spanning_forest", "node_similarity",
    "pagerank", "random_walk", "strongly_connected_components",
    "transitive_closure", "transitive_reduction", "triangle_count", "yen_shortest_paths",
]


def _edges(graph: Graph, predicates):
    graph.validate()
    if isinstance(predicates, (str, bytes)):
        raise ValueError("predicates must be a collection of relation names")
    allowed = None if predicates is None else frozenset(predicates)
    if allowed is not None and any(not isinstance(p, str) or not p for p in allowed):
        raise ValueError("invalid predicate")
    return [edge for edge in graph.edges if allowed is None or edge[1] in allowed]


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected finite numeric weight")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError("expected finite numeric weight") from exc
    if not math.isfinite(value):
        raise ValueError("expected finite numeric weight")
    return value


def _adjacency(graph, predicates, direction, weights=None, *, nonnegative=False):
    if direction not in ("out", "in", "both"):
        raise ValueError("invalid direction")
    adj = {node: {} for node in graph.nodes}
    for s, p, t in _edges(graph, predicates):
        edge = (s, p, t)
        if weights is not None and edge not in weights:
            raise ValueError("missing edge weight")
        w = 1.0 if weights is None else _number(weights[edge])
        if nonnegative and w < 0:
            raise ValueError("negative edge weight")
        if direction in ("out", "both"):
            adj[s][t] = min(w, adj[s].get(t, w))
        if direction in ("in", "both"):
            adj[t][s] = min(w, adj[t].get(s, w))
    return adj


def _simple(graph, predicates):
    adj = _adjacency(graph, predicates, "both")
    for node, neighbors in adj.items():
        neighbors.pop(node, None)
    return adj


def _require_node(adj, node):
    if node not in adj:
        raise ValueError("unknown node")


def _integer(value, name, minimum):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _add(a, b):
    return _number(a + b)


def _path_result(adj, dist, predecessor):
    return {
        "distance": {node: dist.get(node) for node in adj},
        "predecessor": {node: predecessor.get(node) for node in adj},
    }


def depth_first(graph, start, *, predicates=None, direction="out"):
    """DFS visit order, excluding start, with insertion-ordered tie breaking."""
    adj = _adjacency(graph, predicates, direction)
    _require_node(adj, start)
    seen, result, stack = {start}, [], list(reversed(adj[start]))
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        result.append(node)
        stack.extend(reversed(adj[node]))
    return result


def _dijkstra(adj, start):
    _require_node(adj, start)
    seq = count()
    dist, parent = {start: 0.0}, {}
    queue = [(0.0, next(seq), start)]
    while queue:
        cost, _, node = heapq.heappop(queue)
        if cost != dist[node]:
            continue
        for other, weight in adj[node].items():
            candidate = _add(cost, weight)
            if candidate < dist.get(other, math.inf):
                dist[other], parent[other] = candidate, node
                heapq.heappush(queue, (candidate, next(seq), other))
    return _path_result(adj, dist, parent)


def dijkstra(graph, start, *, predicates=None, direction="out", weights=None):
    """Nonnegative shortest distances and predecessors; unreachable = None.

    weights, if supplied, maps each selected (subject, predicate, object)
    to a finite cost. All selected edges are validated, including unreachable ones.
    """
    return _dijkstra(_adjacency(graph, predicates, direction, weights, nonnegative=True), start)


def all_pairs_shortest_paths(graph, *, predicates=None, direction="out", weights=None):
    """Exact repeated Dijkstra for nonnegative costs, intended for small graphs."""
    adj = _adjacency(graph, predicates, direction, weights, nonnegative=True)
    return {node: _dijkstra(adj, node)["distance"] for node in adj}


def bellman_ford(graph, start, *, predicates=None, direction="out", weights=None):
    """Shortest paths allowing negative costs; reject a reachable negative cycle."""
    adj = _adjacency(graph, predicates, direction, weights)
    _require_node(adj, start)
    edges = [(s, t, w) for s in adj for t, w in adj[s].items()]
    dist, parent = {start: 0.0}, {}
    for _ in range(len(adj) - 1):
        changed = False
        for s, t, w in edges:
            if s not in dist:
                continue
            candidate = _add(dist[s], w)
            if candidate < dist.get(t, math.inf):
                dist[t], parent[t] = candidate, s
                changed = True
        if not changed:
            break
    if any(s in dist and _add(dist[s], w) < dist.get(t, math.inf)
           for s, t, w in edges):
        raise ValueError("reachable negative cycle")
    return _path_result(adj, dist, parent)


def random_walk(graph, start, steps, *, predicates=None, direction="out", seed=0):
    """Uniform seeded walk; stops at a sink, includes the starting node."""
    _integer(steps, "steps", 0)
    adj = _adjacency(graph, predicates, direction)
    _require_node(adj, start)
    rng = random.Random(seed)
    result = [start]
    for _ in range(steps):
        neighbors = tuple(adj[result[-1]])
        if not neighbors:
            break
        result.append(rng.choice(neighbors))
    return result


def strongly_connected_components(graph, *, predicates=None):
    """Iterative Kosaraju, including singleton and isolated vertices."""
    adj = _adjacency(graph, predicates, "out")
    reverse = {node: [] for node in adj}
    for s in adj:
        for t in adj[s]:
            reverse[t].append(s)
    seen, finished = set(), []
    for start in adj:
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, iter(adj[start]))]
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                finished.append(node)
                stack.pop()
            elif child not in seen:
                seen.add(child)
                stack.append((child, iter(adj[child])))
    seen, result = set(), []
    order = {node: i for i, node in enumerate(adj)}
    for start in reversed(finished):
        if start in seen:
            continue
        seen.add(start)
        stack, component = [start], []
        while stack:
            node = stack.pop()
            component.append(node)
            for child in reverse[node]:
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        result.append(sorted(component, key=order.__getitem__))
    return sorted(result, key=lambda component: order[component[0]])


def transitive_closure(graph, predicate):
    """Positive-length reachability pairs for one explicitly selected predicate.

    Includes (v, v) only when a nonempty cycle exists. This is structural
    reachability, not authorization to assert arbitrary predicates as transitive.
    """
    adj = _adjacency(graph, (predicate,), "out")
    incoming = {node: set() for node in adj}
    for s in adj:
        for t in adj[s]:
            incoming[t].add(s)
    result = []
    for node in adj:
        reached = set(graph.traverse(node, (predicate,)))
        if node in incoming[node] or reached & incoming[node]:
            reached.add(node)
        result.extend((node, other) for other in adj if other in reached)
    return result


def transitive_reduction(graph, predicate):
    """Unique DAG reduction pairs; never delete original assertions or evidence."""
    adj = _adjacency(graph, (predicate,), "out")
    dependency_order(adj)  # canonical cycle check; either orientation is a DAG iff the other is
    reachable = {node: set() for node in adj}
    for s, t in transitive_closure(graph, predicate):
        reachable[s].add(t)
    return [(s, t) for s in adj for t in adj[s]
            if not any(t in reachable[other] for other in adj[s] if other != t)]


def common_ancestors(graph, nodes, *, predicate, parent_direction="out"):
    """All common and all lowest common ancestors of one or more DAG vertices.

    Select one declared ancestry predicate, never all relations by default.
    parent_direction="out" means child -> parent; "in" means parent -> child.
    An ancestor includes the vertex itself (distance zero). Depth is the longest
    root-to-node path in vertices (root = 1), distance the shortest number of
    selected edges. Multiple incomparable lowest common ancestors are retained.
    Missing links are unknown biological history, not proof of unrelatedness.
    Cycles anywhere in the selected projection raise CycleError.
    """
    if parent_direction not in ("out", "in"):
        raise ValueError("parent_direction must be out or in")
    if isinstance(nodes, (str, bytes)):
        raise ValueError("nodes must be a nonempty collection of IDs")
    requested = list(dict.fromkeys(nodes))
    if not requested:
        raise ValueError("nodes must be nonempty")
    parents = _adjacency(graph, (predicate,), parent_direction)
    for node in requested:
        _require_node(parents, node)
    order = dependency_order(parents)
    depths = {}
    for node in order:
        depths[node] = 1 + max((depths[p] for p in parents[node]), default=0)
    distances = {node: _unweighted(parents, node)[0] for node in requested}
    common = set.intersection(*(set(row) for row in distances.values()))
    # The common set is upward closed: a non-lowest common ancestor must
    # have at least one immediate common child.
    above = {p for node in common for p in parents[node]}
    return {
        "nodes": requested,
        "predicate": predicate,
        "parent_direction": parent_direction,
        "common_ancestors": [node for node in parents if node in common],
        "lowest_common_ancestors": [node for node in parents if node in common - above],
        "ancestor_distances": {node: {a: row[a] for a in parents if a in row}
                               for node, row in distances.items()},
        "depth": {node: depths[node] for node in parents},
        "max_depth": max(depths.values(), default=0),
    }


def pagerank(graph, *, predicates=None, direction="out", damping=0.85,
             tolerance=1e-10, max_iterations=200, personalization=None):
    """Unweighted PageRank; optional nonnegative personalization weights.

    Missing personalization keys have weight zero; unknown keys are rejected.
    Dangling mass is redistributed by the same teleportation distribution."""
    damping, tolerance = _number(damping), _number(tolerance)
    _integer(max_iterations, "max_iterations", 1)
    if not 0 <= damping < 1 or tolerance <= 0:
        raise ValueError("invalid PageRank parameters")
    adj = _adjacency(graph, predicates, direction)
    n = len(adj)
    if personalization is not None and not set(personalization) <= set(adj):
        raise ValueError("unknown personalization node")
    if not n:
        return {"scores": {}, "iterations": 0, "residual": 0.0, "converged": True}
    if personalization is None:
        prior = dict.fromkeys(adj, 1.0 / n)
    else:
        prior = {node: _number(personalization.get(node, 0)) for node in adj}
        if any(value < 0 for value in prior.values()) or not max(prior.values()):
            raise ValueError("personalization must have positive total nonnegative weight")
        scale = max(prior.values())
        total = math.fsum(value / scale for value in prior.values())
        prior = {node: value / scale / total for node, value in prior.items()}
    scores = prior.copy()
    for iteration in range(1, max_iterations + 1):
        dangling = math.fsum(scores[node] for node in adj if not adj[node])
        base = 1 - damping + damping * dangling
        updated = {node: base * prior[node] for node in adj}
        for node, neighbors in adj.items():
            if neighbors:
                share = damping * scores[node] / len(neighbors)
                for other in neighbors:
                    updated[other] += share
        residual = math.fsum(abs(updated[node] - scores[node]) for node in adj)
        scores = updated
        if residual <= tolerance:
            break
    return {"scores": scores, "iterations": iteration, "residual": residual,
            "converged": residual <= tolerance}


def _unweighted(adj, start):
    dist, sigma, parents = {start: 0}, {start: 1}, {start: []}
    queue, order = deque([start]), []
    while queue:
        node = queue.popleft()
        order.append(node)
        for other in adj[node]:
            if other not in dist:
                dist[other], sigma[other], parents[other] = dist[node] + 1, 0, []
                queue.append(other)
            if dist[other] == dist[node] + 1:
                sigma[other] += sigma[node]
                parents[other].append(node)
    return dist, sigma, parents, order


def betweenness_centrality(graph, *, predicates=None, direction="out"):
    """Brandes, unweighted and unnormalized (unordered pairs for direction=both)."""
    adj = _adjacency(graph, predicates, direction)
    scores = dict.fromkeys(adj, 0.0)
    for start in adj:
        _, sigma, parents, order = _unweighted(adj, start)
        delta = dict.fromkeys(order, 0.0)
        for node in reversed(order):
            for parent in parents[node]:
                delta[parent] += (sigma[parent] / sigma[node]) * (1 + delta[node])
            if node != start:
                scores[node] += delta[node]
    if direction == "both":
        scores = {node: value / 2 for node, value in scores.items()}
    return scores


def closeness_centrality(graph, *, predicates=None, direction="out"):
    """Wasserman-Faust adjusted unweighted closeness; isolated nodes score zero."""
    adj = _adjacency(graph, predicates, direction)
    result = {}
    for start in adj:
        distances, _, _, _ = _unweighted(adj, start)
        reached, total = len(distances) - 1, sum(distances.values())
        result[start] = reached / total * reached / (len(adj) - 1) if total else 0.0
    return result


def harmonic_centrality(graph, *, predicates=None, direction="out"):
    """Unnormalized sum of reciprocal finite nonzero shortest distances."""
    adj = _adjacency(graph, predicates, direction)
    return {node: math.fsum(1 / d for d in _unweighted(adj, node)[0].values() if d)
            for node in adj}


def node_similarity(graph, left, right, *, predicates=None, direction="out"):
    """Three binary-neighbourhood similarities; zero denominators yield None."""
    adj = _adjacency(graph, predicates, direction)
    _require_node(adj, left)
    _require_node(adj, right)
    a, b = adj[left].keys(), adj[right].keys()
    common, union = len(a & b), len(a | b)
    return {
        "jaccard": common / union if union else None,
        "overlap": common / min(len(a), len(b)) if a and b else None,
        "cosine": common / math.sqrt(len(a) * len(b)) if a and b else None,
    }


def link_scores(graph, left, right, *, predicates=None):
    """Undirected simple-neighbour link heuristics; scores are not probabilities."""
    adj = _simple(graph, predicates)
    _require_node(adj, left)
    _require_node(adj, right)
    if left == right:
        raise ValueError("link endpoints must differ")
    a, b = adj[left].keys(), adj[right].keys()
    common = a & b
    ordered = [node for node in adj if node in common]
    return {
        "common_neighbors": len(common),
        "total_neighbors": len(a | b),
        "adamic_adar": math.fsum(1 / math.log(len(adj[node])) for node in ordered),
        "resource_allocation": math.fsum(1 / len(adj[node]) for node in ordered),
        "preferential_attachment": len(a) * len(b),
    }


def _triangle_counts(adj):
    return {node: sum(len(neighbors.keys() & adj[other].keys())
                      for other in neighbors) // 2
            for node, neighbors in adj.items()}


def triangle_count(graph, *, predicates=None):
    """Per-node and total triangles in a simple undirected projection."""
    per_node = _triangle_counts(_simple(graph, predicates))
    return {"per_node": per_node, "total": sum(per_node.values()) // 3}


def clustering_coefficient(graph, *, predicates=None):
    """Local undirected clustering coefficient; degree below two scores zero."""
    adj = _simple(graph, predicates)
    triangles = _triangle_counts(adj)
    return {node: 2 * triangles[node] / (len(neighbors) * (len(neighbors) - 1))
            if len(neighbors) > 1 else 0.0 for node, neighbors in adj.items()}


def k_core(graph, k, *, predicates=None):
    """Vertices in the maximal induced simple undirected subgraph of min degree k."""
    _integer(k, "k", 0)
    adj = _simple(graph, predicates)
    degree = {node: len(neighbors) for node, neighbors in adj.items()}
    removed, queue = set(), deque(node for node in adj if degree[node] < k)
    while queue:
        node = queue.popleft()
        if node in removed:
            continue
        removed.add(node)
        for other in adj[node]:
            if other not in removed:
                degree[other] -= 1
                if degree[other] < k:
                    queue.append(other)
    return [node for node in adj if node not in removed]


def label_propagation(graph, *, predicates=None, max_iterations=100):
    """Deterministic asynchronous unweighted label propagation, not Louvain.

    Ties retain the current label if possible, otherwise use neighbour order.
    """
    _integer(max_iterations, "max_iterations", 1)
    adj = _simple(graph, predicates)
    labels = {node: node for node in adj}
    if not adj:
        return {"labels": labels, "iterations": 0, "converged": True}
    for iteration in range(1, max_iterations + 1):
        changed = False
        for node, neighbors in adj.items():
            votes = Counter(labels[other] for other in neighbors)
            if not votes:
                continue
            best = max(votes.values())
            if votes[labels[node]] == best:
                continue
            labels[node] = next(label for label in votes if votes[label] == best)
            changed = True
        if not changed:
            break
    return {"labels": labels, "iterations": iteration, "converged": not changed}


def greedy_coloring(graph, *, predicates=None):
    """Deterministic largest-degree-first proper coloring, not minimum coloring.

    Self-loops make a proper coloring impossible and are rejected.
    """
    adj = _adjacency(graph, predicates, "both")
    if any(node in neighbors for node, neighbors in adj.items()):
        raise ValueError("self-loop prevents proper coloring")
    colors = {}
    for node in sorted(adj, key=lambda node: -len(adj[node])):
        used = {colors[other] for other in adj[node] if other in colors}
        color = 0
        while color in used:
            color += 1
        colors[node] = color
    return colors


def minimum_spanning_forest(graph, *, predicates=None, weights=None):
    """Kruskal minimum spanning forest of the simple undirected cost projection."""
    adj = _adjacency(graph, predicates, "both", weights)
    index = {node: i for i, node in enumerate(adj)}
    parent = {node: node for node in adj}
    size = dict.fromkeys(adj, 1)

    def root(node):
        while node != parent[node]:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    edges = [(w, s, t) for s in adj for t, w in adj[s].items() if index[s] < index[t]]
    result = []
    for w, s, t in sorted(edges, key=lambda edge: edge[0]):
        a, b = root(s), root(t)
        if a == b:
            continue
        if size[a] < size[b]:
            a, b = b, a
        parent[b] = a
        size[a] += size[b]
        result.append((s, t, w))
    return {"edges": result, "weight": math.fsum(w for _, _, w in result),
            "components": len(adj) - len(result)}


def maximum_flow(graph, source, sink, *, predicates=None, capacities):
    """Edmonds-Karp directed integral max flow and residual min-cut partition.

    Each selected triple needs a nonnegative integer capacity. Parallel
    predicates add capacities, including antiparallel edges. Self-loops are ignored.
    """
    residual = {node: {} for node in graph.nodes}
    _require_node(residual, source)
    _require_node(residual, sink)
    if source == sink:
        raise ValueError("source and sink must differ")
    for s, p, t in _edges(graph, predicates):
        if (s, p, t) not in capacities:
            raise ValueError("missing edge capacity")
        cap = capacities[s, p, t]
        _integer(cap, "capacity", 0)
        if s == t:
            continue
        residual[s][t] = residual[s].get(t, 0) + cap
        residual[t].setdefault(s, 0)
    value = 0
    while True:
        parent = {source: None}
        queue = deque([source])
        while queue and sink not in parent:
            node = queue.popleft()
            for other, cap in residual[node].items():
                if cap > 0 and other not in parent:
                    parent[other] = node
                    queue.append(other)
        if sink not in parent:
            break
        node, path = sink, []
        while node != source:
            previous = parent[node]
            path.append((previous, node))
            node = previous
        amount = min(residual[s][t] for s, t in path)
        for s, t in path:
            residual[s][t] -= amount
            residual[t][s] += amount
        value += amount
    return {"value": value, "source_side": [node for node in residual if node in parent],
            "sink_side": [node for node in residual if node not in parent]}


def _restore_path(predecessor, start, goal):
    if start == goal:
        return [start]
    if predecessor.get(goal) is None:
        return None
    path = [goal]
    while path[-1] != start:
        path.append(predecessor[path[-1]])
    return list(reversed(path))


def a_star(graph, start, goal, *, heuristic, predicates=None, direction="out", weights=None):
    """Exact A* with an explicitly supplied consistent, nonnegative heuristic.

    heuristic maps every projected node to a finite estimate; h(goal)=0.
    Consistency is checked on all projected edges, including unreachable ones.
    A missing path yields {"path": None, "distance": None}.
    """
    adj = _adjacency(graph, predicates, direction, weights, nonnegative=True)
    _require_node(adj, start)
    _require_node(adj, goal)
    if set(heuristic) != set(adj):
        raise ValueError("heuristic must cover exactly the projected vertices")
    h = {node: _number(heuristic[node]) for node in adj}
    if h[goal] != 0 or any(v < 0 for v in h.values()):
        raise ValueError("heuristic must be nonnegative and zero at goal")
    if any(h[s] > _add(w, h[t]) for s in adj for t, w in adj[s].items()):
        raise ValueError("inconsistent heuristic")
    seq = count()
    dist, parent = {start: 0.0}, {}
    queue = [(h[start], next(seq), 0.0, start)]
    while queue:
        _, _, cost, node = heapq.heappop(queue)
        if cost != dist[node]:
            continue
        if node == goal:
            return {"path": _restore_path(parent, start, goal), "distance": cost}
        for other, weight in adj[node].items():
            candidate = _add(cost, weight)
            if candidate < dist.get(other, math.inf):
                dist[other], parent[other] = candidate, node
                heapq.heappush(queue, (_add(candidate, h[other]), next(seq), candidate, other))
    return {"path": None, "distance": None}


def yen_shortest_paths(graph, start, goal, k, *, predicates=None, direction="out", weights=None):
    """Yen's k shortest loopless paths in a simple nonnegative-cost projection.

    Equal-cost paths use deterministic insertion order, not lexicographic ID order.
    Returns at most k distinct vertex paths, empty when goal is unreachable.
    """
    _integer(k, "k", 1)
    adj = _adjacency(graph, predicates, direction, weights, nonnegative=True)
    _require_node(adj, start)
    _require_node(adj, goal)
    initial = _dijkstra(adj, start)
    if initial["distance"][goal] is None:
        return []
    first = tuple(_restore_path(initial["predecessor"], start, goal))
    accepted = [(initial["distance"][goal], first)]
    generated, candidates, seq = {first}, [], count()
    while len(accepted) < k:
        _, last = accepted[-1]
        prefix_cost = 0.0
        for i in range(len(last) - 1):
            root, spur = last[:i+1], last[i]
            excluded = set(root[:-1])
            blocked = {path[i+1] for _, path in accepted
                       if len(path) > i+1 and path[:i+1] == root}
            projection = {
                s: {t: w for t, w in adj[s].items()
                    if t not in excluded and not (s == spur and t in blocked)}
                for s in adj if s not in excluded
            }
            tail = _dijkstra(projection, spur)
            if tail["distance"][goal] is not None:
                path = root[:-1] + tuple(_restore_path(tail["predecessor"], spur, goal))
                if path not in generated:
                    generated.add(path)
                    heapq.heappush(candidates, (_add(prefix_cost, tail["distance"][goal]),
                                                next(seq), path))
            prefix_cost = _add(prefix_cost, adj[spur][last[i+1]])
        if not candidates:
            break
        cost, _, path = heapq.heappop(candidates)
        accepted.append((cost, path))
    return [{"path": list(path), "distance": cost} for cost, path in accepted]


def _l2(values):
    norm = math.hypot(*values.values())
    return {n: v / norm if norm else 0.0 for n, v in values.items()}


def _iteration_parameters(tolerance, max_iterations):
    tolerance = _number(tolerance)
    _integer(max_iterations, "max_iterations", 1)
    if tolerance <= 0:
        raise ValueError("tolerance must be positive")
    return tolerance


def hits(graph, *, predicates=None, tolerance=1e-10, max_iterations=200):
    """Unweighted directed HITS; L2-normalized hubs and authorities.

    Empty or edgeless graphs have zero scores. Reports convergence explicitly.
    """
    tolerance = _iteration_parameters(tolerance, max_iterations)
    adj = _adjacency(graph, predicates, "out")
    hubs = _l2(dict.fromkeys(adj, 1.0))
    authority = hubs.copy()
    for iteration in range(1, max_iterations + 1):
        raw = dict.fromkeys(adj, 0.0)
        for s, neighbors in adj.items():
            for t in neighbors:
                raw[t] += hubs[s]
        a = _l2(raw)
        h = _l2({s: math.fsum(a[t] for t in neighbors) for s, neighbors in adj.items()})
        residual = max((abs(a[n] - authority[n]) + abs(h[n] - hubs[n]) for n in adj), default=0.0)
        hubs, authority = h, a
        if residual <= tolerance:
            break
    return {"hubs": hubs, "authorities": authority, "iterations": iteration,
            "residual": residual, "converged": residual <= tolerance}


def eigenvector_centrality(graph, *, predicates=None, direction="out",
                           tolerance=1e-10, max_iterations=200):
    """Incoming eigenvector centrality by shifted (A+I) power iteration.

    direction specifies the projection; nonunique principal eigenspaces are
    possible. Edgeless graphs return zero rather than assert a unique ranking.
    Convergence is based on the iterate residual, not a spectral certificate.
    """
    tolerance = _iteration_parameters(tolerance, max_iterations)
    adj = _adjacency(graph, predicates, direction)
    if not any(adj.values()):
        return {"scores": dict.fromkeys(adj, 0.0), "iterations": 0,
                "residual": 0.0, "converged": True}
    scores = _l2(dict.fromkeys(adj, 1.0))
    for iteration in range(1, max_iterations + 1):
        updated = scores.copy()
        for s, neighbors in adj.items():
            for t in neighbors:
                updated[t] += scores[s]
        updated = _l2(updated)
        residual = math.fsum(abs(updated[n] - scores[n]) for n in adj)
        scores = updated
        if residual <= tolerance:
            break
    return {"scores": scores, "iterations": iteration, "residual": residual,
            "converged": residual <= tolerance}


def clique_count(graph, k, *, predicates=None):
    """Exact count of size-k cliques in the simple undirected projection.

    Includes per-node participation; exponential worst case, for small inputs.
    Uses ordered candidate intersections and no recursion.
    """
    _integer(k, "k", 1)
    adj = _simple(graph, predicates)
    per_node = dict.fromkeys(adj, 0)
    if k > len(adj):
        return {"total": 0, "per_node": per_node}
    total = 0
    order = {node: i for i, node in enumerate(adj)}
    stack = [((), tuple(adj))]
    while stack:
        chosen, candidates = stack.pop()
        needed = k - len(chosen)
        if needed == 0:
            total += 1
            for node in chosen:
                per_node[node] += 1
            continue
        if len(candidates) < needed:
            continue
        for i, node in enumerate(candidates[:len(candidates)-needed+1]):
            later = tuple(other for other in candidates[i+1:]
                          if other in adj[node] and order[other] > order[node])
            stack.append((chosen + (node,), later))
    return {"total": total, "per_node": per_node}


def katz_walk_score(graph, left, right, *, max_length, attenuation=0.1,
                    predicates=None, direction="out"):
    """Finite-length Katz link score: sum alpha**length times number of walks.

    This is a truncated walk sum, not the infinite Katz series or probability.
    Repeated vertices and cycles are permitted; the zero-length walk is excluded.
    """
    _integer(max_length, "max_length", 1)
    attenuation = _number(attenuation)
    if not 0 < attenuation < 1:
        raise ValueError("attenuation must be between zero and one")
    adj = _adjacency(graph, predicates, direction)
    _require_node(adj, left)
    _require_node(adj, right)
    mass = {left: 1.0}
    terms = []
    for _ in range(max_length):
        nxt = {}
        for s, value in mass.items():
            for t in adj[s]:
                nxt[t] = _add(nxt.get(t, 0.0), attenuation * value)
        terms.append(nxt.get(right, 0.0))
        mass = nxt
        if not mass:
            break
    return math.fsum(terms)
