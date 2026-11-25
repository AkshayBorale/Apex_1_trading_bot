import dataclasses, hashlib, json
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

def _normal(value):
    if dataclasses.is_dataclass(value): return {f.name:_normal(getattr(value,f.name)) for f in dataclasses.fields(value) if f.name not in {"payload_hash"}}
    if isinstance(value,Enum): return value.value
    if isinstance(value,Decimal): return str(value)
    if isinstance(value,(datetime,date)): return value.isoformat()
    if isinstance(value,(tuple,list)): return [_normal(x) for x in value]
    if isinstance(value,dict): return {str(k):_normal(v) for k,v in sorted(value.items())}
    return value

def digest(value): return hashlib.sha256(json.dumps(_normal(value),sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
