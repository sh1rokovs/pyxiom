"""Trusted sample workload for pyxiom accelerate --workload."""
from app import calculate, payments

for batch in range(16):
    calculate(batch, 4096)
    payments.refund(100, 1)
