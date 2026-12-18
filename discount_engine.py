"""Central discount and pricing engine for Gam Style.

All monetary values are integer toman. Percentages use basis points (100 = 1%).
The module is intentionally independent from SQLite and Bale APIs.
"""
from __future__ import annotations

from datetime import datetime, timezone
from itertools import combinations
import re
from typing import Any


def normalize_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    return text.translate(str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"
    )).replace(" ", "").replace("-", "")


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _discount(base: int, rule: dict) -> int:
    kind = str(rule.get("discount_type") or rule.get("type") or "")
    value = max(0, _int(rule.get("discount_value", rule.get("value"))))
    if kind == "percent":
        amount = base * min(value, 10000) // 10000
    elif kind == "fixed":
        amount = value
    else:
        return 0
    cap = _int(rule.get("max_discount"))
    if cap > 0:
        amount = min(amount, cap)
    return min(base, max(0, amount))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _in_window(rule: dict, now: datetime) -> bool:
    start = rule.get("starts_at")
    end = rule.get("ends_at")
    try:
        # Stored campaign/code timestamps are UTC. Treat legacy naive ISO values
        # as UTC too, rather than comparing naive and aware datetimes.
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        parsed_start = (
            datetime.fromisoformat(str(start).replace("Z", "+00:00"))
            if start else None
        )
        parsed_end = (
            datetime.fromisoformat(str(end).replace("Z", "+00:00"))
            if end else None
        )
        if parsed_start and parsed_start.tzinfo is None:
            parsed_start = parsed_start.replace(tzinfo=timezone.utc)
        if parsed_end and parsed_end.tzinfo is None:
            parsed_end = parsed_end.replace(tzinfo=timezone.utc)
        if parsed_start and now < parsed_start:
            return False
        if parsed_end and now >= parsed_end:
            return False
    except (TypeError, ValueError):
        return False
    return True


def _eligible(rule: dict, items: list[dict], subtotal: int, customer: dict, now: datetime) -> list[int]:
    if rule.get("status", "active") != "active" or not _in_window(rule, now):
        return []
    if not _in_window({"starts_at": rule.get("code_starts_at"), "ends_at": rule.get("code_ends_at")}, now):
        return []
    if subtotal < _int(rule.get("min_order_amount")):
        return []
    if sum(_int(i.get("quantity")) for i in items) < _int(rule.get("min_quantity")):
        return []
    if rule.get("new_customer_only") and customer.get("has_paid_order"):
        return []
    scope = rule.get("scope", "cart")
    target_ids = set(rule.get("target_ids") or [])
    eligible = []
    for index, item in enumerate(items):
        if scope == "cart" or scope == "shipping":
            eligible.append(index)
        elif scope == "product" and _int(item.get("product_id")) in target_ids:
            eligible.append(index)
        elif scope == "variant" and _int(item.get("variant_id")) in target_ids:
            eligible.append(index)
        elif scope == "category" and str(item.get("category") or "") in target_ids:
            eligible.append(index)
    return eligible


def _profit_safe_amount(item: dict, proposed: int, settings: dict) -> int:
    cost = item.get("cost_price")
    if cost is None:
        # Unknown acquisition cost does not block a price-based discount.
        # Profit cannot be guaranteed, so only the selling-price cap applies.
        return min(max(0, proposed), max(0, _int(item.get("unit_price", item.get("price")))))
    cost = max(0, _int(cost))
    price = max(0, _int(item.get("unit_price", item.get("price"))))
    min_profit = max(_int(settings.get("min_profit_amount")), _int(item.get("min_profit_amount")))
    min_margin = max(_int(settings.get("min_margin_bps")), _int(item.get("min_margin_bps")))
    floor_by_amount = cost + min_profit
    if min_margin >= 10000:
        return 0
    floor_by_margin = (cost * 10000 + (10000 - min_margin) - 1) // (10000 - min_margin)
    floor_price = max(floor_by_amount, floor_by_margin)
    return min(proposed, max(0, price - floor_price))


