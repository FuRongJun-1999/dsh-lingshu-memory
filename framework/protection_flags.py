"""两项保护的共同核对口径，仅接受权威读口已定位的同一修订。"""


def projection(locator, item):
    """功能名：投影已授权原件的保护状态。适用条件：先确认可见范围和精确修订。
    子功能：未知、缺位、错版均独立拒绝。不适用条件：不认任意文本、模型自评或提供额外读写权限。
    """
    if (type(locator) is not dict or type(locator.get("revision")) is not int
            or type(item) is not dict or set(item) != {"locator", "protected", "immutable"}
            or type(item["locator"]) is not dict or item["locator"] != locator
            or type(item["locator"]["revision"]) is not int
            or type(item["protected"]) is not bool or type(item["immutable"]) is not bool):
        return {"error": "PROTECTION_UNKNOWN"}
    return dict(locator=locator, protected=item["protected"], immutable=item["immutable"])
