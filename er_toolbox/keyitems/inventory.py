"""按实际持有记录合并背包与仓库里的重要物。"""

from ..guide.save import ITEM_TYPE_GOODS


def collect_owned_key_goods(inventory: dict[int, int]) -> dict[int, int]:
    return {
        item & 0x0FFFFFFF: quantity
        for item, quantity in inventory.items()
        if item & 0xF0000000 == ITEM_TYPE_GOODS
    }
