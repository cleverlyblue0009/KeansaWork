"""
COA hierarchy tree builder.
Works from parent_code relationships only — no assumptions about code numbering
or domain vocabulary. Single-pass map build, second-pass parent assignment.
"""
from __future__ import annotations
from typing import Any


def build_tree(accounts: list[dict]) -> list[dict]:
    """
    Convert a flat account list into a nested tree.
    Each node gets a 'children' list and a computed 'depth'.
    Roots are accounts whose parent_code is null/empty or not found in the map.
    Children are sorted by sort_order then account_code.
    """
    node_map: dict[str, dict] = {
        a["account_code"]: {**a, "children": [], "depth": 0}
        for a in accounts
    }

    roots: list[dict] = []
    for code, node in node_map.items():
        parent_code = node.get("parent_code") or ""
        if parent_code and parent_code in node_map:
            node_map[parent_code]["children"].append(node)
        else:
            roots.append(node)

    # Compute depth recursively from roots outward
    def _set_depth(node: dict, depth: int) -> None:
        node["depth"] = depth
        for child in node["children"]:
            _set_depth(child, depth + 1)

    for root in roots:
        _set_depth(root, 0)

    # Sort children at every level
    def _sort(node: dict) -> None:
        node["children"].sort(key=lambda x: (x.get("sort_order", 0), x.get("account_code", "")))
        for child in node["children"]:
            _sort(child)

    roots.sort(key=lambda x: (x.get("sort_order", 0), x.get("account_code", "")))
    for root in roots:
        _sort(root)

    return roots


def flatten_tree(roots: list[dict], include_children: bool = False) -> list[dict]:
    """DFS-flatten a tree back to a list, in display order."""
    result: list[dict] = []

    def _visit(node: dict) -> None:
        entry = {k: v for k, v in node.items() if k != "children"}
        if include_children:
            entry["children"] = node.get("children", [])
        result.append(entry)
        for child in node.get("children", []):
            _visit(child)

    for root in roots:
        _visit(root)
    return result


def get_ancestry(accounts: list[dict], account_code: str) -> list[dict]:
    """Return [root, ..., parent, account] ancestry chain for an account code."""
    code_map = {a["account_code"]: a for a in accounts}
    chain: list[dict] = []
    current = code_map.get(account_code)
    while current:
        chain.insert(0, current)
        parent_code = current.get("parent_code") or ""
        current = code_map.get(parent_code) if parent_code else None
    return chain


def get_descendants(accounts: list[dict], account_code: str) -> list[dict]:
    """Return all accounts that are descendants (any depth) of the given code."""
    children_map: dict[str, list[dict]] = {}
    for a in accounts:
        pc = a.get("parent_code") or ""
        if pc:
            children_map.setdefault(pc, []).append(a)

    result: list[dict] = []

    def _collect(code: str) -> None:
        for child in children_map.get(code, []):
            result.append(child)
            _collect(child["account_code"])

    _collect(account_code)
    return result


def enrich_tree_nodes(roots: list[dict]) -> list[dict]:
    """Add child_count and is_leaf to every node in-place."""
    def _enrich(node: dict) -> None:
        node["child_count"] = len(node.get("children", []))
        node["is_leaf"] = node["child_count"] == 0
        for child in node.get("children", []):
            _enrich(child)

    for root in roots:
        _enrich(root)
    return roots
