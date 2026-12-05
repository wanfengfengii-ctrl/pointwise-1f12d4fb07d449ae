from typing import TypedDict

from wiring.change import checked_signature, sign_fields


class OrdinaryReceipt(TypedDict):
    kind: str
    show_id: str
    change_id: str
    desk: str
    prior_input: str
    input: str
    sequence: int
    signature: str


def make_receipt(permit, sequence, key):
    fields = {name: permit[name] for name in ('show_id', 'change_id', 'desk', 'prior_input', 'input')}
    fields.update(kind='ordinary-receipt', sequence=sequence)
    return OrdinaryReceipt(**fields, signature=sign_fields(fields, key))


def find_receipt(store, show_id, change_id):
    with store.transaction(write=False) as db:
        stored = store.find_receipt(db, show_id, change_id)
        return None if stored is None else stored[1]


def verify_receipt(receipt, key):
    if not isinstance(receipt, dict) or set(receipt) != set(OrdinaryReceipt.__annotations__):
        return False
    sequence = receipt['sequence']
    if type(sequence) is not int or sequence <= 0:
        return False
    if any(not isinstance(value, str) or not value.strip()
           for field, value in receipt.items() if field != 'sequence'):
        return False
    return receipt['kind'] == 'ordinary-receipt' and checked_signature(receipt, key)