def _cart_profit_room(items: list[dict], item_discounts: list[int], settings: dict) -> int:
    # Known costs retain their configured profit floor. Unknown-cost lines
    # contribute their remaining selling price, because no cost-based floor
    # can be calculated for them.
    room = 0
    for index, item in enumerate(items):
        quantity = max(0, _int(item.get("quantity")))
        if not quantity:
            continue
        unit = max(0, _int(item.get("unit_price", item.get("price"))))
        already = item_discounts[index] // quantity
        if item.get("cost_price") is None:
            room += max(0, unit - already) * quantity
            continue
        cost = max(0, _int(item.get("cost_price")))
        min_profit = max(_int(settings.get("min_profit_amount")), _int(item.get("min_profit_amount")))
        min_margin = max(_int(settings.get("min_margin_bps")), _int(item.get("min_margin_bps")))
        if min_margin >= 10000:
            continue
        floor_by_margin = (cost * 10000 + (10000 - min_margin) - 1) // (10000 - min_margin)
        floor_price = max(cost + min_profit, floor_by_margin)
        room += max(0, unit - already - floor_price) * quantity
    return room

def _apply_item_rule(rule: dict, items: list[dict], eligible: list[int], settings: dict) -> tuple[list[int], int]:
    discounts = [0] * len(items)
    if rule.get("scope") == "cart":
        base = sum(
            max(0, _int(items[i].get("unit_price", items[i].get("price"))))
            * max(0, _int(items[i].get("quantity"))) for i in eligible
        )
        safe_room = sum(
            _profit_safe_amount(
                items[i],
                max(0, _int(items[i].get("unit_price", items[i].get("price")))),
                settings
            ) * max(0, _int(items[i].get("quantity"))) for i in eligible
        )
        return discounts, min(_discount(base, rule), safe_room)
    for index in eligible:
        item = items[index]
        quantity = max(0, _int(item.get("quantity")))
        unit = max(0, _int(item.get("unit_price", item.get("price"))))
        amount = _discount(unit, rule)
        amount = _profit_safe_amount(item, amount, settings)
        discounts[index] = amount * quantity
    return discounts, sum(discounts)


