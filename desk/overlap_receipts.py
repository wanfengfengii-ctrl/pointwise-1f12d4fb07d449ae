from typing import TypedDict

from wiring.change import checked_signature, sign_fields


class OverlapStepReceipt(TypedDict):
    kind: str
    show_id: str
    overlap_id: str
    desk: str
    step: str
    inputs: list[str]
    sequence: int
    signature: str


def make_overlap_receipt(permit, step, inputs, sequence, key):
    fields = {
        'kind': 'overlap-receipt', 'show_id': permit['show_id'],
        'overlap_id': permit['overlap_id'], 'desk': permit['desk'], 'step': step,
        'inputs': inputs, 'sequence': sequence,
    }
    return OverlapStepReceipt(**fields, signature=sign_fields(fields, key))


def verify_overlap_receipt(receipt, key):
    if not isinstance(receipt, dict) or set(receipt) != set(OverlapStepReceipt.__annotations__):
        return False
    sequence = receipt['sequence']
    if type(sequence) is not int or sequence <= 0:
        return False
    if receipt['step'] not in ('begin', 'finish'):
        return False
    inputs = receipt['inputs']
    if not isinstance(inputs, list) or not inputs or len(inputs) > 2:
        return False
    if any(not isinstance(value, str) or not value.strip()
           for field, value in receipt.items()
           if field not in ('sequence', 'inputs')):
        return False
    if any(not isinstance(value, str) or not value.strip() for value in inputs):
        return False
    return receipt['kind'] == 'overlap-receipt' and checked_signature(receipt, key)
