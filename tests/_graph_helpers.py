"""Shared test helper for loading a TOON graph record into an onto.Graph."""
from onto import Graph


def typed_graph(record):
    graph = Graph()
    for node in record["nodes"]:
        graph.add(node["id"], node["type"], name=node["name"])
    for edge in record["edges"]:
        graph.link(edge["source"], edge["kind"], edge["target"])
    return graph