def calculate(items: list[dict], rules: list[dict], shipping_cost: int = 0,
              code: str | None = None, customer: dict | None = None,
              settings: dict | None = None, now: datetime | None = None) -> dict:
    """Return a deterministic, auditable quote. Does not mutate inputs."""
    customer = customer or {}
    settings = settings or {}
    now = now or _utc_now()
    normalized_code = normalize_code(code)
    items = [dict(item) for item in items]
    subtotal = sum(max(0, _int(i.get("unit_price", i.get("price")))) * max(0, _int(i.get("quantity"))) for i in items)
    candidates = []
    for rule in rules:
        if rule.get("status", "active") != "active":
            continue
        if rule.get("code") and normalize_code(rule.get("code")) != normalized_code:
            continue
        if rule.get("requires_code") and not normalized_code:
            continue
        if not rule.get("requires_code") and normalized_code and rule.get("code") is None:
            # Automatic rules remain eligible alongside a coupon.
            pass
        eligible = _eligible(rule, items, subtotal, customer, now)
        scope = rule.get("scope", "cart")
        if scope == "shipping":
            if not eligible or shipping_cost <= 0:
                continue
            amount = _discount(shipping_cost, rule)
            candidates.append({"rule": rule, "kind": "shipping", "amount": amount, "item_discounts": [0] * len(items)})
        else:
            per_item, amount = _apply_item_rule(rule, items, eligible, settings)
            if amount:
                candidates.append({"rule": rule, "kind": "items" if scope != "cart" else "cart", "amount": amount, "item_discounts": per_item})

    # Evaluate permitted pairs and single rules. The default is best eligible saving;
    # explicit stacking flags are required for coupon + automatic promotion.
    options = []
    for candidate in candidates:
        options.append([candidate])
    for left, right in combinations(candidates, 2):
        lr, rr = left["rule"], right["rule"]
        if not (lr.get("allow_stacking") and rr.get("allow_stacking")):
            continue
        if bool(lr.get("requires_code")) == bool(rr.get("requires_code")):
            continue
        if left["kind"] == "shipping" and right["kind"] == "shipping":
            continue
        options.append([left, right])
    for group in combinations(candidates, 3):
        kinds = [c["kind"] for c in group]
        rules_in_group = [c["rule"] for c in group]
        if kinds.count("shipping") != 1:
            continue
        if sum(bool(r.get("requires_code")) for r in rules_in_group) != 1:
            continue
        if not all(r.get("allow_stacking") for r in rules_in_group):
            continue
        if sum(k != "shipping" for k in kinds) != 2:
            continue
        options.append(list(group))

    best = []
    best_saving = -1
    for option in options:
        item_discounts = [0] * len(items)
        cart_discount = shipping_discount = 0
        used = set()
        for candidate in option:
            rule_id = candidate["rule"].get("id", id(candidate["rule"]))
            if rule_id in used:
                continue
            used.add(rule_id)
            if candidate["kind"] == "shipping":
                shipping_discount = max(shipping_discount, candidate["amount"])
            elif candidate["kind"] == "cart":
                cart_discount = max(cart_discount, candidate["amount"])
            else:
                item_discounts = [max(a, b) for a, b in zip(item_discounts, candidate["item_discounts"])]
        # Cart discount is allocated proportionally only after item discounts.
        remaining = max(0, subtotal - sum(item_discounts))
        cart_discount = min(cart_discount, remaining, _cart_profit_room(items, item_discounts, settings))
        saving = sum(item_discounts) + cart_discount + shipping_discount
        priority = sum(_int(c["rule"].get("priority")) for c in option)
        score = (saving, priority, -len(option))
        if score > (best_saving, sum(_int(c["rule"].get("priority")) for c in best), -len(best)):
            best, best_saving = option, saving

    item_discounts = [0] * len(items)
    cart_discount = shipping_discount = 0
    applied = []
    for candidate in best:
        if candidate["kind"] == "shipping":
            shipping_discount = max(shipping_discount, candidate["amount"])
        elif candidate["kind"] == "cart":
            cart_discount = max(cart_discount, candidate["amount"])
        else:
            item_discounts = [max(a, b) for a, b in zip(item_discounts, candidate["item_discounts"])]
        applied.append({
            "rule_id": candidate["rule"].get("id"),
            "campaign_id": candidate["rule"].get("campaign_id"),
            "title": candidate["rule"].get("title", "تخفیف"),
            "kind": candidate["kind"],
            "amount": candidate["amount"],
        })
    item_discount_total = sum(item_discounts)
    cart_discount = min(cart_discount, max(0, subtotal - item_discount_total), _cart_profit_room(items, item_discounts, settings))
    payable_items = max(0, subtotal - item_discount_total - cart_discount)
    shipping_discount = min(max(0, _int(shipping_cost)), shipping_discount)
    shipping_after = max(0, _int(shipping_cost) - shipping_discount)
    return {
        "base_subtotal": subtotal,
        "item_discount": item_discount_total,
        "cart_discount": cart_discount,
        "shipping_discount": shipping_discount,
        "discount_total": item_discount_total + cart_discount + shipping_discount,
        "payable_subtotal": payable_items,
        "shipping_cost": max(0, _int(shipping_cost)),
        "shipping_after_discount": shipping_after,
        "final_total": payable_items + shipping_after,
        "item_discounts": item_discounts,
        "applied": applied,
        "code": normalized_code or None,
        "unknown_cost_items": sum(
            1 for item in items
            if item.get("cost_price") is None and max(0, _int(item.get("quantity"))) > 0
        ),
    }
