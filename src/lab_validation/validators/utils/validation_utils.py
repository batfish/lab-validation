import math
from collections.abc import Callable, Sequence
from typing import (
    Any,
    TypeVar,
)

from lab_validation.validators.vendor_validator import ValidationError

T = TypeVar("T")
S = TypeVar("S")
CostItem = tuple[str, float]
CostResult = list[CostItem]
CostFn = Callable[[S, T], CostResult]


def cost_total(left: S, right: T, cost: CostFn) -> float:
    """Returns the total cost after applying the given cost function to left and right."""
    return sum(c for _, c in cost(left, right))


def match_pairs(
    left: Sequence[S],
    right: Sequence[T],
    cost: CostFn,
) -> Sequence[tuple[S | None, T | None, CostResult]]:
    """
    Tries to match elements in the left sequence to elements in the right sequence. Pairing is done by going through
    each element on the left (say e_left) and pairing it with an element on the right (say e_right) such that the cost
    of peering is minimum with respect to "e_left". While matching is greedy with respect to e_right, if there is a
    perfect match on the left, that will be accounted for.

    If we have elements remaining on either side after all matching is done, those elements are paired with None in the
    result.

    Neither lists should contain None.

    Cost function: The cost function should take in an element from left and right and should return a cost. To indicate
    that two elements should never be paired together, it should return a cost of infinity (math.inf). It can be assumed
    that the cost function will never be called with None elements.

    :param left: Left sequence
    :param right: Right sequence
    :param cost: Cost function to be used to determine cost between elements from left and right
    :return: list of tuples of (element_left, element_right, cost_of_this_match)
    """
    result: list[tuple[S | None, T | None, CostResult]] = []
    used_left: list[
        S
    ] = []  # should ideally be set but not all real route objects are hashable (e.g., Panos)
    used_right: set[T] = set()

    # match right with perfect matches if any
    for r in right:
        matched_left = next(
            (l for l in left if l not in used_left and cost_total(l, r, cost) == 0),
            None,
        )
        if matched_left is not None:
            result.append((matched_left, r, []))
            used_left.append(matched_left)
            used_right.add(r)

    # greedy matching for the left for what remains
    for l in left:
        if l in used_left:
            continue
        best_right = min(
            (
                r
                for r in right
                if r not in used_right and cost_total(l, r, cost) != math.inf
            ),
            key=lambda r: cost_total(l, r, cost),
            default=None,
        )
        if best_right is not None:
            # appending cost also for now for debugging purposes
            result.append((l, best_right, cost(l, best_right)))
            used_right.add(best_right)
        else:
            result.append((l, None, [("unmatched", math.inf)]))
    for r in set(right) - used_right:
        result.append((None, r, [("unmatched", math.inf)]))
    return result


def matched_pairs_to_failures(
    matched_pairs: Sequence[tuple[Any, Any, Any]],
    batfish_is_left: bool = False,
) -> dict[str, str]:
    """Returns one failure for each pair that differs or has only one side.

    The device's element is on the left unless batfish_is_left.
    """
    failures: dict[str, str] = {}
    for left, right, cost in matched_pairs:
        device, batfish = (right, left) if batfish_is_left else (left, right)
        if device is None:
            failures[f"Batfish only: {batfish}"] = ""
        elif batfish is None:
            failures[f"Device only: {device}"] = ""
        elif cost:
            differs = ", ".join(name for name, _ in cost)
            failures[f"Device: {device}"] = f"Batfish: {batfish}\ndiffers: {differs}"
    return failures


def check_failures(failures: dict[Any, Any]) -> None:
    """Raises ValidationError listing every failure, if there are any.

    A detail that is a dict or list is one failure per item, each with the key.

    pytest shortens the rendering of a failed assert, but prints an exception's
    message in full.
    """
    if not failures:
        return
    lines: list[str] = []
    texts: list[str] = []
    for key, detail in failures.items():
        if isinstance(detail, dict):
            details = [f"{k}: {v}" for k, v in detail.items()]
        elif isinstance(detail, list):
            details = [str(d) for d in detail]
        else:
            details = str(detail).splitlines()
        indented = [f"    {d}" for d in details]
        lines.append(str(key))
        lines.extend(indented)
        if isinstance(detail, (dict, list)) and detail:
            texts.extend(f"{key}\n{d}" for d in indented)
        else:
            texts.append("\n".join([str(key), *indented]))
    raise ValidationError("\n".join(lines), texts)
