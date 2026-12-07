"""Fig. 2: the estimate m at occurrence-time cutoff t = 3 for each recording-time
cutoff tau = 1..6, on the ledger of Table IV (the main ledger of verify_models.run).

Run: python3 figure2.py
Expected: 0.8 0.667 0.533 0.533 0.733 0.9
"""
from dataclasses import replace

from verify_models import Evidence, profile

a1 = Evidence("a1", 1, "u", "python", "A", 1, 1, 1, 0.8)
b1 = Evidence("b1", 1, "u", "python", "B", 1, 2, 2, 0.4, 0.5)
a2 = Evidence("a2", 1, "u", "python", "A", 2, 3, 3, 0.6)
ledger = [a1, b1, a2,
          replace(a2, revision=2, recorded=5, score=0.9),          # correction
          replace(b1, revision=2, recorded=6, status="revoked")]   # revocation

if __name__ == "__main__":
    values = [round(profile(ledger, "u", "python", 3, tau)["estimate"], 3) for tau in range(1, 7)]
    assert values == [0.8, 0.667, 0.533, 0.533, 0.733, 0.9], values
    print(*values)
