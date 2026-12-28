"""How wide the 95% range would be. Cases from one company look alike, so 200 cases
from 10 companies say less than 200 separate ones. rho says how alike; 0.05 is an
assumption, not something we measured."""
from math import sqrt

def wilson(p, n, z=1.96):
    d = 1 + z*z/n; c = (p + z*z/2/n)/d; h = z*sqrt(p*(1-p)/n + z*z/4/n/n)/d
    return f"{100*max(0, c-h):.0f}% to {100*(c+h):.0f}%"

for companies, each in ((10, 20), (10, 5), (5, 20), (3, 20), (3, 5)):
    n = companies*each
    for rho in (0, 0.05):
        eff = n/(1 + (each-1)*rho)
        print(f"{companies:2} companies x {each:2} = {n:3} cases, rho {rho}: if 7% had a mistake, {wilson(0.07, eff)}")
